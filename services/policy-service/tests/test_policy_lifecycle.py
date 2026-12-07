"""Acceptance criteria AC-POL-* (docs/specs/policy-service.md)."""

from datetime import UTC, date, datetime, timedelta

from conftest import QUOTE_REQ, events, start_date

from insurance_common.events import EventEnvelope


def quote(client, headers, **kw):
    return client.post("/quotes", json={**QUOTE_REQ, **kw}, headers=headers)


def buy(client, headers, quote_id, days=1):
    return client.post("/policies", json={"quote_id": quote_id, "requested_start_date": start_date(days)}, headers=headers)


def pay(app, policy_id, when=None, payment_id="pay-1"):
    env = EventEnvelope(
        event_type="payment.completed",
        producer="payment-service",
        tenant="insuranext",
        payload={"id": payment_id, "policy_id": policy_id, "customer_id": "cust-1", "amount": "11505.00", "paid_at": (when or datetime.now(UTC)).isoformat()},
    )
    app.state.ctx.bus.publish(env)
    app.state.ctx.consumer.poll_once(raise_errors=True)
    return env


def test_ac_pol_1_quote_requires_profile(client, customer, upstreams):
    upstreams.profile_exists = False
    r = quote(client, customer)
    assert r.status_code == 422 and r.json()["rule"] == "BR-POL-1"


def test_ac_pol_2_quote_priced_by_premium_service_with_token_propagation(client, customer, upstreams, app):
    r = quote(client, customer)
    assert r.status_code == 201
    q = r.json()
    assert q["installment_amount"] == "11505.00" and q["rule_set_version"] == 1 and q["status"] == "ACTIVE"
    assert date.fromisoformat(q["valid_until"]) >= date.today() + timedelta(days=29)
    assert all(auth and auth.startswith("Bearer ") for _, _, auth in upstreams.calls)
    assert "quote.created" in [e.event_type for e in events(app)]


def test_ac_pol_3_ineligible_passes_rule_through(client, customer, upstreams):
    upstreams.premium_status = 422
    r = quote(client, customer)
    assert r.status_code == 422 and r.json()["rule"] == "BR-PRM-4"


def test_ac_pol_4_motor_requires_motor_details(client, customer):
    assert quote(client, customer, product="MOTOR").status_code == 422


def test_ac_pol_5_purchase_creates_pending_review_and_converts_quote(client, customer, app):
    qid = quote(client, customer).json()["id"]
    r = buy(client, customer, qid)
    assert r.status_code == 201 and r.json()["status"] == "PENDING_REVIEW"
    assert client.get(f"/quotes/{qid}", headers=customer).json()["status"] == "CONVERTED"
    assert buy(client, customer, qid).json()["rule"] == "BR-POL-3"  # cannot buy twice
    assert "policy.submitted" in [e.event_type for e in events(app)]


def test_ac_pol_6_start_date_window(client, customer):
    qid = quote(client, customer).json()["id"]
    assert buy(client, customer, qid, days=-1).json()["rule"] == "BR-POL-9"
    assert buy(client, customer, qid, days=61).json()["rule"] == "BR-POL-9"


def test_ac_pol_7_expired_quote_cannot_be_bought(client, customer, app):
    from app.models import Quote

    qid = quote(client, customer).json()["id"]
    with app.state.ctx.db.session() as s:
        s.get(Quote, qid).valid_until = date.today() - timedelta(days=1)
    r = buy(client, customer, qid)
    assert r.status_code == 422 and r.json()["code"] == "quote_not_active"


def test_ac_pol_8_ownership_isolation(client, customer, other_customer):
    qid = quote(client, customer).json()["id"]
    pid = buy(client, customer, qid).json()["id"]
    assert client.get(f"/policies/{pid}", headers=other_customer).status_code == 404
    assert client.get("/policies", headers=other_customer).json() == []
    assert client.get(f"/quotes/{qid}", headers=other_customer).status_code == 404


def test_ac_pol_9_decision_rules(client, customer, underwriter, app):
    pid = buy(client, customer, quote(client, customer).json()["id"]).json()["id"]
    assert client.post(f"/policies/{pid}/decision", json={"decision": "APPROVE"}, headers=customer).status_code == 403
    assert client.post(f"/policies/{pid}/decision", json={"decision": "REJECT", "reason": "no"}, headers=underwriter).status_code == 422
    r = client.post(f"/policies/{pid}/decision", json={"decision": "REJECT", "reason": "High risk occupation"}, headers=underwriter)
    assert r.status_code == 200 and r.json()["status"] == "REJECTED" and r.json()["decision_by"] == "uw-1"
    again = client.post(f"/policies/{pid}/decision", json={"decision": "APPROVE"}, headers=underwriter)
    assert again.status_code == 409
    ev = [e for e in events(app) if e.event_type == "policy.rejected"][0]
    assert ev.payload["decision_reason"] == "High risk occupation" and ev.payload["reviewer_id"] == "uw-1"


def test_ac_pol_10_payment_activates_policy(client, customer, underwriter, app):
    pid = buy(client, customer, quote(client, customer).json()["id"], days=5).json()["id"]
    client.post(f"/policies/{pid}/decision", json={"decision": "APPROVE"}, headers=underwriter)
    pay(app, pid)
    p = client.get(f"/policies/{pid}", headers=customer).json()
    assert p["status"] == "ACTIVE"
    assert p["policy_number"].startswith(f"POL-HEALTH-{p['start_date'][:4]}-") and len(p["policy_number"]) == 24
    start = date.fromisoformat(p["start_date"])
    assert start == date.today() + timedelta(days=5)  # requested start is later than payment date
    assert p["end_date"] == str(date(start.year + 1, start.month, start.day) - timedelta(days=1))
    assert p["paid_until"] == p["end_date"]  # annual, 1-year term
    hist = [h["to_status"] for h in client.get(f"/policies/{pid}/history", headers=customer).json()]
    assert hist == ["PENDING_REVIEW", "APPROVED", "ACTIVE"]
    assert "policy.activated" in [e.event_type for e in events(app)]


def test_ac_pol_11_monthly_installments_advance_paid_until(client, customer, underwriter, app):
    pid = buy(client, customer, quote(client, customer, payment_frequency="MONTHLY").json()["id"], days=0).json()["id"]
    client.post(f"/policies/{pid}/decision", json={"decision": "APPROVE"}, headers=underwriter)
    pay(app, pid, payment_id="p1")
    first = client.get(f"/policies/{pid}", headers=customer).json()
    pay(app, pid, payment_id="p2")
    second = client.get(f"/policies/{pid}", headers=customer).json()
    assert date.fromisoformat(second["paid_until"]) > date.fromisoformat(first["paid_until"])
    assert second["installment_amount"] == "1006.69"


def test_ac_pol_12_event_handling_is_idempotent(client, customer, underwriter, app):
    pid = buy(client, customer, quote(client, customer).json()["id"]).json()["id"]
    client.post(f"/policies/{pid}/decision", json={"decision": "APPROVE"}, headers=underwriter)
    env = pay(app, pid)
    num = client.get(f"/policies/{pid}", headers=customer).json()["policy_number"]
    assert app.state.ctx.consumer.handle(env) is False  # duplicate delivery ignored
    assert client.get(f"/policies/{pid}", headers=customer).json()["policy_number"] == num


def test_ac_pol_13_cancellation_rules(client, customer, underwriter, admin, app):
    pid = buy(client, customer, quote(client, customer).json()["id"]).json()["id"]
    client.post(f"/policies/{pid}/decision", json={"decision": "APPROVE"}, headers=underwriter)
    pay(app, pid)
    assert client.post(f"/policies/{pid}/cancel", json={"reason": "changed my mind"}, headers=customer).status_code == 409
    r = client.post(f"/policies/{pid}/cancel", json={"reason": "Fraud investigation"}, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    pid2 = buy(client, customer, quote(client, customer).json()["id"]).json()["id"]
    assert client.post(f"/policies/{pid2}/cancel", json={"reason": "changed my mind"}, headers=customer).json()["status"] == "CANCELLED"


def test_ac_pol_14_staff_list_and_filters(client, customer, underwriter):
    buy(client, customer, quote(client, customer).json()["id"])
    r = client.get("/policies", params={"status": "PENDING_REVIEW"}, headers=underwriter).json()
    assert len(r) == 1 and r[0]["customer_id"] == "cust-1"


def test_kyc_required_when_enabled(settings, upstreams, customer):
    import httpx
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(settings.model_copy(update={"policy_require_kyc": True}), http_transport=httpx.MockTransport(upstreams.handler))
    with TestClient(app) as c:
        assert quote(c, customer).json()["code"] == "kyc_required"
        upstreams.kyc = "VERIFIED"
        assert quote(c, customer).status_code == 201


def test_auto_approve_when_configured(settings, upstreams, customer):
    from decimal import Decimal

    import httpx
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(settings.model_copy(update={"policy_auto_approve_max_si": Decimal("1000000")}), http_transport=httpx.MockTransport(upstreams.handler))
    with TestClient(app) as c:
        r = buy(c, customer, quote(c, customer).json()["id"])
        assert r.json()["status"] == "APPROVED" and r.json()["decision_by"] == "system"


def test_audit_trail(client, customer, underwriter, admin):
    pid = buy(client, customer, quote(client, customer).json()["id"]).json()["id"]
    client.post(f"/policies/{pid}/decision", json={"decision": "APPROVE"}, headers=underwriter)
    actions = {a["action"] for a in client.get("/policies/audit-log", params={"resource_id": pid}, headers=admin).json()}
    assert {"policy.submit", "policy.approve"} <= actions
