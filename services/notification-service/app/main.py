"""Notification service. Run: uvicorn app.main:create_app --factory"""

from typing import Any

from fastapi import FastAPI

from insurance_common.service import create_service_app

from .api import router
from .config import Settings
from .domain import HANDLERS, seed_templates
from .models import INFRA, Base
from .providers import build_email, build_sms


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    extras = {"email": build_email(settings), "sms": build_sms(settings)} | overrides.pop("extras", {})
    return create_service_app(
        settings=settings,
        title="Notification Service",
        description="Event-driven customer notifications (IN_APP, EMAIL, SMS), templates and admin broadcasts.",
        routers=[router],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/notifications",
        handlers=HANDLERS,
        startup=[seed_templates],
        extras=extras,
        **overrides,
    )
