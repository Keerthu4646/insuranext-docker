"""In-process end-to-end harness: boots all 9 services in one process with a shared in-memory
event bus and routes service-to-service HTTP calls between them (no network, no Docker)."""

import importlib
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from insurance_common.events import InMemoryEventBus, relay_outbox
from insurance_common.testing import RoutingTransport, base_test_env, test_keypair

ROOT = Path(__file__).resolve().parents[2] / "services"
SERVICES = ["auth", "customer", "premium", "policy", "payment", "notification", "admin", "document", "claims"]
ADMIN = {"email": "admin@insuranext.example", "password": "AdminPass123"}


def load_service(name: str):
    """Import services/<name>-service/app under an isolated module namespace."""
    path = str(ROOT / f"{name}-service")
    for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
        del sys.modules[mod]
    sys.path.insert(0, path)
    try:
        main = importlib.import_module("app.main")
        config = importlib.import_module("app.config")
        return main.create_app, config.Settings
    finally:
        sys.path.remove(path)
        for mod in [m for m in sys.modules if m == "app" or m.startswith("app.")]:
            del sys.modules[mod]


class Platform:
    def __init__(self):
        self.bus = InMemoryEventBus()
        self.routes: dict = {}
        transport = RoutingTransport(self.routes)
        self.apps = {}
        for name in SERVICES:
            create_app, Settings = load_service(name)
            env = base_test_env(f"{name}-service")
            if name == "auth":
                env |= {
                    "jwt_private_key": test_keypair().private_pem,
                    "bootstrap_admin_email": ADMIN["email"],
                    "bootstrap_admin_password": ADMIN["password"],
                    "bcrypt_rounds": 4,
                }
            self.apps[name] = create_app(Settings(**env), bus=self.bus, http_transport=transport)
        self.clients = {n: TestClient(a).__enter__() for n, a in self.apps.items()}
        for n, c in self.clients.items():
            self.routes[f"{n}-service"] = c

    def pump(self, max_rounds: int = 20) -> None:
        for _ in range(max_rounds):
            moved = sum(relay_outbox(a.state.ctx) for a in self.apps.values())
            moved += sum(a.state.ctx.consumer.poll_once(raise_errors=True) for a in self.apps.values() if a.state.ctx.consumer)
            if not moved:
                return

    def close(self):
        for c in self.clients.values():
            c.__exit__(None, None, None)


@pytest.fixture
def platform():
    p = Platform()
    yield p
    p.close()
