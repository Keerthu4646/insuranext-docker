"""Acceptance criteria AC-GW-* (docs/specs/gateway.md)."""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.security import TokenVerifier
from insurance_common.testing import AUDIENCE, ISSUER, TENANT, auth_header, mint_token, test_keypair

seen = []


def upstream(request: httpx.Request) -> httpx.Response:
    seen.append(request)
    if request.url.path == "/health/live":
        return httpx.Response(200, json={"status": "ok"})
    return httpx.Response(200, json={"host": request.url.host, "path": request.url.path, "query": str(request.url.query, "utf-8")})


@pytest.fixture
def client():
    seen.clear()
    verifier = TokenVerifier(issuer=ISSUER, audience=AUDIENCE, tenant=TENANT, public_key_pem=test_keypair().public_pem)
    app = create_app(Settings(rate_limit_per_minute=50, login_rate_limit_per_minute=3), transport=httpx.MockTransport(upstream), verifier=verifier)
    with TestClient(app) as c:
        yield c


def test_ac_gw_1_routes_by_first_segment(client):
    h = auth_header(mint_token())
    assert client.get("/api/policies/abc?status=ACTIVE", headers=h).json() == {"host": "policy-service", "path": "/policies/abc", "query": "status=ACTIVE"}
    assert client.get("/api/quotes", headers=h).json()["host"] == "policy-service"
    assert client.get("/api/documents", headers=h).json()["host"] == "document-service"


def test_ac_gw_2_rejects_missing_or_invalid_token_at_edge(client):
    assert client.get("/api/policies").status_code == 401
    assert client.get("/api/policies", headers=auth_header(mint_token(tenant="other"))).status_code == 401
    assert client.get("/api/policies", headers=auth_header(mint_token(ttl=-10))).json()["code"] == "token_expired"
    assert not seen  # nothing reached upstream


def test_ac_gw_3_public_auth_routes_need_no_token(client):
    assert client.post("/api/auth/login", json={}).status_code == 200
    assert client.get("/api/auth/.well-known/jwks.json").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_ac_gw_4_unknown_and_internal_routes_hidden(client):
    h = auth_header(mint_token())
    assert client.get("/api/unknown", headers=h).status_code == 404
    assert client.get("/api/policies/metrics", headers=h).status_code == 404


def test_ac_gw_5_login_rate_limited(client):
    codes = [client.post("/api/auth/login", json={}).status_code for _ in range(5)]
    assert codes[:3] == [200, 200, 200] and codes[3] == 429


def test_ac_gw_6_request_id_and_security_headers(client):
    r = client.get("/api/policies", headers={**auth_header(mint_token()), "X-Request-ID": "abc-123"})
    assert r.headers["x-request-id"] == "abc-123" and r.headers["x-frame-options"] == "DENY"
    assert seen[-1].headers["x-request-id"] == "abc-123"
    assert seen[-1].headers["authorization"].startswith("Bearer ")  # token forwarded for service re-verification


def test_ac_gw_7_body_size_limit(client):
    r = client.post("/api/policies", content=b"x" * 1_000_001, headers={**auth_header(mint_token()), "content-type": "application/json"})
    assert r.status_code == 413


def test_readiness_aggregates_upstreams(client):
    r = client.get("/health/ready").json()
    assert r["status"] == "ok" and len(r["upstreams"]) == 9
