from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.events import relay_outbox
from insurance_common.testing import auth_header, base_test_env, mint_token

POLICY_ID = "11111111-1111-1111-1111-111111111111"
TODAY = date.today()


class FakePolicyService:
    def __init__(self):
        self.policy = {
            "id": POLICY_ID,
            "customer_id": "cust-1",
            "status": "ACTIVE",
            "product": "HEALTH",
            "policy_number": "POL-HEALTH-2026-00001234",
            "sum_insured": "500000.00",
            "currency": "INR",
            "insured": {"full_name": "Asha Rao"},
            "start_date": str(TODAY - timedelta(days=90)),
            "end_date": str(TODAY + timedelta(days=275)),
            "paid_until": str(TODAY + timedelta(days=275)),
        }

        self.kyc = {"cust-1": "VERIFIED", "cust-2": "VERIFIED"}

    def handler(self, request: httpx.Request) -> httpx.Response:
        """Fakes policy-service and customer-service (KYC status)."""
        if request.url.path == f"/policies/{POLICY_ID}":
            return httpx.Response(200, json=self.policy)
        if request.url.path.startswith("/customers/"):
            who = request.url.path.rsplit("/", 1)[1]
            if who == "me":
                import jwt

                who = jwt.decode(request.headers["authorization"].split()[1], options={"verify_signature": False})["sub"]
            if who in self.kyc:
                return httpx.Response(200, json={"id": who, "kyc_status": self.kyc[who]})
        return httpx.Response(404, json={})


@pytest.fixture
def policy_svc():
    return FakePolicyService()


@pytest.fixture
def app(policy_svc):
    return create_app(Settings(**base_test_env("claims-service")), http_transport=httpx.MockTransport(policy_svc.handler))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def customer():
    return auth_header(mint_token(user_id="cust-1", roles=["customer"]))


@pytest.fixture
def other():
    return auth_header(mint_token(user_id="cust-2", roles=["customer"]))


@pytest.fixture
def underwriter():
    return auth_header(mint_token(user_id="uw-1", roles=["underwriter"]))


@pytest.fixture
def admin():
    return auth_header(mint_token(user_id="admin-1", roles=["admin"]))


def claim_body(**kw):
    return {
        "policy_id": POLICY_ID,
        "claim_type": "HOSPITALISATION",
        "incident_date": str(TODAY - timedelta(days=3)),
        "amount_claimed": "85000.00",
        "description": "Admitted to City Hospital for 3 days with dengue fever; bills and discharge summary available.",
        **kw,
    }


def published(app):
    relay_outbox(app.state.ctx)
    return app.state.ctx.bus.published
