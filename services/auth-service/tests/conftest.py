import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.testing import base_test_env

ADMIN = {"email": "admin@insuranext.example", "password": "AdminPass123"}


@pytest.fixture
def app():
    env = base_test_env("auth-service") | {
        "bootstrap_admin_email": ADMIN["email"],
        "bootstrap_admin_password": ADMIN["password"],
        "bcrypt_rounds": 4,
    }
    return create_app(Settings(**env))


@pytest.fixture
def client(app):
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin_token(client):
    return client.post("/auth/login", json=ADMIN).json()["access_token"]


def register(client, email="jane@example.com", password="Str0ngPassw0rd"):
    return client.post("/auth/register", json={"email": email, "password": password})
