"""E2E: customer buys a policy, admin approves, customer pays, policy activates, documents and
notifications are produced, RAG search works and reports reflect the result."""

from datetime import date, timedelta
from pathlib import Path

from conftest import ADMIN

from insurance_common.testing import assert_event_contract, load_event_contracts

CONTRACTS = load_event_contracts(str(Path(__file__).resolve().parents[2] / "contracts" / "events.yaml"))


def check_contracts(platform):
    types = set()
    for env in platform.bus.published:
        assert_event_contract(env, CONTRACTS)
        types.add(env.event_type)
    return types


def bearer(t):
    return {"Authorization": f"Bearer {t}"}


def test_customer_purchase_journey(platform):
    c = platform.clients
    # 1. Register + login
    assert c["auth"].post("/auth/register", json={"email": "asha@example.com", "password": "Str0ngPassw0rd"}).status_code == 201
    cust = bearer(c["auth"].post("/auth/login", json={"email": "asha@example.com", "password": "Str0ngPassw0rd"}).json()["access_token"])
    admin = bearer(c["auth"].post("/auth/login", json=ADMIN).json()["access_token"])

    # 2. Quote without profile is refused (BR-POL-1)
    quote_req = {
        "product": "HEALTH",
        "sum_insured": "500000",
        "term_years": 1,
        "payment_frequency": "ANNUAL",
        "insured": {"full_name": "Asha Rao", "date_of_birth": "1986-06-15", "smoker": True},
    }
    assert c["policy"].post("/quotes", json=quote_req, headers=cust).json()["rule"] == "BR-POL-1"

    # 3. Profile, then priced quote from premium-service
    profile = {
        "full_name": "Asha Rao",
        "date_of_birth": "1986-06-15",
        "phone": "+919876543210",
        "address": {"line1": "12 MG Road", "city": "Bengaluru", "state": "KA", "postal_code": "560001"},
    }
    assert c["customer"].post("/customers/me", json=profile, headers=cust).status_code == 201
    q = c["policy"].post("/quotes", json=quote_req, headers=cust)
    assert q.status_code == 201, q.text
    quote = q.json()
    assert quote["rule_set_version"] == 1 and quote["premium_breakdown"]["loadings"] == {"smoker": "0.50"}

    # 4. Purchase -> PENDING_REVIEW, appears in admin queue
    pol = c["policy"].post("/policies", json={"quote_id": quote["id"], "requested_start_date": str(date.today() + timedelta(days=1))}, headers=cust).json()
    assert pol["status"] == "PENDING_REVIEW"
    platform.pump()
    queue = c["admin"].get("/admin/reviews", headers=admin).json()
    assert [r["policy_id"] for r in queue] == [pol["id"]] and queue[0]["risk_flags"] == ["smoker"]

    # 5. Customer cannot pay before approval; admin approves through admin-service
    pay_body = {"policy_id": pol["id"], "method": "CARD", "card_token": "tok_visa_4242"}
    assert c["payment"].post("/payments", json=pay_body, headers={**cust, "Idempotency-Key": "k-000000001"}).json()["code"] == "policy_not_payable"
    r = c["admin"].post(f"/admin/reviews/{pol['id']}/decision", json={"decision": "APPROVE", "reason": "Standard risk"}, headers=admin)
    assert r.status_code == 200, r.text
    platform.pump()

    # 6. Pay -> event -> policy ACTIVE with policy number
    pay = c["payment"].post("/payments", json=pay_body, headers={**cust, "Idempotency-Key": "k-000000002"})
    assert pay.status_code == 201 and pay.json()["amount"] == quote["installment_amount"]
    platform.pump()
    active = c["policy"].get(f"/policies/{pol['id']}", headers=cust).json()
    assert active["status"] == "ACTIVE" and active["policy_number"].startswith("POL-HEALTH-")

    # 7. Documents generated for every stage, structured and retrievable
    docs = {d["doc_type"] for d in c["document"].get("/documents", headers=cust).json()}
    assert {"QUOTE", "NOTICE", "POLICY_SCHEDULE", "RECEIPT", "PRODUCT_TERMS"} <= docs
    hits = (
        c["document"]
        .post("/documents/search", json={"query": "when does my policy cover start and end", "filters": {"policy_id": pol["id"]}}, headers=cust)
        .json()["hits"]
    )
    assert hits and hits[0]["citation"]["document_id"]

    # 8. Notifications delivered (in-app inbox)
    inbox = [n["template_key"] for n in c["notification"].get("/notifications/me", headers=cust).json()]
    assert {"policy.submitted", "policy.approved", "policy.activated", "payment.completed", "document.generated"} <= set(inbox)

    # 9. Reporting
    summary = c["admin"].get("/admin/reports/summary", headers=admin).json()
    assert summary["policies_by_status"] == {"ACTIVE": 1}
    assert summary["gross_written_premium"] == quote["gross_annual_premium"] == "17257.50"
    assert summary["payments_collected"] == "17257.50"

    # 10. Every event produced in the journey honours its published contract
    produced = check_contracts(platform)
    assert {
        "user.registered",
        "customer.created",
        "quote.created",
        "policy.submitted",
        "policy.approved",
        "payment.completed",
        "policy.activated",
        "document.generated",
    } <= produced


def test_admin_rejection_and_rule_change(platform):
    c = platform.clients
    admin = bearer(c["auth"].post("/auth/login", json=ADMIN).json()["access_token"])
    # second admin for maker-checker
    c["auth"].post("/auth/users", json={"email": "admin2@insuranext.example", "password": "AdminPass456", "roles": ["admin"]}, headers=admin)
    admin2 = bearer(c["auth"].post("/auth/login", json={"email": "admin2@insuranext.example", "password": "AdminPass456"}).json()["access_token"])
    active = c["premium"].get("/premium/rule-sets/active", headers=admin).json()
    cfg = active["config"]
    cfg["products"]["MOTOR"]["base_rate"] = "30.00"
    v = c["premium"].post("/premium/rule-sets", json={"config": cfg, "notes": "Motor rate revision"}, headers=admin).json()["version"]
    assert c["premium"].post(f"/premium/rule-sets/{v}/activate", headers=admin).status_code == 403
    assert c["premium"].post(f"/premium/rule-sets/{v}/activate", headers=admin2).status_code == 200

    c["auth"].post("/auth/register", json={"email": "ravi@example.com", "password": "Str0ngPassw0rd"})
    cust = bearer(c["auth"].post("/auth/login", json={"email": "ravi@example.com", "password": "Str0ngPassw0rd"}).json()["access_token"])
    c["customer"].post(
        "/customers/me",
        headers=cust,
        json={
            "full_name": "Ravi K",
            "date_of_birth": "1992-02-02",
            "phone": "+919811111111",
            "address": {"line1": "1 Park St", "city": "Kolkata", "state": "WB", "postal_code": "700016"},
        },
    )
    q = (
        c["policy"]
        .post(
            "/quotes",
            headers=cust,
            json={
                "product": "MOTOR",
                "sum_insured": "600000",
                "term_years": 1,
                "payment_frequency": "MONTHLY",
                "insured": {"full_name": "Ravi K", "date_of_birth": "1992-02-02"},
                "motor": {"registration_number": "WB02AB1234", "make_model": "Maruti Swift", "vehicle_age_years": 3, "claim_free_years": 2},
            },
        )
        .json()
    )
    assert q["rule_set_version"] == v
    pol = c["policy"].post("/policies", json={"quote_id": q["id"], "requested_start_date": str(date.today())}, headers=cust).json()
    platform.pump()
    r = c["admin"].post(f"/admin/reviews/{pol['id']}/decision", json={"decision": "REJECT", "reason": "Vehicle inspection failed"}, headers=admin)
    assert r.status_code == 200
    platform.pump()
    assert c["policy"].get(f"/policies/{pol['id']}", headers=cust).json()["status"] == "REJECTED"
    notice = [d for d in c["document"].get("/documents", params={"doc_type": "NOTICE"}, headers=cust).json()]
    full = c["document"].get(f"/documents/{notice[0]['id']}", headers=cust).json()
    assert "Vehicle inspection failed" in full["sections"][0]["content"]
    assert {"premium.ruleset.activated", "policy.rejected"} <= check_contracts(platform)
