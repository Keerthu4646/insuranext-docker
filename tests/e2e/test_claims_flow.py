"""E2E: customer files a claim on an active policy -> document-service runs the AI claim check (RAG) ->
underwriter recommends -> admin makes the final decision -> decision letter + notifications."""

from datetime import date
from pathlib import Path

from conftest import ADMIN
from test_full_flow import bearer, check_contracts

from insurance_common.testing import load_event_contracts

CONTRACTS = load_event_contracts(str(Path(__file__).resolve().parents[2] / "contracts" / "events.yaml"))


def active_policy(platform, cust, admin):
    c = platform.clients
    c["customer"].post(
        "/customers/me",
        headers=cust,
        json={
            "full_name": "Meera Iyer",
            "date_of_birth": "1990-03-03",
            "phone": "+919822222222",
            "address": {"line1": "4 Lake Rd", "city": "Chennai", "state": "TN", "postal_code": "600001"},
        },
    )
    quote = (
        c["policy"]
        .post(
            "/quotes",
            headers=cust,
            json={
                "product": "HEALTH",
                "sum_insured": "500000",
                "term_years": 1,
                "payment_frequency": "ANNUAL",
                "insured": {"full_name": "Meera Iyer", "date_of_birth": "1990-03-03"},
            },
        )
        .json()
    )
    pol = c["policy"].post("/policies", json={"quote_id": quote["id"], "requested_start_date": str(date.today())}, headers=cust).json()
    platform.pump()
    c["admin"].post(f"/admin/reviews/{pol['id']}/decision", json={"decision": "APPROVE", "reason": "Standard risk"}, headers=admin)
    platform.pump()
    c["payment"].post("/payments", json={"policy_id": pol["id"], "method": "UPI", "upi_vpa": "meera@okbank"}, headers={**cust, "Idempotency-Key": "claim-e2e-0001"})
    platform.pump()
    return c["policy"].get(f"/policies/{pol['id']}", headers=cust).json()


def test_claim_journey_with_admin_final_approval(platform):
    c = platform.clients
    admin = bearer(c["auth"].post("/auth/login", json=ADMIN).json()["access_token"])
    c["auth"].post("/auth/users", json={"email": "uw@insuranext.example", "password": "Underwriter123", "roles": ["underwriter"]}, headers=admin)
    uw = bearer(c["auth"].post("/auth/login", json={"email": "uw@insuranext.example", "password": "Underwriter123"}).json()["access_token"])
    c["auth"].post("/auth/register", json={"email": "meera@example.com", "password": "Str0ngPassw0rd"})
    cust = bearer(c["auth"].post("/auth/login", json={"email": "meera@example.com", "password": "Str0ngPassw0rd"}).json()["access_token"])

    pol = active_policy(platform, cust, admin)
    assert pol["status"] == "ACTIVE"

    # 0. KYC guardrail: no claim before identity is verified (BR-CLM-10)
    claim = {"policy_id": pol["id"], "claim_type": "HOSPITALISATION", "incident_date": str(date.today()), "amount_claimed": "1000",
             "description": "Admitted to hospital overnight with high fever and dehydration."}  # fmt: skip
    blocked = c["claims"].post("/claims", headers=cust, json=claim)
    assert blocked.status_code == 422 and blocked.json()["code"] == "claim_kyc_required"
    kyc = {"id_type": "PAN", "id_number": "ABCPI1234F", "name_on_id": "IYER Meera", "date_of_birth_on_id": "1990-03-03", "consent": True}
    applied = c["customer"].post("/customers/me/kyc", headers=cust, json=kyc)
    assert applied.status_code == 200 and applied.json()["kyc_status"] == "SUBMITTED" and applied.json()["kyc_id_last4"] == "234F"
    me = c["customer"].get("/customers/me", headers=cust).json()
    assert c["customer"].post(f"/customers/{me['id']}/kyc/verify", headers=admin).json()["kyc_status"] == "VERIFIED"

    # 1. Customer files a claim; facts come from policy-service, blocking checks pass
    bad = c["claims"].post(
        "/claims",
        headers=cust,
        json={
            "policy_id": pol["id"],
            "claim_type": "THEFT",
            "incident_date": str(date.today()),
            "amount_claimed": "1000",
            "description": "Phone stolen from my bag at the station.",
        },
    )
    assert bad.status_code == 422 and bad.json()["rule"] == "BR-CLM-1"
    r = c["claims"].post(
        "/claims",
        headers=cust,
        json={
            "policy_id": pol["id"],
            "claim_type": "HOSPITALISATION",
            "incident_date": str(date.today()),
            "amount_claimed": "62000.00",
            "description": "Fractured wrist in a fall at home; admitted to Apollo for 2 days for surgery.",
        },
    )
    assert r.status_code == 201, r.text
    claim = r.json()

    # 2. document-service assesses the claim from the policy documents (RAG) and claims-service stores it
    platform.pump()
    staff_view = c["claims"].get(f"/claims/{claim['id']}", headers=uw).json()
    ai = staff_view["ai_assessment"]
    assert staff_view["status"] == "IN_REVIEW" and ai["recommendation"] in ("LIKELY_COVERED", "NEEDS_REVIEW", "LIKELY_NOT_COVERED")
    assert ai["citations"] and ai["missing_documents"]  # wording + documents checklist from the product terms
    assert {x["code"]: x["result"] for x in staff_view["checks"]}["initial_waiting_period"] == "WARN"
    assert c["claims"].get(f"/claims/{claim['id']}", headers=cust).json()["ai_assessment"] is None

    # 3. Underwriter asks for information, customer replies, underwriter recommends; only admin can decide
    v = staff_view["row_version"]
    v = c["claims"].post(f"/claims/{claim['id']}/request-info", json={"message": "Please share the discharge summary.", "version": v}, headers=uw).json()["row_version"]
    platform.pump()
    c["claims"].post(f"/claims/{claim['id']}/respond", json={"message": "Discharge summary uploaded."}, headers=cust)
    v = c["claims"].get(f"/claims/{claim['id']}", headers=uw).json()["row_version"]
    rec = (
        c["claims"]
        .post(
            f"/claims/{claim['id']}/recommend",
            json={"recommendation": "APPROVE", "amount": "60000.00", "note": "Accident: no waiting period applies.", "version": v},
            headers=uw,
        )
        .json()
    )
    decision = {"decision": "APPROVE", "reason": "Accidental injury is covered from day one.", "version": rec["row_version"]}
    assert c["claims"].post(f"/claims/{claim['id']}/decide", json=decision, headers=uw).status_code == 403
    final = c["claims"].post(f"/claims/{claim['id']}/decide", json=decision, headers=admin).json()
    assert final["status"] == "APPROVED" and final["approved_amount"] == "60000.00"
    platform.pump()

    # 4. Decision letter (searchable document) and notifications reach the customer
    letters = c["document"].get("/documents", params={"doc_type": "CLAIM_DECISION"}, headers=cust).json()
    assert len(letters) == 1 and claim["claim_number"] in letters[0]["title"]
    inbox = {n["template_key"] for n in c["notification"].get("/notifications/me", headers=cust).json()}
    assert {"claim.submitted", "claim.info_requested", "claim.approved"} <= inbox
    stats = c["claims"].get("/claims/stats", headers=admin).json()
    assert stats["by_status"] == {"APPROVED": 1} and stats["amount_approved"] == "60000.00"

    # 5. Contracts honoured by every event, including the new claim events
    produced = check_contracts(platform)
    assert {"claim.submitted", "claim.assessed", "claim.info_requested", "claim.approved"} <= produced
    assert set(CONTRACTS) >= produced
