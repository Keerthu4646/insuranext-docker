"""Test helpers shared by all services (verification harness)."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import httpx
import jwt
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

ISSUER = "insurance-auth"
AUDIENCE = "insurance-platform"
TENANT = "insuranext"


@dataclass(frozen=True)
class KeyPair:
    private_pem: str
    public_pem: str


@lru_cache(maxsize=1)
def test_keypair() -> KeyPair:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    pub = key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return KeyPair(priv, pub)


def mint_token(
    user_id: str | None = None,
    roles: list[str] | None = None,
    email: str = "user@example.com",
    *,
    ttl: int = 900,
    tenant: str = TENANT,
    typ: str = "access",
    kp: KeyPair | None = None,
) -> str:
    kp = kp or test_keypair()
    now = int(time.time())
    claims = {
        "sub": user_id or str(uuid.uuid4()),
        "email": email,
        "roles": roles or ["customer"],
        "tenant": tenant,
        "typ": typ,
        "iss": ISSUER,
        "aud": AUDIENCE,
        "iat": now,
        "exp": now + ttl,
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(claims, kp.private_pem, algorithm="RS256", headers={"kid": "test"})


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def base_test_env(service_name: str) -> dict[str, Any]:
    return {
        "service_name": service_name,
        "environment": "test",
        "database_url": "sqlite://",
        "db_auto_create": True,
        "workers_enabled": False,
        "redis_url": None,
        "jwt_public_key": test_keypair().public_pem,
    }


class RoutingTransport(httpx.BaseTransport):
    """Routes outbound calls by hostname to in-process ASGI apps (via Starlette TestClient)."""

    def __init__(self, routes: dict[str, Any]) -> None:
        self.routes = routes  # host -> TestClient

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        client = self.routes.get(request.url.host)
        if client is None:
            return httpx.Response(503, json={"detail": f"no route for {request.url.host}"})
        path = request.url.raw_path.decode()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length")}
        r = client.request(request.method, path, headers=headers, content=request.read())
        return httpx.Response(r.status_code, headers={k: v for k, v in r.headers.items() if k.lower() != "content-encoding"}, content=r.content)


def assert_matches_contract(app, spec_path: str) -> None:
    """Contract test: the running app's OpenAPI must match the committed spec (no drift).

    Compares paths, methods, status codes, request/response schema references and
    component schemas. Regenerate the spec deliberately with `make spec` after an approved change.
    """
    with open(spec_path, encoding="utf-8") as f:
        committed = yaml.safe_load(f)
    live = app.openapi()

    def surface(doc: dict) -> dict:
        out = {}
        for path, ops in doc.get("paths", {}).items():
            for method, op in ops.items():
                out[f"{method.upper()} {path}"] = {
                    "responses": sorted(op.get("responses", {}).keys()),
                    "params": sorted((p["name"], p["in"], p.get("required", False)) for p in op.get("parameters", [])),
                    "body": op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema"),
                }
        return out

    live_s, committed_s = surface(live), surface(committed)
    missing = set(committed_s) - set(live_s)
    extra = set(live_s) - set(committed_s)
    assert not missing, f"Operations in spec but not implemented: {sorted(missing)}"
    assert not extra, f"Operations implemented but not in spec: {sorted(extra)}"
    for op, s in committed_s.items():
        assert live_s[op] == s, f"Contract drift in {op}: spec={s} live={live_s[op]}"
    assert live.get("components", {}).get("schemas", {}) == committed.get("components", {}).get("schemas", {}), "Component schema drift"


def load_event_contracts(path: str) -> dict[str, list[str]]:
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return {k: v for k, v in data.items() if not k.startswith("_")}


def assert_event_contract(envelope, contracts: dict[str, list[str]]) -> None:
    """Producer/consumer contract: the event type is catalogued and carries every required key."""
    assert envelope.event_type in contracts, f"Uncatalogued event type {envelope.event_type}"
    missing = set(contracts[envelope.event_type]) - set(envelope.payload)
    assert not missing, f"{envelope.event_type} missing keys {sorted(missing)}"
    assert envelope.tenant and envelope.producer and envelope.event_id
