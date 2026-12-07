from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Integer, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.db import JSONType, infra_models, utcnow


class Base(DeclarativeBase):
    pass


INFRA = infra_models(Base)
Money = Numeric(14, 2)


class ReviewTask(Base):
    """Underwriting queue entry, built from policy.submitted."""

    __tablename__ = "review_tasks"
    policy_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    product: Mapped[str] = mapped_column(String(10), index=True)
    insured_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    sum_insured: Mapped[Decimal] = mapped_column(Money)
    gross_annual_premium: Mapped[Decimal] = mapped_column(Money)
    risk_flags: Mapped[list] = mapped_column(JSONType, default=list)
    status: Mapped[str] = mapped_column(String(12), index=True, default="PENDING")  # PENDING | APPROVED | REJECTED | CANCELLED
    assigned_to: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decided_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    snapshot: Mapped[dict] = mapped_column(JSONType)


class ReviewNote(Base):
    __tablename__ = "review_notes"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_id: Mapped[str] = mapped_column(String(36), index=True)
    author_id: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PolicyFact(Base):
    """Reporting read model."""

    __tablename__ = "policy_facts"
    policy_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    product: Mapped[str] = mapped_column(String(10), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    sum_insured: Mapped[Decimal] = mapped_column(Money)
    gross_annual_premium: Mapped[Decimal] = mapped_column(Money)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaymentFact(Base):
    __tablename__ = "payment_facts"
    payment_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    policy_id: Mapped[str] = mapped_column(String(36), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(10), index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
