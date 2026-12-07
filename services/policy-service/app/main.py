"""Policy service. Run: uvicorn app.main:create_app --factory"""

from typing import Any

from fastapi import FastAPI

from insurance_common.service import create_service_app

from .api import policies, quotes
from .config import Settings
from .domain import HANDLERS
from .models import INFRA, Base


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    return create_service_app(
        settings=settings,
        title="Policy Service",
        description="Owns quotes and the policy lifecycle (PENDING_REVIEW → APPROVED → ACTIVE / REJECTED / CANCELLED).",
        routers=[quotes, policies],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/policies",
        handlers=HANDLERS,
        **overrides,
    )
