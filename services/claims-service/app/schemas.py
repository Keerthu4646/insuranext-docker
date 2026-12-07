from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

ClaimStatus = Literal["SUBMITTED", "IN_REVIEW", "INFO_REQUESTED", "APPROVED", "REJECTED", "WITHDRAWN"]
ClaimType = Literal[
    "HOSPITALISATION", "DAY_CARE", "PRE_POST_HOSPITALISATION",
    "ACCIDENT_DAMAGE", "THEFT", "NATURAL_CALAMITY", "THIRD_PARTY",
    "DEATH", "TERMINAL_ILLNESS",
]  # fmt: skip
CLAIM_TYPES: dict[str, set[str]] = {
    "HEALTH": {"HOSPITALISATION", "DAY_CARE", "PRE_POST_HOSPITALISATION"},
    "MOTOR": {"ACCIDENT_DAMAGE", "THEFT", "NATURAL_CALAMITY", "THIRD_PARTY"},
    "LIFE": {"DEATH", "TERMINAL_ILLNESS"},
}
Money = Field(gt=0, max_digits=14, decimal_places=2)


class ClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    policy_id: str = Field(min_length=1, max_length=36)
    claim_type: ClaimType
    incident_date: date
    amount_claimed: Decimal = Money
    description: str = Field(min_length=20, max_length=2000, description="What happened, where, and the treatment or damage")


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=5, max_length=2000)


class Withdraw(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    reason: str | None = Field(default=None, max_length=500)


class StaffAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: int = Field(ge=1, description="row_version you are acting on (optimistic locking)")


class RequestInfo(StaffAction):
    message: str = Field(min_length=5, max_length=2000)


class Recommend(StaffAction):
    recommendation: Literal["APPROVE", "REJECT"]
    amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    note: str = Field(min_length=5, max_length=2000)


class Decide(StaffAction):
    decision: Literal["APPROVE", "REJECT"]
    approved_amount: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)
    reason: str = Field(min_length=5, max_length=2000)


class Check(BaseModel):
    code: str
    result: Literal["PASS", "WARN", "FAIL"]
    message: str
    rule: str | None = None


class TimelineEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    at: datetime
    actor_role: str
    action: str
    note: str | None
    internal: bool


class ClaimOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    claim_number: str
    customer_id: str
    policy_id: str
    policy_number: str
    product: str
    insured_name: str | None
    sum_insured: Decimal
    claim_type: ClaimType
    incident_date: date
    description: str
    amount_claimed: Decimal
    currency: str
    status: ClaimStatus
    info_request: str | None
    approved_amount: Decimal | None
    decision_reason: str | None
    decided_at: datetime | None
    created_at: datetime
    updated_at: datetime
    row_version: int
    # staff only (null for customers)
    checks: list[Check] | None = None
    ai_assessment: dict[str, Any] | None = Field(default=None, description="RAG assessment by Azure AI Foundry (advisory, staff only)")
    recommendation: Literal["APPROVE", "REJECT"] | None = None
    recommended_amount: Decimal | None = None
    recommendation_note: str | None = None
    recommended_by: str | None = None
    decided_by: str | None = None
    timeline: list[TimelineEntry] = []


class ClaimStats(BaseModel):
    by_status: dict[str, int]
    open_claims: int
    awaiting_decision: int
    amount_claimed_open: Decimal
    amount_approved: Decimal
    approval_rate: float | None
