"""Claims service. Run: uvicorn app.main:create_app --factory"""

from typing import Any

from fastapi import FastAPI

from insurance_common.service import create_service_app

from .api import router
from .config import Settings
from .domain import HANDLERS
from .models import INFRA, Base


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    return create_service_app(
        settings=settings,
        title="Claims Service",
        description=(
            "Customers file claims on active policies; staff review with policy checks and an AI claim check "
            "(RAG on Azure AI Foundry, advisory); an admin makes the final approve/reject decision."
        ),
        routers=[router],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/claims",
        handlers=HANDLERS,
        **overrides,
    )
