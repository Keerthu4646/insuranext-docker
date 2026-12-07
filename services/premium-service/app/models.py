from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.db import JSONType, infra_models, new_id, utcnow


class Base(DeclarativeBase):
    pass


INFRA = infra_models(Base)


class RuleSet(Base):
    __tablename__ = "rule_sets"
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(10), index=True)  # DRAFT | ACTIVE | RETIRED
    config: Mapped[dict] = mapped_column(JSONType)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    activated_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PremiumCalculation(Base):
    """Immutable record of every calculation – reproducibility and audit."""

    __tablename__ = "premium_calculations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    rule_set_version: Mapped[int] = mapped_column(Integer, index=True)
    requested_by: Mapped[str] = mapped_column(String(64), index=True)
    request: Mapped[dict] = mapped_column(JSONType)
    result: Mapped[dict] = mapped_column(JSONType)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
