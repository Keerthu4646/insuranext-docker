"""Event handlers maintaining the review queue and reporting read models."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from insurance_common.db import utcnow
from insurance_common.events import EventEnvelope
from insurance_common.service import ServiceContext

from .models import PaymentFact, PolicyFact, ReviewTask

TASK_STATUS = {"policy.approved": "APPROVED", "policy.rejected": "REJECTED", "policy.cancelled": "CANCELLED"}


def on_submitted(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    if s.get(ReviewTask, p["id"]) is None:
        s.add(
            ReviewTask(
                policy_id=p["id"],
                customer_id=p["customer_id"],
                product=p["product"],
                insured_name=(p.get("insured") or {}).get("full_name"),
                sum_insured=Decimal(p["sum_insured"]),
                gross_annual_premium=Decimal(p["gross_annual_premium"]),
                risk_flags=sorted((p.get("premium_breakdown") or {}).get("loadings", {}).keys()),
                status="PENDING",
                snapshot=p,
            )
        )
    _fact(s, p, env)


def on_policy_change(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    task = s.get(ReviewTask, p["id"])
    if task and env.event_type in TASK_STATUS and (task.status == "PENDING" or env.event_type == "policy.cancelled"):
        task.status = TASK_STATUS[env.event_type]
        task.decided_by = task.decided_by or p.get("decision_by") or p.get("reviewer_id")
        task.decision_reason = task.decision_reason or p.get("decision_reason") or p.get("cancelled_reason")
        task.decided_at = task.decided_at or utcnow()
        task.snapshot = p
    _fact(s, p, env)


def _fact(s: Session, p: dict, env: EventEnvelope) -> None:
    f = s.get(PolicyFact, p["id"])
    if f is None:
        f = PolicyFact(
            policy_id=p["id"], product=p["product"], status=p["status"], sum_insured=Decimal(p["sum_insured"]), gross_annual_premium=Decimal(p["gross_annual_premium"])
        )
        s.add(f)
    f.status = p["status"]
    if env.event_type in ("policy.approved", "policy.rejected"):
        f.decided_at = utcnow()


def on_payment(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    p = env.payload
    f = s.get(PaymentFact, p["id"]) or PaymentFact(payment_id=p["id"], policy_id=p["policy_id"], amount=Decimal(p["amount"]), status=p["status"])
    f.status, f.updated_at = p["status"], utcnow()
    s.merge(f)


HANDLERS = {
    "policy.submitted": on_submitted,
    "policy.approved": on_policy_change,
    "policy.rejected": on_policy_change,
    "policy.activated": on_policy_change,
    "policy.cancelled": on_policy_change,
    "payment.completed": on_payment,
    "payment.failed": on_payment,
    "payment.refunded": on_payment,
}
