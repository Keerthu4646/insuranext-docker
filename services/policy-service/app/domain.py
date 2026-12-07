"""Quote & policy lifecycle (BR-POL-1..9)."""

from __future__ import annotations

import calendar
import logging
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from insurance_common.audit import record_audit
from insurance_common.db import utcnow
from insurance_common.errors import BusinessRuleViolation, Conflict, NotFound, UpstreamError
from insurance_common.events import EventEnvelope, emit_event
from insurance_common.security import ROLE_ADMIN, Principal
from insurance_common.service import ServiceContext

from .models import Policy, PolicyStatusHistory, Quote
from .schemas import PolicyOut, PurchaseRequest, QuoteOut, QuoteRequest

log = logging.getLogger("policy")


def today(ctx: ServiceContext) -> date:
    return datetime.now(ZoneInfo(ctx.settings.timezone)).date()


def add_months(d: date, months: int) -> date:
    m = d.month - 1 + months
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def add_years(d: date, years: int) -> date:
    return add_months(d, 12 * years)


# ------------------------------------------------------------------ serialisation


def quote_out(q: Quote) -> QuoteOut:
    return QuoteOut.model_validate(q, from_attributes=True)


def policy_out(p: Policy) -> PolicyOut:
    return PolicyOut.model_validate(p, from_attributes=True)


def snapshot(p: Policy) -> dict[str, Any]:
    return policy_out(p).model_dump(mode="json")


# ------------------------------------------------------------------ helpers


def _transition(s: Session, p: Policy, to: str, actor: str, reason: str | None = None) -> None:
    s.add(PolicyStatusHistory(policy_id=p.id, from_status=p.status if p.status != to else None, to_status=to, actor_id=actor, reason=reason))
    p.status = to


def _new_policy_number(s: Session, p: Policy, on: date) -> str:
    while True:
        num = f"POL-{p.product}-{on.year}-{secrets.randbelow(10**8):08d}"
        if not s.scalar(select(Policy.id).where(Policy.policy_number == num)):
            return num


def get_quote_for(s: Session, principal: Principal, quote_id: str) -> Quote:
    q = s.get(Quote, quote_id)
    if q is None or (not principal.is_staff and q.customer_id != principal.user_id):
        raise NotFound("Quote not found")
    return q


def get_policy_for(s: Session, principal: Principal, policy_id: str) -> Policy:
    p = s.get(Policy, policy_id)
    # Customers get 404 (not 403) for other customers' policies: do not leak existence.
    if p is None or (not principal.is_staff and p.customer_id != principal.user_id):
        raise NotFound("Policy not found")
    return p


# ------------------------------------------------------------------ quotes


def create_quote(s: Session, ctx: ServiceContext, principal: Principal, body: QuoteRequest) -> Quote:
    st = ctx.settings
    # BR-POL-1: profile must exist (synchronous call, user token propagated)
    resp = ctx.client("customer", st.customer_service_url).request("GET", "/customers/me", token=principal.token)
    if resp.status_code == 404:
        raise BusinessRuleViolation("Create your customer profile before requesting a quote", rule="BR-POL-1", code="profile_required")
    if resp.status_code != 200:
        raise UpstreamError("customer-service error")
    if st.policy_require_kyc and resp.json().get("kyc_status") != "VERIFIED":
        raise BusinessRuleViolation("KYC verification is required before requesting a quote", rule="BR-POL-1", code="kyc_required")

    calc_req: dict[str, Any] = {
        "product": body.product,
        "sum_insured": str(body.sum_insured),
        "term_years": body.term_years,
        "payment_frequency": body.payment_frequency,
        "insured": body.insured.model_dump(mode="json", include={"date_of_birth", "smoker", "pre_existing_conditions", "hazardous_occupation"}),
    }
    if body.motor:
        calc_req["motor"] = body.motor.model_dump(include={"vehicle_age_years", "claim_free_years"})
    # BR-POL-2: price with the premium service's ACTIVE rule set
    resp = ctx.client("premium", st.premium_service_url).request("POST", "/premium/calculate", token=principal.token, json=calc_req)
    if resp.status_code == 422:
        err = resp.json()
        raise BusinessRuleViolation(err.get("detail", "Not eligible"), rule=err.get("rule"), code=err.get("code", "ineligible"))
    if resp.status_code != 200:
        raise UpstreamError("premium-service error")
    result = resp.json()
    b = result["breakdown"]

    q = Quote(
        customer_id=principal.user_id,
        product=body.product,
        sum_insured=body.sum_insured,
        term_years=body.term_years,
        payment_frequency=body.payment_frequency,
        insured=body.insured.model_dump(mode="json"),
        motor=body.motor.model_dump(mode="json") if body.motor else None,
        premium_breakdown=b,
        rule_set_version=b["rule_set_version"],
        calculation_id=result["calculation_id"],
        installment_amount=Decimal(b["installment_amount"]),
        gross_annual_premium=Decimal(b["gross_annual_premium"]),
        currency=b["currency"],
        valid_until=today(ctx) + timedelta(days=st.quote_validity_days),  # BR-POL-3
    )
    s.add(q)
    s.flush()
    emit_event(s, ctx, "quote.created", quote_out(q).model_dump(mode="json"))
    record_audit(s, ctx, principal, "quote.create", "quote", q.id)
    return q


def refresh_quote_status(ctx: ServiceContext, q: Quote) -> None:
    if q.status == "ACTIVE" and q.valid_until < today(ctx):
        q.status = "EXPIRED"


# ------------------------------------------------------------------ policies


def purchase(s: Session, ctx: ServiceContext, principal: Principal, body: PurchaseRequest) -> Policy:
    st = ctx.settings
    q = get_quote_for(s, principal, body.quote_id)
    if q.customer_id != principal.user_id:
        raise NotFound("Quote not found")
    refresh_quote_status(ctx, q)
    if q.status != "ACTIVE":
        raise BusinessRuleViolation(f"Quote is {q.status} and cannot be purchased", rule="BR-POL-3", code="quote_not_active")
    t = today(ctx)
    if not t <= body.requested_start_date <= t + timedelta(days=st.max_start_offset_days):  # BR-POL-9
        raise BusinessRuleViolation(f"Start date must be within {st.max_start_offset_days} days from today", rule="BR-POL-9", code="invalid_start_date")

    p = Policy(
        customer_id=q.customer_id,
        quote_id=q.id,
        product=q.product,
        status="PENDING_REVIEW",
        sum_insured=q.sum_insured,
        term_years=q.term_years,
        payment_frequency=q.payment_frequency,
        installment_amount=q.installment_amount,
        gross_annual_premium=q.gross_annual_premium,
        currency=q.currency,
        insured=q.insured,
        motor=q.motor,
        premium_breakdown=q.premium_breakdown,
        rule_set_version=q.rule_set_version,
        requested_start_date=body.requested_start_date,
    )
    s.add(p)
    q.status = "CONVERTED"  # BR-POL-4
    s.flush()
    s.add(PolicyStatusHistory(policy_id=p.id, from_status=None, to_status="PENDING_REVIEW", actor_id=principal.user_id))
    emit_event(s, ctx, "policy.submitted", snapshot(p))
    record_audit(s, ctx, principal, "policy.submit", "policy", p.id)

    # Q7: optional straight-through approval for small, clean risks.
    threshold = st.policy_auto_approve_max_si
    if threshold > 0 and p.sum_insured <= threshold and not q.premium_breakdown.get("loadings"):
        _approve(s, ctx, p, "system", "Auto-approved: within straight-through limits")
    return p


def _approve(s: Session, ctx: ServiceContext, p: Policy, actor: str, reason: str | None) -> None:
    _transition(s, p, "APPROVED", actor, reason)
    p.decision_by, p.decision_reason, p.decided_at = actor, reason, utcnow()
    s.flush()
    emit_event(s, ctx, "policy.approved", snapshot(p) | {"reviewer_id": actor})
    record_audit(s, ctx, actor, "policy.approve", "policy", p.id)


def decide(s: Session, ctx: ServiceContext, principal: Principal, policy_id: str, decision: str, reason: str | None) -> Policy:
    p = get_policy_for(s, principal, policy_id)
    if p.status != "PENDING_REVIEW":  # BR-POL-5
        raise Conflict(f"Policy is {p.status}; only PENDING_REVIEW can be decided", code="invalid_state")
    if decision == "APPROVE":
        _transition(s, p, "APPROVED", principal.user_id, reason)
        event = "policy.approved"
    else:
        _transition(s, p, "REJECTED", principal.user_id, reason)
        event = "policy.rejected"
    p.decision_by, p.decision_reason, p.decided_at = principal.user_id, reason, utcnow()
    s.flush()
    emit_event(s, ctx, event, snapshot(p) | {"reviewer_id": principal.user_id})
    record_audit(s, ctx, principal, f"policy.{decision.lower()}", "policy", p.id, details={"reason": reason})
    return p


def cancel(s: Session, ctx: ServiceContext, principal: Principal, policy_id: str, reason: str) -> Policy:
    p = get_policy_for(s, principal, policy_id)
    is_admin = principal.has_any(ROLE_ADMIN)
    owner_ok = p.customer_id == principal.user_id and p.status in ("PENDING_REVIEW", "APPROVED")
    admin_ok = is_admin and p.status in ("PENDING_REVIEW", "APPROVED", "ACTIVE")
    if not (owner_ok or admin_ok):  # BR-POL-8
        raise Conflict(f"Policy in status {p.status} cannot be cancelled by you", code="invalid_state")
    _transition(s, p, "CANCELLED", principal.user_id, reason)
    p.cancelled_reason = reason
    s.flush()
    emit_event(s, ctx, "policy.cancelled", snapshot(p))
    record_audit(s, ctx, principal, "policy.cancel", "policy", p.id, details={"reason": reason})
    return p


# ------------------------------------------------------------------ event handlers


def on_payment_completed(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    """BR-POL-6 / BR-POL-7."""
    pay = env.payload
    p = s.get(Policy, pay["policy_id"])
    if p is None:
        log.error("payment for unknown policy %s", pay["policy_id"])
        return
    paid_on = datetime.fromisoformat(pay["paid_at"]).astimezone(ZoneInfo(ctx.settings.timezone)).date()
    period = (lambda d: add_months(d, 1)) if p.payment_frequency == "MONTHLY" else (lambda d: add_years(d, 1))
    if p.status == "APPROVED":
        start = max(p.requested_start_date, paid_on)
        p.start_date = start
        p.end_date = add_years(start, p.term_years) - timedelta(days=1)
        p.paid_until = min(period(start) - timedelta(days=1), p.end_date)
        p.policy_number = _new_policy_number(s, p, start)
        p.activated_at = utcnow()
        _transition(s, p, "ACTIVE", "system", f"payment {pay['id']}")
        s.flush()
        emit_event(s, ctx, "policy.activated", snapshot(p))
        record_audit(s, ctx, "system", "policy.activate", "policy", p.id, details={"payment_id": pay["id"]})
    elif p.status == "ACTIVE" and p.paid_until and p.end_date:
        p.paid_until = min(period(p.paid_until + timedelta(days=1)) - timedelta(days=1), p.end_date)
        record_audit(s, ctx, "system", "policy.installment_applied", "policy", p.id, details={"payment_id": pay["id"], "paid_until": str(p.paid_until)})
    else:
        # Payment arrived for a policy that can no longer accept it (e.g. cancelled meanwhile).
        record_audit(s, ctx, "system", "policy.payment_unapplied", "policy", p.id, outcome="FAILURE", details={"payment_id": pay["id"], "status": p.status})


HANDLERS = {"payment.completed": on_payment_completed}
