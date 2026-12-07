"""Acceptance criteria AC-NOT-* (docs/specs/notification-service.md)."""

from conftest import publish

CONTACT = {"customer_id": "cust-1", "email": "asha@example.com", "phone": "+919876543210", "full_name": "Asha Rao"}
POLICY = {"id": "pol-1", "customer_id": "cust-1", "product": "HEALTH", "installment_amount": "11505.00", "status": "APPROVED"}


def test_ac_not_1_lifecycle_event_creates_inapp_and_email(client, app, customer, sent):
    publish(app, "customer.created", CONTACT)
    publish(app, "policy.approved", POLICY)
    inbox = client.get("/notifications/me", headers=customer).json()
    assert len(inbox) == 1
    assert "Asha Rao" in inbox[0]["body"] and "11505.00" in inbox[0]["body"]
    assert sent.emails and sent.emails[0][0] == "asha@example.com"
    assert sent.sms  # approved template includes SMS


def test_ac_not_2_missing_contact_skips_email_but_keeps_inapp(client, app, admin):
    publish(app, "policy.submitted", {**POLICY, "status": "PENDING_REVIEW"})
    rows = client.get("/notifications", params={"customer_id": "cust-1"}, headers=admin).json()
    by_channel = {r["channel"]: r["status"] for r in rows}
    assert by_channel == {"IN_APP": "SENT", "EMAIL": "SKIPPED"}


def test_ac_not_3_unknown_placeholders_do_not_fail(client, app, admin, customer):
    client.put("/notifications/templates/policy.approved", headers=admin, json={"subject": "Hi $unknown_var", "body": "Body $nope", "channels": ["IN_APP"]})
    publish(app, "policy.approved", POLICY)
    assert client.get("/notifications/me", headers=customer).json()[0]["subject"] == "Hi $unknown_var"


def test_ac_not_4_broadcast_admin_only_and_audited(client, app, admin, customer):
    publish(app, "customer.created", CONTACT)
    publish(app, "customer.created", {**CONTACT, "customer_id": "cust-2"})
    body = {"audience": "ALL", "subject": "Diwali offer", "body": "10% off renewals", "channels": ["IN_APP"]}
    assert client.post("/notifications/send", json=body, headers=customer).status_code == 403
    r = client.post("/notifications/send", json=body, headers=admin)
    assert r.status_code == 201 and r.json() == {"recipients": 2, "notifications_created": 2}
    assert client.get("/notifications/me", headers=customer).json()[0]["subject"] == "Diwali offer"
    audit = client.get("/notifications/audit-log", params={"action": "notification.broadcast"}, headers=admin).json()
    assert audit[0]["details"]["recipients"] == 2


def test_ac_not_5_mark_read_and_isolation(client, app, customer):
    from insurance_common.testing import auth_header, mint_token

    publish(app, "policy.approved", POLICY)
    nid = client.get("/notifications/me", headers=customer).json()[0]["id"]
    other = auth_header(mint_token(user_id="cust-2"))
    assert client.post(f"/notifications/me/{nid}/read", headers=other).status_code == 404
    assert client.post(f"/notifications/me/{nid}/read", headers=customer).json()["read_at"]
    assert client.get("/notifications/me", params={"unread_only": True}, headers=customer).json() == []


def test_ac_not_6_duplicate_event_delivered_once(client, app, customer):
    env = publish(app, "policy.approved", POLICY)
    assert app.state.ctx.consumer.handle(env) is False
    assert len(client.get("/notifications/me", headers=customer).json()) == 1


def test_document_generated_in_app_only(client, app, admin):
    publish(app, "document.generated", {"document_id": "d1", "customer_id": "cust-1", "title": "Policy Schedule", "doc_type": "POLICY_SCHEDULE"})
    rows = client.get("/notifications", headers=admin).json()
    assert [r["channel"] for r in rows] == ["IN_APP"] and "Policy Schedule" in rows[0]["subject"]


def test_templates_seeded_and_listed(client, admin):
    keys = {t["key"] for t in client.get("/notifications/templates", headers=admin).json()}
    assert {"policy.approved", "payment.completed", "broadcast"} <= keys


def test_ac_not_7_claim_lifecycle_messages(client, app, customer, sent):
    publish(app, "customer.created", CONTACT)
    claim = {"id": "c1", "customer_id": "cust-1", "claim_number": "CLM-2026-00000042", "policy_number": "POL-HEALTH-2026-00001234", "amount_claimed": "85000.00"}
    publish(app, "claim.submitted", {**claim, "status": "SUBMITTED"})
    publish(app, "claim.info_requested", {**claim, "status": "INFO_REQUESTED", "info_request": "Please upload the discharge summary."})
    publish(app, "claim.approved", {**claim, "status": "APPROVED", "approved_amount": "80000.00"})
    inbox = client.get("/notifications/me", headers=customer).json()
    subjects = [n["subject"] for n in inbox]
    assert "We received your claim CLM-2026-00000042" in subjects
    assert "Action needed on claim CLM-2026-00000042" in subjects
    assert "Claim CLM-2026-00000042 approved – INR 80000.00" in subjects
    assert any("discharge summary" in n["body"] for n in inbox)
    assert any("approved for INR 80000.00" in text for _, text, _ in sent.sms)
