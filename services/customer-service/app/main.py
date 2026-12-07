"""Customer service. Run: uvicorn app.main:create_app --factory"""

from typing import Any

from fastapi import FastAPI

from insurance_common.service import create_service_app

from .api import router
from .config import Settings
from .models import INFRA, Base


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    return create_service_app(
        settings=settings,
        title="Customer Service",
        description="Owns customer profiles and KYC status. customer_id == auth user_id.",
        routers=[router],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/customers",
        **overrides,
    )
