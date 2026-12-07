"""Premium calculation service. Run: uvicorn app.main:create_app --factory"""

from typing import Any

from fastapi import FastAPI
from sqlalchemy import select

from insurance_common.db import utcnow
from insurance_common.service import ServiceContext, create_service_app

from .api import router
from .config import Settings
from .models import INFRA, Base, RuleSet
from .rules import SEED_RULESET_V1, RuleSetConfig


def seed_rule_set(ctx: ServiceContext) -> None:
    with ctx.db.session() as s:
        if s.scalar(select(RuleSet).limit(1)) is None:
            cfg = RuleSetConfig.model_validate(SEED_RULESET_V1)
            s.add(
                RuleSet(
                    version=1,
                    status="ACTIVE",
                    config=cfg.model_dump(mode="json"),
                    notes="Seed rule set v1 (illustrative – see open-questions Q1)",
                    created_by="system",
                    activated_by="system",
                    activated_at=utcnow(),
                )
            )


def create_app(settings: Settings | None = None, **overrides: Any) -> FastAPI:
    settings = settings or Settings()
    return create_service_app(
        settings=settings,
        title="Premium Calculation Service",
        description="Owns versioned premium rule sets and calculates premiums deterministically.",
        routers=[router],
        metadata=Base.metadata,
        infra=INFRA,
        audit_prefix="/premium",
        startup=[seed_rule_set],
        **overrides,
    )
