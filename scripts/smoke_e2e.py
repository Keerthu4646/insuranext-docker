#!/usr/bin/env python3
"""Black-box smoke test through the API gateway. Used locally, against docker compose and as the
post-deploy verification step in CD.

  python scripts/smoke_e2e.py --base-url http://localhost:8080 --admin-email ... --admin-password ...
"""

import argparse
import secrets
import string
import sys
import time
import uuid
from datetime import date

import httpx


def wait_for(fn, what: str, timeout: float = 30.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = fn()
        if result:
            return result
        time.sleep(0.5)
    raise SystemExit(f"FAIL: timed out waiting for {what}")


def ok(r: httpx.Response, *codes: int) -> dict:
    if r.status_code not in (codes or (200, 201)):
        raise SystemExit(f"FAIL: {r.request.method} {r.request.url} -> {r.status_code} {r.text[:300]}")
    return r.json() if r.content else {}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:8080")
    ap.add_argument("--admin-email", default="admin@insuranext.example")
    ap.add_argument("--admin-password", default="ChangeMe-Admin1")
    a = ap.parse_args()
    api = httpx.Client(base_url=a.base_url.rstrip("/") + "/api", timeout=20)

    wait_for(lambda: httpx.get(a.base_url + "/health/ready", timeout=5).status_code == 200, "gateway readiness", 90)
    email = f"smoke-{uuid.uuid4().hex[:8]}@example.com"
    ok(api.post("/auth/register", json={"email": email, "password": "Sm0keTestPass"}), 201)
    cust = {"Authorization": "Bearer " + ok(api.post("/auth/login", json={"email": email, "password": "Sm0keTestPass"}))["access_token"]}
    admin = {"Authorization": "Bearer " + ok(api.post("/auth/login", json={"email": a.admin_email, "password": a.admin_password}))["access_token"]}
    print("✓ auth: register/login customer and admin")

    ok(
        api.post(
            "/customers/me",
            headers=cust,
            json={
                "full_name": "Smoke Tester",
                "date_of_birth": "1988-03-03",
                "phone": "+919000000000",
                "address": {"line1": "1 Test Road", "city": "Pune", "state": "MH", "postal_code": "411001"},
            },
        ),
        201,
    )
    quote = ok(
        api.post(
            "/quotes",
            headers=cust,
            json={
                "product": "HEALTH",
                "sum_insured": "300000",
                "term_years": 2,
                "payment_frequency": "MONTHLY",
                "insured": {"full_name": "Smoke Tester", "date_of_birth": "1988-03-03"},
            },
        ),
        201,
    )
    print(f"✓ quote {quote['id'][:8]}: installment INR {quote['installment_amount']} (rule set v{quote['rule_set_version']})")

    pol = ok(api.post("/policies", headers=cust, json={"quote_id": quote["id"], "requested_start_date": str(date.today())}), 201)
    wait_for(lambda: any(r["policy_id"] == pol["id"] for r in ok(api.get("/admin/reviews", headers=admin))), "review task (policy.submitted event)")
    ok(api.post(f"/admin/reviews/{pol['id']}/decision", headers=admin, json={"decision": "APPROVE", "reason": "Smoke test"}))
    print("✓ policy submitted, queued for review and approved")

    pay = ok(api.post("/payments", headers={**cust, "Idempotency-Key": uuid.uuid4().hex}, json={"policy_id": pol["id"], "method": "UPI", "upi_vpa": "smoke@okbank"}), 201)
    assert pay["status"] == "SUCCEEDED", pay
    active = wait_for(lambda: (p := ok(api.get(f"/policies/{pol['id']}", headers=cust)))["status"] == "ACTIVE" and p, "policy activation (payment.completed event)")
    print(f"✓ payment {pay['id'][:8]} → policy {active['policy_number']} ACTIVE, paid until {active['paid_until']}")

    def doc_types():
        types = {d["doc_type"] for d in ok(api.get("/documents", headers=cust, params={"policy_id": pol["id"]}))}
        return types if types >= {"NOTICE", "POLICY_SCHEDULE", "RECEIPT"} else None

    docs = sorted(wait_for(doc_types, "documents"))
    query = {"query": "waiting period for pre-existing conditions", "top_k": 3, "filters": {"product": "HEALTH", "doc_type": "PRODUCT_TERMS"}}
    hits = ok(api.post("/documents/search", headers=cust, json=query))["hits"]
    assert any(h["section_id"] == "waiting_periods" for h in hits), [h["section_id"] for h in hits]
    print(f"✓ documents generated ({docs}) and RAG search returns cited sections {[h['section_id'] for h in hits]}")

    inbox = wait_for(lambda: {n["template_key"] for n in ok(api.get("/notifications/me", headers=cust))} >= {"policy.approved", "policy.activated"}, "notifications")
    print("✓ notifications delivered to in-app inbox")

    # KYC guardrail: a verified government ID is required before filing a claim (BR-CLM-10)
    letters = string.ascii_uppercase
    pan = "".join(secrets.choice(letters) for _ in range(3)) + "P" + secrets.choice(letters) + f"{secrets.randbelow(10000):04d}Z"  # unique per run
    kyc = {"id_type": "PAN", "id_number": pan, "name_on_id": "Smoke Tester", "date_of_birth_on_id": "1988-03-03", "consent": True}
    me = ok(api.post("/customers/me/kyc", headers=cust, json=kyc))
    assert me["kyc_status"] == "SUBMITTED" and pan not in str(me), me
    assert ok(api.post(f"/customers/{me['id']}/kyc/verify", headers=admin))["kyc_status"] == "VERIFIED"
    print(f"✓ KYC: PAN ending {me['kyc_id_last4']} submitted and verified by admin")

    claim = ok(
        api.post(
            "/claims",
            headers=cust,
            json={
                "policy_id": pol["id"],
                "claim_type": "HOSPITALISATION",
                "incident_date": str(date.today()),
                "amount_claimed": "45000.00",
                "description": "Slipped on stairs and broke an ankle; admitted to City Hospital for two days for surgery.",
            },
        ),
        201,
    )
    checked = wait_for(lambda: (c := ok(api.get(f"/claims/{claim['id']}", headers=admin)))["ai_assessment"] and c, "AI claim check (claim.assessed)", 120)
    ai = checked["ai_assessment"]
    print(f"✓ claim {claim['claim_number']} filed; AI claim check: {ai['recommendation']} ({ai['status']}, model {ai['model']}, {len(ai['citations'])} citations)")
    decided = ok(
        api.post(
            f"/claims/{claim['id']}/decide",
            headers=admin,
            json={"decision": "APPROVE", "approved_amount": "40000.00", "reason": "Accidental injury is covered from day one.", "version": checked["row_version"]},
        )
    )
    assert decided["status"] == "APPROVED", decided
    wait_for(
        lambda: any(d["doc_type"] == "CLAIM_DECISION" for d in ok(api.get("/documents", headers=cust, params={"doc_type": "CLAIM_DECISION"}))), "claim decision letter"
    )
    print(f"✓ admin approved INR {decided['approved_amount']}; decision letter generated")

    summary = ok(api.get("/admin/reports/summary", headers=admin))
    assert summary["policies_by_status"].get("ACTIVE", 0) >= 1
    assert api.get("/policies").status_code == 401
    print(f"✓ reports: GWP INR {summary['gross_written_premium']}; edge auth enforced")
    print("SMOKE TEST PASSED")
    return 0 if inbox else 1


if __name__ == "__main__":
    sys.exit(main())
