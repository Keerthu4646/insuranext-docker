"""Payment service. Run: uvicorn app.main:create_app --factory"""

from typing import Any

from fastapi import FastAPI

from insurance_common.service import create_service_app

from .api import router
from .config import Settings
from .models import INFRA, Base
from .providers import build_provider


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    extras = overrides.pop("extras", {}) | {"provider": build_provider(settings.payment_provider)}
    return create_service_app(
        settings=settings,
        title="Payment Service",
        description="Charges policy installments through a provider adapter; idempotent; no raw card data.",
        routers=[router],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/payments",
        extras=extras,
        **overrides,
    )
