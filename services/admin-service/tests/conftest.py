import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.events import EventEnvelope
from insurance_common.testing import auth_header, base_test_env, mint_token

POLICY = {
    "id": "22222222-2222-2222-2222-222222222222",
    "customer_id": "cust-1",
    "product": "HEALTH",
    "status": "PENDING_REVIEW",
    "sum_insured": "500000.00",
    "gross_annual_premium": "17257.50",
    "insured": {"full_name": "Asha Rao"},
    "premium_breakdown": {"loadings": {"smoker": "0.50"}},
}


class FakePolicy:
    def __init__(self):
        self.status = 200
        self.calls = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.url.path, json.loads(request.content), request.headers["authorization"]))
        return httpx.Response(self.status, json={"detail": "x"} if self.status != 200 else {**POLICY, "status": "APPROVED"})


@pytest.fixture
def policy_svc():
    return FakePolicy()


@pytest.fixture
def app(policy_svc):
    return create_app(Settings(**base_test_env("admin-service")), http_transport=httpx.MockTransport(policy_svc.handler))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def underwriter():
    return auth_header(mint_token(user_id="uw-1", roles=["underwriter"]))


@pytest.fixture
def customer():
    return auth_header(mint_token(user_id="cust-1", roles=["customer"]))


def publish(app, event_type, payload):
    env = EventEnvelope(event_type=event_type, producer="test", tenant="insuranext", payload=payload)
    app.state.ctx.bus.publish(env)
    app.state.ctx.consumer.poll_once(raise_errors=True)
