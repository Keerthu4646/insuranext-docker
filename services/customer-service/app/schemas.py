from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

E164 = r"^\+[1-9]\d{7,14}$"


class Address(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    line1: str = Field(min_length=3, max_length=200)
    line2: str | None = Field(default=None, max_length=200)
    city: str = Field(min_length=2, max_length=80)
    state: str = Field(min_length=2, max_length=80)
    postal_code: str = Field(pattern=r"^[0-9A-Za-z -]{3,10}$")
    country: str = Field(default="IN", pattern=r"^[A-Z]{2}$")


class CustomerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    full_name: str = Field(min_length=2, max_length=120)
    date_of_birth: date
    phone: str = Field(pattern=E164)
    address: Address
    national_id_last4: str | None = Field(default=None, pattern=r"^[0-9A-Z]{4}$", description="Only the last 4 characters are accepted (BR-CUS-2)")

    @field_validator("date_of_birth")
    @classmethod
    def _adult(cls, v: date) -> date:
        today = date.today()
        age = today.year - v.year - ((today.month, today.day) < (v.month, v.day))
        if age < 18 or age > 120:
            raise ValueError("customer must be at least 18 years old")
        return v


class CustomerOut(BaseModel):
    id: str
    email: str
    full_name: str
    date_of_birth: date
    phone: str
    address: Address
    national_id_last4: str | None
    kyc_status: Literal["PENDING", "SUBMITTED", "VERIFIED", "REJECTED"]
    kyc_id_type: str | None = None
    kyc_id_last4: str | None = Field(default=None, description="Only the last 4 characters of the ID are kept")
    kyc_submitted_at: datetime | None = None
    kyc_verified_at: datetime | None
    kyc_rejection_reason: str | None = None
    created_at: datetime
    updated_at: datetime


class KycApply(BaseModel):
    """Customer's KYC application with one government ID (BR-CUS-4..6)."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    id_type: Literal["AADHAAR", "PAN", "PASSPORT", "DRIVING_LICENCE"]
    id_number: str = Field(min_length=6, max_length=24, description="Sent once, never stored or returned in full")
    name_on_id: str = Field(min_length=2, max_length=120)
    date_of_birth_on_id: date
    consent: Literal[True] = Field(description="Customer consents to identity verification")


class KycReject(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=5, max_length=300)
