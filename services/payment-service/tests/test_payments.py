"""Acceptance criteria AC-PAY-* (docs/specs/payment-service.md)."""

from conftest import POLICY_ID, events

from insurance_common.testing import auth_header, mint_token

CARD = {"policy_id": POLICY_ID, "method": "CARD", "card_token": "tok_visa_4242"}


def pay(client, headers, key="key-00000001", body=None):
    return client.post("/payments", json=body or CARD, headers={**headers, "Idempotency-Key": key})


def test_ac_pay_1_amount_comes_from_policy(client, customer, app):
    r = pay(client, customer, body={**CARD, "amount": "1.00"})
    assert r.status_code == 422  # clients cannot send amounts
    r = pay(client, customer)
    assert r.status_code == 201
    body = r.json()
    assert body["amount"] == "11505.00" and body["status"] == "SUCCEEDED" and body["method_masked"] == "card ****4242"
    assert "payment.completed" in events(app)


def test_ac_pay_2_idempotency(client, customer):
    first = pay(client, customer)
    replay = pay(client, customer)
    assert replay.status_code == 200 and replay.json()["id"] == first.json()["id"]
    conflict = pay(client, customer, body={**CARD, "card_token": "tok_other_9999"})
    assert conflict.status_code == 409
    assert client.post("/payments", json=CARD, headers=customer).status_code == 422  # header mandatory


def test_ac_pay_3_policy_must_be_payable(client, customer, policy_svc):
    policy_svc.policy["status"] = "PENDING_REVIEW"
    r = pay(client, customer)
    assert r.status_code == 422 and r.json()["code"] == "policy_not_payable"


def test_ac_pay_4_fully_paid_policy_rejected(client, customer):
    assert pay(client, customer, key="key-00000001").status_code == 201
    r = pay(client, customer, key="key-00000002")
    assert r.status_code == 422 and r.json()["code"] == "fully_paid"


def test_ac_pay_5_raw_card_numbers_rejected_and_not_echoed(client, customer):
    r = pay(client, customer, body={**CARD, "card_token": "tok_4111111111111111"})
    assert r.status_code == 422 and "4111111111111111" not in r.text


def test_ac_pay_6_declined_payment_recorded_as_failed(client, customer, app):
    r = pay(client, customer, body={"policy_id": POLICY_ID, "method": "UPI", "upi_vpa": "asha@fail"})
    assert r.status_code == 201 and r.json()["status"] == "FAILED" and r.json()["method_masked"] == "a***@fail"
    assert "payment.failed" in events(app)


def test_ac_pay_7_other_customers_cannot_pay_or_view(client, customer):
    other = auth_header(mint_token(user_id="cust-2", roles=["customer"]))
    assert pay(client, other).status_code == 404
    pid = pay(client, customer).json()["id"]
    assert client.get(f"/payments/{pid}", headers=other).status_code == 404
    assert client.get("/payments", headers=other).json() == []


def test_ac_pay_8_refund_admin_only(client, customer, admin, app):
    pid = pay(client, customer).json()["id"]
    assert client.post(f"/payments/{pid}/refund", json={"reason": "Policy cancelled"}, headers=customer).status_code == 403
    r = client.post(f"/payments/{pid}/refund", json={"reason": "Policy cancelled"}, headers=admin)
    assert r.status_code == 200 and r.json()["status"] == "REFUNDED"
    assert client.post(f"/payments/{pid}/refund", json={"reason": "again please"}, headers=admin).status_code == 409
    assert "payment.refunded" in events(app)
    assert client.get("/payments/audit-log", params={"action": "payment.refund"}, headers=admin).json()
