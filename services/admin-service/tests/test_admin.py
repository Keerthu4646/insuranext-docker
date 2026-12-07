"""Acceptance criteria AC-ADM-* (docs/specs/admin-service.md)."""

from conftest import POLICY, publish

PID = POLICY["id"]


def test_ac_adm_1_submitted_policy_appears_in_queue_with_risk_flags(client, app, underwriter):
    publish(app, "policy.submitted", POLICY)
    q = client.get("/admin/reviews", headers=underwriter).json()
    assert len(q) == 1 and q[0]["risk_flags"] == ["smoker"] and q[0]["insured_name"] == "Asha Rao"


def test_ac_adm_2_customers_have_no_access(client, app, customer):
    assert client.get("/admin/reviews", headers=customer).status_code == 403
    assert client.get("/admin/reports/summary", headers=customer).status_code == 403


def test_ac_adm_3_decision_delegates_to_policy_service_with_staff_token(client, app, underwriter, policy_svc):
    publish(app, "policy.submitted", POLICY)
    r = client.post(f"/admin/reviews/{PID}/decision", json={"decision": "APPROVE"}, headers=underwriter)
    assert r.status_code == 200 and r.json()["status"] == "APPROVED" and r.json()["decided_by"] == "uw-1"
    path, body, auth = policy_svc.calls[0]
    assert path == f"/policies/{PID}/decision" and body["decision"] == "APPROVE" and auth == underwriter["Authorization"]
    assert client.get("/admin/reviews", headers=underwriter).json() == []


def test_ac_adm_4_reject_requires_reason(client, app, underwriter):
    publish(app, "policy.submitted", POLICY)
    assert client.post(f"/admin/reviews/{PID}/decision", json={"decision": "REJECT"}, headers=underwriter).status_code == 422


def test_ac_adm_5_conflict_from_policy_service_is_surfaced(client, app, underwriter, policy_svc):
    publish(app, "policy.submitted", POLICY)
    policy_svc.status = 409
    assert client.post(f"/admin/reviews/{PID}/decision", json={"decision": "APPROVE"}, headers=underwriter).status_code == 409


def test_ac_adm_6_notes_and_assignment(client, app, underwriter):
    publish(app, "policy.submitted", POLICY)
    assert client.post(f"/admin/reviews/{PID}/assign", json={}, headers=underwriter).json()["assigned_to"] == "uw-1"
    client.post(f"/admin/reviews/{PID}/notes", json={"note": "Requested medical report"}, headers=underwriter)
    d = client.get(f"/admin/reviews/{PID}", headers=underwriter).json()
    assert d["notes"][0]["note"] == "Requested medical report" and d["snapshot"]["id"] == PID


def test_ac_adm_7_report_summary(client, app, underwriter):
    publish(app, "policy.submitted", POLICY)
    publish(app, "policy.approved", {**POLICY, "status": "APPROVED", "reviewer_id": "uw-1"})
    publish(app, "policy.activated", {**POLICY, "status": "ACTIVE"})
    publish(app, "payment.completed", {"id": "pay-1", "policy_id": PID, "amount": "17257.50", "status": "SUCCEEDED"})
    publish(app, "payment.failed", {"id": "pay-0", "policy_id": PID, "amount": "17257.50", "status": "FAILED"})
    r = client.get("/admin/reports/summary", headers=underwriter).json()
    assert r["policies_by_status"] == {"ACTIVE": 1}
    assert r["gross_written_premium"] == "17257.50" and r["payments_collected"] == "17257.50"
    assert r["failed_payments"] == 1 and r["approval_rate"] == 1.0 and r["pending_reviews"] == 0
