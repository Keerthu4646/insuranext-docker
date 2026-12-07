from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Product = Literal["HEALTH", "MOTOR", "LIFE"]
Frequency = Literal["ANNUAL", "MONTHLY"]
PolicyStatus = Literal["PENDING_REVIEW", "APPROVED", "REJECTED", "ACTIVE", "CANCELLED"]


class InsuredIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    full_name: str = Field(min_length=2, max_length=120)
    date_of_birth: date
    smoker: bool = False
    pre_existing_conditions: list[str] = Field(default_factory=list, max_length=20)
    hazardous_occupation: bool = False


class MotorIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    registration_number: str = Field(pattern=r"^[A-Z0-9-]{6,13}$")
    make_model: str = Field(min_length=2, max_length=80)
    vehicle_age_years: int = Field(ge=0, le=30)
    claim_free_years: int = Field(ge=0, le=50)


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product: Product
    sum_insured: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    term_years: int = Field(ge=1, le=50)
    payment_frequency: Frequency = "ANNUAL"
    insured: InsuredIn
    motor: MotorIn | None = None

    @model_validator(mode="after")
    def _motor(self) -> "QuoteRequest":
        if (self.product == "MOTOR") != (self.motor is not None):
            raise ValueError("motor details are required for MOTOR and only for MOTOR")
        return self


class QuoteOut(BaseModel):
    id: str
    customer_id: str
    product: Product
    sum_insured: Decimal
    term_years: int
    payment_frequency: Frequency
    insured: dict[str, Any]
    motor: dict[str, Any] | None
    premium_breakdown: dict[str, Any]
    rule_set_version: int
    installment_amount: Decimal
    gross_annual_premium: Decimal
    currency: str
    status: Literal["ACTIVE", "CONVERTED", "EXPIRED"]
    valid_until: date
    created_at: datetime


class PurchaseRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quote_id: str = Field(min_length=36, max_length=36)
    requested_start_date: date


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _reason(self) -> "DecisionRequest":
        if self.decision == "REJECT" and (not self.reason or len(self.reason) < 5):  # BR-POL-5
            raise ValueError("a reason of at least 5 characters is required to reject")
        return self


class CancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=5, max_length=1000)


class PolicyOut(BaseModel):
    id: str
    customer_id: str
    quote_id: str
    product: Product
    status: PolicyStatus
    sum_insured: Decimal
    term_years: int
    payment_frequency: Frequency
    installment_amount: Decimal
    gross_annual_premium: Decimal
    currency: str
    insured: dict[str, Any]
    motor: dict[str, Any] | None
    premium_breakdown: dict[str, Any]
    rule_set_version: int
    requested_start_date: date
    start_date: date | None
    end_date: date | None
    paid_until: date | None
    policy_number: str | None
    decision_by: str | None
    decision_reason: str | None
    decided_at: datetime | None
    activated_at: datetime | None
    cancelled_reason: str | None
    created_at: datetime


class HistoryOut(BaseModel):
    from_status: str | None
    to_status: str
    actor_id: str
    reason: str | None
    at: datetime
