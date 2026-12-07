"""Acceptance criteria AC-AUTH-* (docs/specs/auth-service.md)."""

import jwt
from conftest import ADMIN, register

from insurance_common.testing import auth_header


def test_ac_auth_1_register_creates_customer_and_never_returns_hash(client, app):
    r = register(client)
    assert r.status_code == 201
    body = r.json()
    assert body["roles"] == ["customer"]
    assert "password" not in str(body) and "hash" not in str(body)
    events = [e.event_type for e in _publish(app)]
    assert "user.registered" in events


def _publish(app):
    from insurance_common.events import relay_outbox

    ctx = app.state.ctx
    relay_outbox(ctx)
    return ctx.bus.published


def test_ac_auth_2_weak_password_rejected(client):
    r = register(client, password="alllowercase1")
    assert r.status_code == 422
    assert "alllowercase1" not in r.text  # guardian: input not echoed


def test_ac_auth_3_duplicate_email_conflict(client):
    register(client)
    r = register(client, email="JANE@example.com")
    assert r.status_code == 409


def test_ac_auth_4_login_returns_valid_rs256_token_verifiable_by_jwks(client):
    register(client)
    r = client.post("/auth/login", json={"email": "jane@example.com", "password": "Str0ngPassw0rd"})
    assert r.status_code == 200
    tok = r.json()
    jwks = client.get("/auth/.well-known/jwks.json").json()
    key = jwt.PyJWK(jwks["keys"][0]).key
    claims = jwt.decode(tok["access_token"], key, algorithms=["RS256"], audience="insurance-platform")
    assert claims["roles"] == ["customer"] and claims["tenant"] == "insuranext" and claims["typ"] == "access"
    me = client.get("/auth/me", headers=auth_header(tok["access_token"]))
    assert me.status_code == 200 and me.json()["email"] == "jane@example.com"


def test_ac_auth_5_lockout_after_five_failures(client):
    register(client)
    for _ in range(5):
        assert client.post("/auth/login", json={"email": "jane@example.com", "password": "WrongPassw0rd"}).status_code == 401
    r = client.post("/auth/login", json={"email": "jane@example.com", "password": "Str0ngPassw0rd"})
    assert r.status_code == 401 and r.json()["code"] == "account_locked"


def test_ac_auth_6_unknown_email_same_error_as_wrong_password(client):
    r = client.post("/auth/login", json={"email": "nobody@example.com", "password": "Whatever123"})
    assert r.status_code == 401 and r.json()["code"] == "invalid_credentials"


def test_ac_auth_7_refresh_rotates_and_detects_reuse(client):
    register(client)
    t1 = client.post("/auth/login", json={"email": "jane@example.com", "password": "Str0ngPassw0rd"}).json()
    t2 = client.post("/auth/refresh", json={"refresh_token": t1["refresh_token"]})
    assert t2.status_code == 200
    reuse = client.post("/auth/refresh", json={"refresh_token": t1["refresh_token"]})
    assert reuse.status_code == 401 and reuse.json()["code"] == "token_reuse"
    # whole family revoked
    assert client.post("/auth/refresh", json={"refresh_token": t2.json()["refresh_token"]}).status_code == 401


def test_ac_auth_8_logout_revokes_refresh_token(client):
    register(client)
    t = client.post("/auth/login", json={"email": "jane@example.com", "password": "Str0ngPassw0rd"}).json()
    assert client.post("/auth/logout", json={"refresh_token": t["refresh_token"]}).status_code == 204
    assert client.post("/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code == 401


def test_ac_auth_9_only_admin_creates_staff(client, admin_token):
    register(client)
    cust = client.post("/auth/login", json={"email": "jane@example.com", "password": "Str0ngPassw0rd"}).json()["access_token"]
    body = {"email": "uw@insuranext.example", "password": "Underwr1terPass", "roles": ["underwriter"]}
    assert client.post("/auth/users", json=body, headers=auth_header(cust)).status_code == 403
    r = client.post("/auth/users", json=body, headers=auth_header(admin_token))
    assert r.status_code == 201 and r.json()["roles"] == ["underwriter"]


def test_ac_auth_10_register_cannot_escalate_role(client):
    r = client.post("/auth/register", json={"email": "x@example.com", "password": "Str0ngPassw0rd", "roles": ["admin"]})
    assert r.status_code == 422  # extra fields forbidden


def test_ac_auth_11_admin_can_disable_user_and_action_is_audited(client, admin_token):
    uid = register(client).json()["id"]
    r = client.patch(f"/auth/users/{uid}", json={"is_active": False}, headers=auth_header(admin_token))
    assert r.status_code == 200 and r.json()["is_active"] is False
    login = client.post("/auth/login", json={"email": "jane@example.com", "password": "Str0ngPassw0rd"})
    assert login.status_code == 401
    audit = client.get("/auth/audit-log", params={"action": "user.update"}, headers=auth_header(admin_token)).json()
    assert audit and audit[0]["resource_id"] == uid


def test_missing_and_tampered_tokens_rejected(client, admin_token):
    assert client.get("/auth/me").status_code == 401
    bad = admin_token[:-4] + "AAAA"
    assert client.get("/auth/me", headers=auth_header(bad)).status_code == 401


def test_admin_bootstrap_is_idempotent(app, client):
    # Running the startup hook again must not create a duplicate admin
    from app.domain import bootstrap_admin

    bootstrap_admin(app.state.ctx)
    tok = client.post("/auth/login", json=ADMIN).json()["access_token"]
    users = client.get("/auth/users", params={"role": "admin"}, headers=auth_header(tok)).json()
    assert len(users) == 1


def test_health_endpoints(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").json()["checks"]["database"] == "ok"
