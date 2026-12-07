from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.db import JSONType, infra_models, new_id, utcnow


class Base(DeclarativeBase):
    pass


INFRA = infra_models(Base)


class Claim(Base):
    __tablename__ = "claims"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    claim_number: Mapped[str] = mapped_column(String(24), unique=True)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    policy_id: Mapped[str] = mapped_column(String(36), index=True)
    policy_number: Mapped[str] = mapped_column(String(32))
    product: Mapped[str] = mapped_column(String(10), index=True)
    insured_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sum_insured: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    claim_type: Mapped[str] = mapped_column(String(32))
    incident_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(Text)
    amount_claimed: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    # SUBMITTED | IN_REVIEW | INFO_REQUESTED | APPROVED | REJECTED | WITHDRAWN
    status: Mapped[str] = mapped_column(String(16), index=True, default="SUBMITTED")
    checks: Mapped[list] = mapped_column(JSONType, default=list)  # deterministic policy checks (BR-CLM-4)
    ai_assessment: Mapped[dict | None] = mapped_column(JSONType, nullable=True)  # RAG assessment from document-service (BR-CLM-7)
    info_request: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(String(8), nullable=True)  # APPROVE | REJECT
    recommended_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    recommendation_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommended_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    __mapper_args__ = {"version_id_col": row_version}  # optimistic locking (concurrent staff actions)


class ClaimEvent(Base):
    """Timeline entry. Internal entries (recommendations, AI check) are shown to staff only."""

    __tablename__ = "claim_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    claim_id: Mapped[str] = mapped_column(String(36), ForeignKey("claims.id"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    actor_id: Mapped[str] = mapped_column(String(64))
    actor_role: Mapped[str] = mapped_column(String(16))
    action: Mapped[str] = mapped_column(String(32))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    internal: Mapped[bool] = mapped_column(Boolean, default=False)
