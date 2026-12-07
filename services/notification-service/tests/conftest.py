import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.events import EventEnvelope
from insurance_common.testing import auth_header, base_test_env, mint_token


class Outbox:
    def __init__(self):
        self.emails, self.sms = [], []

    def send(self, to, subject_or_body, body=None):
        (self.emails if body is not None else self.sms).append((to, subject_or_body, body))


@pytest.fixture
def sent():
    return Outbox()


@pytest.fixture
def app(sent):
    return create_app(Settings(**base_test_env("notification-service")), extras={"email": sent, "sms": sent})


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


def publish(app, event_type, payload):
    env = EventEnvelope(event_type=event_type, producer="test", tenant="insuranext", payload=payload)
    app.state.ctx.bus.publish(env)
    app.state.ctx.consumer.poll_once(raise_errors=True)
    return env
