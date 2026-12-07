import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PAN_LIKE = re.compile(r"\d{12,19}")


class PaymentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy_id: str = Field(min_length=36, max_length=36)
    method: Literal["CARD", "UPI"]
    card_token: str | None = Field(default=None, pattern=r"^tok_[A-Za-z0-9_]{6,64}$")
    upi_vpa: str | None = Field(default=None, pattern=r"^[A-Za-z0-9.\-_]{2,64}@[A-Za-z]{2,32}$")

    @model_validator(mode="after")
    def _instrument(self) -> "PaymentRequest":
        if self.method == "CARD" and not self.card_token:
            raise ValueError("card_token is required for CARD")
        if self.method == "UPI" and not self.upi_vpa:
            raise ValueError("upi_vpa is required for UPI")
        if self.card_token and PAN_LIKE.search(self.card_token):  # BR-PAY-4 guardian
            raise ValueError("raw card numbers are not accepted; use a provider token")
        return self

    @property
    def instrument(self) -> str:
        return self.card_token or self.upi_vpa or ""


class RefundRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str = Field(min_length=5, max_length=500)


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    policy_id: str
    customer_id: str
    amount: Decimal
    currency: str
    method: Literal["CARD", "UPI"]
    method_masked: str
    status: Literal["SUCCEEDED", "FAILED", "REFUNDED"]
    provider_ref: str | None
    failure_reason: str | None
    created_at: datetime
    paid_at: datetime | None
    refunded_at: datetime | None
    refund_reason: str | None
