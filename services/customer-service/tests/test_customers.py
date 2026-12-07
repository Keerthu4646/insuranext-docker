"""Acceptance criteria AC-CUS-* (docs/specs/customer-service.md)."""

from conftest import KYC, PROFILE

from insurance_common.events import relay_outbox
from insurance_common.testing import auth_header, mint_token


def test_ac_cus_1_create_and_get_own_profile(client, customer, app):
    r = client.post("/customers/me", json=PROFILE, headers=customer)
    assert r.status_code == 201
    body = r.json()
    assert body["id"] == "cust-1" and body["email"] == "asha@example.com" and body["kyc_status"] == "PENDING"
    assert client.get("/customers/me", headers=customer).json()["full_name"] == "Asha Rao"
    relay_outbox(app.state.ctx)
    ev = [e for e in app.state.ctx.bus.published if e.event_type == "customer.created"][0]
    assert ev.payload["email"] == "asha@example.com"


def test_ac_cus_2_one_profile_per_customer(client, customer):
    client.post("/customers/me", json=PROFILE, headers=customer)
    assert client.post("/customers/me", json=PROFILE, headers=customer).status_code == 409


def test_ac_cus_3_validation(client, customer):
    assert client.post("/customers/me", json={**PROFILE, "phone": "98765"}, headers=customer).status_code == 422
    assert client.post("/customers/me", json={**PROFILE, "date_of_birth": "2015-01-01"}, headers=customer).status_code == 422
    r = client.post("/customers/me", json={**PROFILE, "national_id_last4": "ABCD123456789"}, headers=customer)
    assert r.status_code == 422 and "ABCD123456789" not in r.text


def test_ac_cus_4_customers_cannot_read_others(client, customer):
    client.post("/customers/me", json=PROFILE, headers=customer)
    other = auth_header(mint_token(user_id="cust-2"))
    assert client.get("/customers/me", headers=other).status_code == 404
    assert client.get("/customers/cust-1", headers=other).status_code == 403
    assert client.get("/customers", headers=other).status_code == 403


def test_ac_cus_5_staff_search_and_admin_kyc(client, customer, admin, underwriter):
    client.post("/customers/me", json=PROFILE, headers=customer)
    assert client.get("/customers", params={"q": "asha"}, headers=underwriter).json()[0]["id"] == "cust-1"
    assert client.post("/customers/cust-1/kyc/verify", headers=underwriter).status_code == 403
    assert client.post("/customers/cust-1/kyc/verify", headers=admin).json()["code"] == "kyc_not_submitted"  # no ID document yet
    assert client.post("/customers/me/kyc", json=KYC, headers=customer).status_code == 200
    r = client.post("/customers/cust-1/kyc/verify", headers=admin)
    assert r.status_code == 200 and r.json()["kyc_status"] == "VERIFIED"
    audit = client.get("/customers/audit-log", headers=admin).json()
    assert {"customer.create", "customer.kyc_apply", "customer.kyc_verify"} <= {a["action"] for a in audit}


def test_ac_cus_6_update_emits_event(client, customer, app):
    client.post("/customers/me", json=PROFILE, headers=customer)
    r = client.put("/customers/me", json={**PROFILE, "phone": "+919000000001"}, headers=customer)
    assert r.status_code == 200 and r.json()["phone"] == "+919000000001"
    relay_outbox(app.state.ctx)
    assert any(e.event_type == "customer.updated" for e in app.state.ctx.bus.published)


def test_staff_cannot_create_customer_profile(client, admin):
    assert client.post("/customers/me", json=PROFILE, headers=admin).status_code == 403


def test_ac_cus_7_kyc_application_guardrails(client, customer, admin):
    client.post("/customers/me", json=PROFILE, headers=customer)
    bad_checksum = {**KYC, "id_number": KYC["id_number"][:-1] + str((int(KYC["id_number"][-1]) + 1) % 10)}
    assert client.post("/customers/me/kyc", json=bad_checksum, headers=customer).json()["code"] == "kyc_invalid_id"
    assert client.post("/customers/me/kyc", json={**KYC, "id_type": "PAN", "id_number": "ABC1234"}, headers=customer).json()["code"] == "kyc_invalid_id"
    assert client.post("/customers/me/kyc", json={**KYC, "name_on_id": "Someone Else"}, headers=customer).json()["code"] == "kyc_details_mismatch"
    assert client.post("/customers/me/kyc", json={**KYC, "date_of_birth_on_id": "1991-04-12"}, headers=customer).json()["code"] == "kyc_details_mismatch"
    assert client.post("/customers/me/kyc", json={**KYC, "consent": False}, headers=customer).status_code == 422

    ok = client.post("/customers/me/kyc", json={**KYC, "name_on_id": "RAO, asha", "id_number": "2345 6789 0124"}, headers=customer)
    assert ok.status_code == 200, ok.text
    body = ok.json()
    assert body["kyc_status"] == "SUBMITTED" and body["kyc_id_type"] == "AADHAAR" and body["kyc_id_last4"] == "0124"
    assert "234567890124" not in ok.text  # the full number is never returned
    assert client.post("/customers/me/kyc", json=KYC, headers=customer).json()["code"] == "kyc_already_submitted"

    rejected = client.post("/customers/cust-1/kyc/reject", json={"reason": "Photo on the ID is unreadable"}, headers=admin).json()
    assert rejected["kyc_status"] == "REJECTED" and rejected["kyc_rejection_reason"].startswith("Photo")
    assert client.post("/customers/me/kyc", json=KYC, headers=customer).json()["kyc_status"] == "SUBMITTED"  # may apply again
    assert client.get("/customers", params={"kyc_status": "SUBMITTED"}, headers=admin).json()[0]["id"] == "cust-1"
    denied = [a for a in client.get("/customers/audit-log", headers=admin).json() if a["outcome"] == "DENIED"]
    assert len(denied) == 4 and all("234567890" not in str(a) for a in denied)


def test_ac_cus_8_same_id_cannot_be_used_on_two_accounts(client, customer, admin):
    from insurance_common.testing import auth_header, mint_token

    client.post("/customers/me", json=PROFILE, headers=customer)
    assert client.post("/customers/me/kyc", json=KYC, headers=customer).status_code == 200
    other = auth_header(mint_token(user_id="cust-9", roles=["customer"], email="twin@example.com"))
    client.post("/customers/me", json=PROFILE, headers=other)
    assert client.post("/customers/me/kyc", json=KYC, headers=other).json()["code"] == "kyc_id_in_use"


def test_staff_record_access_is_logged(client, customer, underwriter, admin):
    client.post("/customers/me", json=PROFILE, headers=customer)
    client.get("/customers/cust-1", headers=underwriter)
    views = [a for a in client.get("/customers/audit-log", headers=admin).json() if a["action"] == "customer.view"]
    assert views and views[0]["actor_id"] == "uw-1"
