from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.db import JSONType, infra_models, new_id, utcnow


class Base(DeclarativeBase):
    pass


INFRA = infra_models(Base)
Money = Numeric(14, 2)


class Quote(Base):
    __tablename__ = "quotes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    product: Mapped[str] = mapped_column(String(10))
    sum_insured: Mapped[Decimal] = mapped_column(Money)
    term_years: Mapped[int] = mapped_column(Integer)
    payment_frequency: Mapped[str] = mapped_column(String(10))
    insured: Mapped[dict] = mapped_column(JSONType)
    motor: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    premium_breakdown: Mapped[dict] = mapped_column(JSONType)
    rule_set_version: Mapped[int] = mapped_column(Integer)
    calculation_id: Mapped[str] = mapped_column(String(36))
    installment_amount: Mapped[Decimal] = mapped_column(Money)
    gross_annual_premium: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(10), default="ACTIVE")  # ACTIVE | CONVERTED | EXPIRED
    valid_until: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Policy(Base):
    __tablename__ = "policies"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    customer_id: Mapped[str] = mapped_column(String(36), index=True)
    quote_id: Mapped[str] = mapped_column(String(36), ForeignKey("quotes.id"), unique=True)
    product: Mapped[str] = mapped_column(String(10), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    sum_insured: Mapped[Decimal] = mapped_column(Money)
    term_years: Mapped[int] = mapped_column(Integer)
    payment_frequency: Mapped[str] = mapped_column(String(10))
    installment_amount: Mapped[Decimal] = mapped_column(Money)
    gross_annual_premium: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    insured: Mapped[dict] = mapped_column(JSONType)
    motor: Mapped[dict | None] = mapped_column(JSONType, nullable=True)
    premium_breakdown: Mapped[dict] = mapped_column(JSONType)
    rule_set_version: Mapped[int] = mapped_column(Integer)
    requested_start_date: Mapped[date] = mapped_column(Date)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    paid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    policy_number: Mapped[str | None] = mapped_column(String(32), unique=True, nullable=True)
    decision_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    decision_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    row_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    __mapper_args__ = {"version_id_col": row_version}  # optimistic locking


class PolicyStatusHistory(Base):
    __tablename__ = "policy_status_history"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    policy_id: Mapped[str] = mapped_column(String(36), ForeignKey("policies.id"), index=True)
    from_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    to_status: Mapped[str] = mapped_column(String(16))
    actor_id: Mapped[str] = mapped_column(String(64))
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
