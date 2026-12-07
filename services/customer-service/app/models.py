from datetime import date, datetime

from sqlalchemy import Date, DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from insurance_common.db import infra_models, utcnow


class Base(DeclarativeBase):
    pass


INFRA = infra_models(Base)


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # == auth user_id (BR-CUS-1)
    email: Mapped[str] = mapped_column(String(254), index=True)
    full_name: Mapped[str] = mapped_column(String(120), index=True)
    date_of_birth: Mapped[date] = mapped_column(Date)
    phone: Mapped[str] = mapped_column(String(16))
    address_line1: Mapped[str] = mapped_column(String(200))
    address_line2: Mapped[str | None] = mapped_column(String(200), nullable=True)
    city: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(80))
    postal_code: Mapped[str] = mapped_column(String(10))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    national_id_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    kyc_status: Mapped[str] = mapped_column(String(10), default="PENDING")  # PENDING | SUBMITTED | VERIFIED | REJECTED
    kyc_id_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    kyc_id_last4: Mapped[str | None] = mapped_column(String(4), nullable=True)
    kyc_id_hash: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)  # HMAC, never the number (BR-CUS-6)
    kyc_submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    kyc_rejection_reason: Mapped[str | None] = mapped_column(String(300), nullable=True)
    kyc_verified_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    kyc_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
