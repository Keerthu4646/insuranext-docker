"""Auth/Identity service entrypoint. Run: uvicorn app.main:create_app --factory"""

from typing import Any

from fastapi import FastAPI

from insurance_common.security import TokenVerifier
from insurance_common.service import create_service_app

from .api import router
from .config import Settings
from .domain import bootstrap_admin
from .keys import load_or_create_keys
from .models import INFRA, Base


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    keys = load_or_create_keys(settings)
    verifier = TokenVerifier(
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        tenant=settings.tenant_id,
        public_key_pem=keys.public_pem,
    )
    return create_service_app(
        settings=settings,
        title="Auth / Identity Service",
        description="Authentication, token issuance (RS256 JWT + rotating refresh tokens) and user/role management.",
        routers=[router],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/auth",
        startup=[bootstrap_admin],
        verifier=verifier,
        extras={"keys": keys},
        **overrides,
    )
