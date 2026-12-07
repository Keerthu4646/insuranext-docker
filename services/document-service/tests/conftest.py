import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from insurance_common.events import EventEnvelope
from insurance_common.testing import auth_header, base_test_env, mint_token

BREAKDOWN = {
    "rule_set_version": 1,
    "base_premium": "7500.00",
    "age_factor": "1.3",
    "age": 40,
    "loadings": {"smoker": "0.50"},
    "discounts": {},
    "net_annual_premium": "14625.00",
    "min_premium_applied": False,
    "tax_rate": "0.18",
    "tax_amount": "2632.50",
    "gross_annual_premium": "17257.50",
    "payment_frequency": "ANNUAL",
    "installment_amount": "17257.50",
    "installments_per_year": 1,
}
POLICY = {
    "id": "33333333-3333-3333-3333-333333333333",
    "customer_id": "cust-1",
    "quote_id": "q1",
    "product": "HEALTH",
    "status": "ACTIVE",
    "sum_insured": "500000.00",
    "term_years": 1,
    "payment_frequency": "ANNUAL",
    "installment_amount": "17257.50",
    "gross_annual_premium": "17257.50",
    "currency": "INR",
    "insured": {"full_name": "Asha Rao", "date_of_birth": "1986-06-15", "smoker": True},
    "motor": None,
    "premium_breakdown": BREAKDOWN,
    "rule_set_version": 1,
    "requested_start_date": "2026-12-05",
    "start_date": "2026-12-05",
    "end_date": "2027-12-04",
    "paid_until": "2027-12-04",
    "policy_number": "POL-HEALTH-2026-00001234",
    "decision_reason": None,
    "decided_at": None,
}


@pytest.fixture
def app():
    return create_app(Settings(**base_test_env("document-service")))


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


def publish(app, event_type, payload):
    env = EventEnvelope(event_type=event_type, producer="test", tenant="insuranext", payload=payload)
    app.state.ctx.bus.publish(env)
    app.state.ctx.consumer.poll_once(raise_errors=True)
    return env


# ----------------------------------------------------------------- Azure stand-ins (no network)
class FakeBlobStore:
    """Behaves like AzureBlobStore: keeps uploaded blobs in memory."""

    name = "azure-blob"

    def __init__(self):
        self.blobs: dict[str, dict] = {}
        self.fail = False

    def ensure_ready(self):
        return None

    def save(self, path, markdown, structured, metadata):
        if self.fail:
            raise ConnectionError("blob unavailable")
        self.blobs[f"{path}.md"] = {"data": markdown, "metadata": metadata}
        self.blobs[f"{path}.json"] = {"data": structured, "metadata": metadata}
        return f"{path}.md"

    def read_markdown(self, path):
        return self.blobs[path]["data"]


class FakeChat:
    """Records prompts; returns a scripted answer."""

    name = "azure-openai:insuranext-chat"

    def __init__(self, reply="Your cover ends on 4 Dec 2027 [1]."):
        self.reply = reply
        self.calls: list[tuple[str, str]] = []
        self.fail = False

    def complete(self, system, user):
        from app.llm import ChatResult

        if self.fail:
            raise TimeoutError("model timeout")
        self.calls.append((system, user))
        return ChatResult(text=self.reply, model="gpt-test", input_tokens=120, output_tokens=20)


@pytest.fixture
def blob():
    return FakeBlobStore()


@pytest.fixture
def chat():
    return FakeChat()


@pytest.fixture
def ai_app(blob, chat):
    return create_app(Settings(**base_test_env("document-service")), extras={"store": blob, "llm": chat})


@pytest.fixture
def ai_client(ai_app):
    with TestClient(ai_app) as c:
        yield c


@pytest.fixture
def admin():
    return auth_header(mint_token(user_id="admin-1", roles=["admin"]))
