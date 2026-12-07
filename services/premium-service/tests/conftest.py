import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.testing import auth_header, base_test_env, mint_token


@pytest.fixture
def app():
    return create_app(Settings(**base_test_env("premium-service")))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def customer():
    return auth_header(mint_token(roles=["customer"]))


@pytest.fixture
def admin_a():
    return auth_header(mint_token(user_id="admin-a", roles=["admin"]))


@pytest.fixture
def admin_b():
    return auth_header(mint_token(user_id="admin-b", roles=["admin"]))
