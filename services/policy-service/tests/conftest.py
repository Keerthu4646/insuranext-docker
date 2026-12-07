import json
from datetime import date, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.events import relay_outbox
from insurance_common.testing import auth_header, base_test_env, mint_token

BREAKDOWN = {
    "product": "HEALTH",
    "rule_set_version": 1,
    "currency": "INR",
    "sum_insured": "500000",
    "term_years": 1,
    "age": 36,
    "base_premium": "7500.00",
    "age_factor": "1.3",
    "loadings": {},
    "loading_pct": "0",
    "discounts": {},
    "discount_pct": "0",
    "min_premium_applied": False,
    "net_annual_premium": "9750.00",
    "tax_rate": "0.18",
    "tax_amount": "1755.00",
    "gross_annual_premium": "11505.00",
    "payment_frequency": "ANNUAL",
    "installments_per_year": 1,
    "installment_amount": "11505.00",
}

QUOTE_REQ = {
    "product": "HEALTH",
    "sum_insured": "500000",
    "term_years": 1,
    "payment_frequency": "ANNUAL",
    "insured": {"full_name": "Asha Rao", "date_of_birth": "1990-04-12"},
}


class Upstreams:
    """Fake customer & premium services (contract-shaped responses)."""

    def __init__(self):
        self.profile_exists = True
        self.kyc = "PENDING"
        self.premium_status = 200
        self.calls = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls.append((request.url.host, request.url.path, request.headers.get("authorization")))
        if request.url.host == "customer-service":
            if not self.profile_exists:
                return httpx.Response(404, json={"code": "profile_not_found"})
            return httpx.Response(200, json={"id": "cust-1", "kyc_status": self.kyc})
        if request.url.host == "premium-service":
            if self.premium_status == 422:
                return httpx.Response(422, json={"detail": "Age 70 outside eligible range", "rule": "BR-PRM-4", "code": "ineligible_age"})
            body = json.loads(request.content)
            b = dict(BREAKDOWN, payment_frequency=body["payment_frequency"])
            if body["payment_frequency"] == "MONTHLY":
                b.update(installments_per_year=12, installment_amount="1006.69")
            return httpx.Response(200, json={"calculation_id": "calc-1", "breakdown": b})
        return httpx.Response(503)


@pytest.fixture
def upstreams():
    return Upstreams()


@pytest.fixture
def settings():
    return Settings(**base_test_env("policy-service"))


@pytest.fixture
def app(settings, upstreams):
    return create_app(settings, http_transport=httpx.MockTransport(upstreams.handler))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def customer():
    return auth_header(mint_token(user_id="cust-1", roles=["customer"]))


@pytest.fixture
def other_customer():
    return auth_header(mint_token(user_id="cust-2", roles=["customer"]))


@pytest.fixture
def underwriter():
    return auth_header(mint_token(user_id="uw-1", roles=["underwriter"]))


@pytest.fixture
def admin():
    return auth_header(mint_token(user_id="admin-1", roles=["admin"]))


def start_date(days=1):
    return str(date.today() + timedelta(days=days))


def events(app):
    relay_outbox(app.state.ctx)
    return app.state.ctx.bus.published
