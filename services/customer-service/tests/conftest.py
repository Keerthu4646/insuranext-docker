import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.testing import auth_header, base_test_env, mint_token

PROFILE = {
    "full_name": "Asha Rao",
    "date_of_birth": "1990-04-12",
    "phone": "+919876543210",
    "address": {"line1": "12 MG Road", "city": "Bengaluru", "state": "KA", "postal_code": "560001"},
    "national_id_last4": "1234",
}
# Aadhaar with a valid Verhoeff check digit (synthetic test number)
KYC = {"id_type": "AADHAAR", "id_number": "234567890124", "name_on_id": "Asha Rao", "date_of_birth_on_id": "1990-04-12", "consent": True}


@pytest.fixture
def app():
    return create_app(Settings(**base_test_env("customer-service")))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def customer():
    return auth_header(mint_token(user_id="cust-1", roles=["customer"], email="asha@example.com"))


@pytest.fixture
def admin():
    return auth_header(mint_token(user_id="admin-1", roles=["admin"]))


@pytest.fixture
def underwriter():
    return auth_header(mint_token(user_id="uw-1", roles=["underwriter"]))
