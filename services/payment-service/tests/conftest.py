import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.events import relay_outbox
from insurance_common.testing import auth_header, base_test_env, mint_token

POLICY_ID = "11111111-1111-1111-1111-111111111111"


class FakePolicyService:
    def __init__(self):
        self.policy = {
            "id": POLICY_ID,
            "customer_id": "cust-1",
            "status": "APPROVED",
            "installment_amount": "11505.00",
            "currency": "INR",
            "payment_frequency": "ANNUAL",
            "term_years": 1,
            "paid_until": None,
            "end_date": None,
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == f"/policies/{POLICY_ID}":
            return httpx.Response(200, json=self.policy)
        return httpx.Response(404, json={})


@pytest.fixture
def policy_svc():
    return FakePolicyService()


@pytest.fixture
def app(policy_svc):
    return create_app(Settings(**base_test_env("payment-service")), http_transport=httpx.MockTransport(policy_svc.handler))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def customer():
    return auth_header(mint_token(user_id="cust-1", roles=["customer"]))


@pytest.fixture
def admin():
    return auth_header(mint_token(user_id="admin-1", roles=["admin"]))


def events(app):
    relay_outbox(app.state.ctx)
    return [e.event_type for e in app.state.ctx.bus.published]
