from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select

from insurance_common.audit import record_audit
from insurance_common.db import aware, utcnow
from insurance_common.errors import AppError, BusinessRuleViolation, Conflict, NotFound, UpstreamError
from insurance_common.security import STAFF_ROLES, Principal, require_roles

from .models import PaymentFact, PolicyFact, ReviewNote, ReviewTask

router = APIRouter(prefix="/admin", tags=["admin"])
staff = require_roles(*STAFF_ROLES)


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    author_id: str
    note: str
    created_at: datetime


class ReviewOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    policy_id: str
    customer_id: str
    product: str
    insured_name: str | None
    sum_insured: Decimal
    gross_annual_premium: Decimal
    risk_flags: list[str]
    status: Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"]
    assigned_to: str | None
    decided_by: str | None
    decision_reason: str | None
    decided_at: datetime | None
    submitted_at: datetime


class ReviewDetail(ReviewOut):
    snapshot: dict[str, Any]
    notes: list[NoteOut]


class AssignRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assignee_id: str | None = Field(default=None, max_length=64)


class NoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    note: str = Field(min_length=2, max_length=2000)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    decision: Literal["APPROVE", "REJECT"]
    reason: str | None = Field(default=None, max_length=1000)

    @model_validator(mode="after")
    def _reason(self) -> "DecisionRequest":
        if self.decision == "REJECT" and (not self.reason or len(self.reason) < 5):
            raise ValueError("a reason of at least 5 characters is required to reject")
        return self


class Summary(BaseModel):
    policies_by_status: dict[str, int]
    policies_by_product: dict[str, int]
    pending_reviews: int
    approval_rate: float | None
    avg_review_hours: float | None
    gross_written_premium: Decimal
    payments_collected: Decimal
    payments_refunded: Decimal
    failed_payments: int
    generated_at: datetime


def _task(s, policy_id: str) -> ReviewTask:
    t = s.get(ReviewTask, policy_id)
    if t is None:
        raise NotFound("Review task not found")
    return t


@router.get("/reviews", response_model=list[ReviewOut], summary="Incoming policies / review queue")
def list_reviews(
    request: Request,
    status_: Literal["PENDING", "APPROVED", "REJECTED", "CANCELLED"] | None = Query("PENDING", alias="status"),
    product: str | None = None,
    assigned_to: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    _: Principal = Depends(staff),
) -> list[ReviewOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        q = select(ReviewTask).order_by(ReviewTask.submitted_at).limit(limit)
        if status_:
            q = q.where(ReviewTask.status == status_)
        if product:
            q = q.where(ReviewTask.product == product)
        if assigned_to:
            q = q.where(ReviewTask.assigned_to == assigned_to)
        return [ReviewOut.model_validate(t) for t in s.scalars(q)]


@router.get("/reviews/{policy_id}", response_model=ReviewDetail, summary="Review detail with notes")
def get_review(policy_id: str, request: Request, _: Principal = Depends(staff)) -> ReviewDetail:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        t = _task(s, policy_id)
        notes = s.scalars(select(ReviewNote).where(ReviewNote.policy_id == policy_id).order_by(ReviewNote.id))
        return ReviewDetail(**ReviewOut.model_validate(t).model_dump(), snapshot=t.snapshot, notes=[NoteOut.model_validate(n) for n in notes])


@router.post("/reviews/{policy_id}/assign", response_model=ReviewOut, summary="Assign reviewer (defaults to self)")
def assign(policy_id: str, body: AssignRequest, request: Request, p: Principal = Depends(staff)) -> ReviewOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        t = _task(s, policy_id)
        if t.status != "PENDING":
            raise Conflict("Only pending reviews can be assigned", code="invalid_state")
        t.assigned_to = body.assignee_id or p.user_id
        record_audit(s, ctx, p, "review.assign", "policy", policy_id, details={"assigned_to": t.assigned_to})
        return ReviewOut.model_validate(t)


@router.post("/reviews/{policy_id}/notes", status_code=status.HTTP_201_CREATED, response_model=NoteOut, summary="Add review note")
def add_note(policy_id: str, body: NoteRequest, request: Request, p: Principal = Depends(staff)) -> NoteOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        _task(s, policy_id)
        n = ReviewNote(policy_id=policy_id, author_id=p.user_id, note=body.note)
        s.add(n)
        s.flush()
        record_audit(s, ctx, p, "review.note", "policy", policy_id)
        return NoteOut.model_validate(n)


@router.post("/reviews/{policy_id}/decision", response_model=ReviewOut, summary="Approve / reject via policy-service")
def decide(policy_id: str, body: DecisionRequest, request: Request, p: Principal = Depends(staff)) -> ReviewOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        t = _task(s, policy_id)
        if t.status != "PENDING":
            raise Conflict(f"Review already {t.status}", code="invalid_state")
        # The policy service owns policy state; the admin's own token is propagated (user-delegated authz).
        resp = ctx.client("policy", ctx.settings.policy_service_url).request("POST", f"/policies/{policy_id}/decision", token=p.token, json=body.model_dump())
        if resp.status_code == 409:
            raise Conflict(resp.json().get("detail", "Policy state changed"), code="invalid_state")
        if resp.status_code == 422:
            raise BusinessRuleViolation(resp.json().get("detail", "Invalid decision"), rule="BR-POL-5")
        if resp.status_code in (401, 403, 404):
            raise AppError(resp.json().get("detail", "Rejected by policy-service"), code="policy_service_rejected")
        if resp.status_code != 200:
            raise UpstreamError("policy-service error")
        t.status = "APPROVED" if body.decision == "APPROVE" else "REJECTED"
        t.decided_by, t.decision_reason, t.decided_at = p.user_id, body.reason, utcnow()
        record_audit(s, ctx, p, f"review.{body.decision.lower()}", "policy", policy_id, details={"reason": body.reason})
        return ReviewOut.model_validate(t)


@router.get("/reports/summary", response_model=Summary, summary="Portfolio & operations summary")
def summary(request: Request, _: Principal = Depends(staff)) -> Summary:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        by_status = dict(s.execute(select(PolicyFact.status, func.count()).group_by(PolicyFact.status)).all())
        by_product = dict(s.execute(select(PolicyFact.product, func.count()).group_by(PolicyFact.product)).all())
        gwp = s.scalar(select(func.coalesce(func.sum(PolicyFact.gross_annual_premium), 0)).where(PolicyFact.status == "ACTIVE")) or 0
        pay = dict(s.execute(select(PaymentFact.status, func.coalesce(func.sum(PaymentFact.amount), 0)).group_by(PaymentFact.status)).all())
        failed = s.scalar(select(func.count()).select_from(PaymentFact).where(PaymentFact.status == "FAILED")) or 0
        decided = list(s.scalars(select(ReviewTask).where(ReviewTask.status.in_(["APPROVED", "REJECTED"]), ReviewTask.decided_at.is_not(None))))
        approved = sum(1 for t in decided if t.status == "APPROVED")
        hours = [(aware(t.decided_at) - aware(t.submitted_at)).total_seconds() / 3600 for t in decided]
        pending = s.scalar(select(func.count()).select_from(ReviewTask).where(ReviewTask.status == "PENDING")) or 0
        return Summary(
            policies_by_status={k: int(v) for k, v in by_status.items()},
            policies_by_product={k: int(v) for k, v in by_product.items()},
            pending_reviews=pending,
            approval_rate=round(approved / len(decided), 4) if decided else None,
            avg_review_hours=round(sum(hours) / len(hours), 2) if hours else None,
            gross_written_premium=Decimal(str(gwp)).quantize(Decimal("0.01")),
            payments_collected=Decimal(str(pay.get("SUCCEEDED", 0))).quantize(Decimal("0.01")),
            payments_refunded=Decimal(str(pay.get("REFUNDED", 0))).quantize(Decimal("0.01")),
            failed_payments=failed,
            generated_at=utcnow(),
        )
