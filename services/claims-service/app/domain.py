"""Claims workflow (BR-CLM-1..9).

    customer submits ──> SUBMITTED ──(staff asks)──> INFO_REQUESTED ──(customer replies)──> IN_REVIEW
                             │  └──(underwriter/admin recommends)──> IN_REVIEW                │
                             └──────────────(admin decides: final)──> APPROVED | REJECTED <────┘
    customer may withdraw while the claim is open ──> WITHDRAWN

Policy facts come from policy-service at submission (never from the client). document-service runs a RAG
assessment with Azure AI Foundry on `claim.submitted` and replies with `claim.assessed`; it is advisory only.
"""

from __future__ import annotations

import secrets
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from insurance_common.audit import record_audit
from insurance_common.db import utcnow
from insurance_common.errors import BusinessRuleViolation, Conflict, NotFound, UpstreamError
from insurance_common.events import EventEnvelope, emit_event
from insurance_common.guardrails import check_prompt
from insurance_common.security import ROLE_ADMIN, ROLE_UNDERWRITER, Principal
from insurance_common.service import ServiceContext

from .models import Claim, ClaimEvent
from .schemas import CLAIM_TYPES, ClaimCreate, ClaimOut, Decide, Recommend, RequestInfo

OPEN = ("SUBMITTED", "IN_REVIEW", "INFO_REQUESTED")
ACCIDENT_TYPES = {"ACCIDENT_DAMAGE", "THEFT", "NATURAL_CALAMITY", "THIRD_PARTY"}


def _role(p: Principal) -> str:
    return ROLE_ADMIN if ROLE_ADMIN in p.roles else ROLE_UNDERWRITER if ROLE_UNDERWRITER in p.roles else "customer"


def _timeline(s: Session, claim: Claim, p: Principal | None, action: str, note: str | None = None, internal: bool = False) -> None:
    s.add(
        ClaimEvent(
            claim_id=claim.id,
            actor_id=p.user_id if p else "system",
            actor_role=_role(p) if p else "system",
            action=action,
            note=note,
            internal=internal,
        )
    )


def snapshot(c: Claim) -> dict[str, Any]:
    """Event payload (contracts/events.yaml: _claim_snapshot)."""
    return {
        "id": c.id,
        "claim_number": c.claim_number,
        "customer_id": c.customer_id,
        "policy_id": c.policy_id,
        "policy_number": c.policy_number,
        "product": c.product,
        "insured_name": c.insured_name,
        "sum_insured": str(c.sum_insured),
        "claim_type": c.claim_type,
        "incident_date": c.incident_date.isoformat(),
        "description": c.description,
        "amount_claimed": str(c.amount_claimed),
        "currency": c.currency,
        "status": c.status,
        "info_request": c.info_request,
        "approved_amount": str(c.approved_amount) if c.approved_amount is not None else None,
        "decision_reason": c.decision_reason,
    }


def to_out(s: Session, c: Claim, p: Principal) -> ClaimOut:
    s.flush()  # so row_version reflects this request's change
    out = ClaimOut.model_validate(c)
    events = s.scalars(select(ClaimEvent).where(ClaimEvent.claim_id == c.id).order_by(ClaimEvent.at)).all()
    if p.is_staff:
        return out.model_copy(update={"timeline": events})
    # customers never see internal notes, recommendations, policy checks or the AI assessment (BR-CLM-8)
    hidden = dict.fromkeys(("checks", "ai_assessment", "recommendation", "recommended_amount", "recommendation_note", "recommended_by", "decided_by"))
    return out.model_copy(update={**hidden, "timeline": [e for e in events if not e.internal]})


def get_claim(s: Session, p: Principal, claim_id: str, ctx: ServiceContext | None = None) -> Claim:
    """Record access guardrail: customers reach only their own claims; a denied attempt on an existing claim is
    audited in its own transaction (the request is rolled back), and the caller just sees 404 (BR-CLM-8)."""
    c = s.get(Claim, claim_id)
    if c is not None and not p.is_staff and c.customer_id != p.user_id:
        if ctx is not None:
            with ctx.db.session() as s2:
                record_audit(s2, ctx, p, "claim.access_denied", "claim", c.id, outcome="DENIED")
        c = None
    if c is None:
        raise NotFound("Claim not found")
    return c


def kyc_status(ctx: ServiceContext, token: str, customer_id: str | None = None) -> str:
    """KYC status from customer-service: own profile with the customer's token, or a customer's record for staff."""
    path = f"/customers/{customer_id}" if customer_id else "/customers/me"
    resp = ctx.client("customer", ctx.settings.customer_service_url).request("GET", path, token=token)
    if resp.status_code == 404:
        return "NO_PROFILE"
    if resp.status_code != 200:
        raise UpstreamError("customer-service error")
    return resp.json().get("kyc_status", "PENDING")


KYC_MESSAGES = {
    "NO_PROFILE": "Complete your profile and verify your identity (Profile > Identity verification) before filing a claim.",
    "PENDING": "Verify your identity with a government ID (Profile > Identity verification) before filing a claim.",
    "SUBMITTED": "Your identity documents are being checked. You can file a claim as soon as they are verified.",
    "REJECTED": "Your identity verification was not accepted. Apply again with a valid ID (Profile > Identity verification).",
}


def _expect(c: Claim, version: int, *allowed: str) -> None:
    if c.row_version != version:
        raise Conflict("This claim was changed by someone else. Reload it and try again.", code="stale_claim")
    if c.status not in allowed:
        raise Conflict(f"Claim is {c.status}; this action needs {' or '.join(allowed)}", code="invalid_state")


# ------------------------------------------------------------------ submission


def policy_checks(settings, pol: dict, body: ClaimCreate, open_same_day: int) -> list[dict]:
    """Deterministic checks shown to staff. FAIL blocks submission; WARN is for the reviewer (BR-CLM-2..4)."""
    today = date.today()
    start = date.fromisoformat(pol["start_date"]) if pol.get("start_date") else None
    end = date.fromisoformat(pol["end_date"]) if pol.get("end_date") else None
    paid_until = date.fromisoformat(pol["paid_until"]) if pol.get("paid_until") else None
    sum_insured = Decimal(str(pol["sum_insured"]))
    checks: list[dict] = []

    def add(code: str, ok: bool, msg_ok: str, msg_bad: str, rule: str, severity: str = "FAIL") -> None:
        checks.append({"code": code, "result": "PASS" if ok else severity, "message": msg_ok if ok else msg_bad, "rule": rule})

    add("policy_active", pol["status"] == "ACTIVE", "Policy is active.", f"Policy is {pol['status']}; only active policies can be claimed on.", "BR-CLM-1")
    add(
        "claim_type_matches_product",
        body.claim_type in CLAIM_TYPES[pol["product"]],
        "Claim type matches the product.",
        f"{body.claim_type.replace('_', ' ').lower()} is not a claim type for {pol['product'].lower()} cover.",
        "BR-CLM-1",
    )
    within = bool(start and end and start <= body.incident_date <= end) and body.incident_date <= today
    add(
        "incident_within_cover",
        within,
        f"Incident date is within the period of insurance ({start} to {end}).",
        f"Incident date {body.incident_date} is outside the period of insurance ({start} to {end}) or in the future.",
        "BR-CLM-2",
    )
    add(
        "amount_within_sum_insured",
        body.amount_claimed <= sum_insured,
        f"Amount claimed is within the sum insured (INR {sum_insured:,.2f}).",
        f"Amount claimed exceeds the sum insured (INR {sum_insured:,.2f}).",
        "BR-CLM-3",
    )
    add(
        "premium_paid",
        bool(paid_until and body.incident_date <= paid_until),
        f"Premium is paid until {paid_until}.",
        f"Premium was only paid until {paid_until}; check the grace period before approving.",
        "BR-CLM-4",
        "WARN",
    )
    if pol["product"] == "HEALTH" and start and body.claim_type != "PRE_POST_HOSPITALISATION":
        days = (body.incident_date - start).days
        add(
            "initial_waiting_period",
            days >= settings.health_initial_waiting_days,
            "Outside the initial waiting period.",
            f"Incident {days} day(s) after the policy started: illness in the first {settings.health_initial_waiting_days} days is not covered (accidents are).",
            "BR-CLM-4",
            "WARN",
        )
    add(
        "timely_notification",
        (today - body.incident_date).days <= settings.late_notification_days,
        "Claim notified on time.",
        f"Claim notified {(today - body.incident_date).days} days after the incident (more than {settings.late_notification_days}).",
        "BR-CLM-4",
        "WARN",
    )
    add("no_duplicate", open_same_day == 0, "No other open claim for this incident.", "Another open claim exists for this policy and incident date.", "BR-CLM-4", "WARN")
    return checks


def _claim_number(s: Session, on: date) -> str:
    while True:
        num = f"CLM-{on.year}-{secrets.randbelow(10**8):08d}"
        if not s.scalar(select(Claim.id).where(Claim.claim_number == num)):
            return num


def submit(s: Session, ctx: ServiceContext, p: Principal, body: ClaimCreate) -> Claim:
    # Guardrails first: verified KYC (BR-CLM-10), then the free text the AI will read (BR-AI-1..2)
    if ctx.settings.claims_require_kyc:
        kyc = kyc_status(ctx, p.token)
        if kyc != "VERIFIED":
            raise BusinessRuleViolation(KYC_MESSAGES.get(kyc, KYC_MESSAGES["PENDING"]), rule="BR-CLM-10", code="claim_kyc_required")
    checked = check_prompt(body.description, field_name="description", min_chars=20, max_chars=2000)
    body = body.model_copy(update={"description": checked.text})
    resp = ctx.client("policy", ctx.settings.policy_service_url).request("GET", f"/policies/{body.policy_id}", token=p.token)
    if resp.status_code == 404:
        raise NotFound("Policy not found")
    if resp.status_code != 200:
        raise UpstreamError("policy-service error")
    pol = resp.json()
    if pol["customer_id"] != p.user_id:
        raise NotFound("Policy not found")
    open_same_day = len(s.scalars(select(Claim.id).where(Claim.policy_id == pol["id"], Claim.incident_date == body.incident_date, Claim.status.in_(OPEN))).all())
    checks = policy_checks(ctx.settings, pol, body, open_same_day)
    failed = [c for c in checks if c["result"] == "FAIL"]
    if failed:
        raise BusinessRuleViolation(failed[0]["message"], rule=failed[0]["rule"], code=f"claim_{failed[0]['code']}")

    c = Claim(
        claim_number=_claim_number(s, date.today()),
        customer_id=p.user_id,
        policy_id=pol["id"],
        policy_number=pol["policy_number"],
        product=pol["product"],
        insured_name=(pol.get("insured") or {}).get("full_name"),
        sum_insured=Decimal(str(pol["sum_insured"])),
        claim_type=body.claim_type,
        incident_date=body.incident_date,
        description=body.description,
        amount_claimed=body.amount_claimed,
        currency=pol.get("currency", "INR"),
        status="SUBMITTED",
        checks=checks,
    )
    s.add(c)
    s.flush()
    _timeline(s, c, p, "submitted", f"Claim for INR {body.amount_claimed:,.2f} submitted.")
    emit_event(s, ctx, "claim.submitted", snapshot(c))
    return c


# ------------------------------------------------------------------ customer actions


def respond(s: Session, ctx: ServiceContext, p: Principal, c: Claim, message: str) -> Claim:
    if c.customer_id != p.user_id:
        raise NotFound("Claim not found")
    if c.status != "INFO_REQUESTED":
        raise Conflict(f"Claim is {c.status}; there is no open information request", code="invalid_state")
    message = check_prompt(message, field_name="reply", min_chars=5, max_chars=2000).text
    c.status = "IN_REVIEW"
    _timeline(s, c, p, "customer_replied", message)
    return c


def withdraw(s: Session, ctx: ServiceContext, p: Principal, c: Claim, reason: str | None) -> Claim:
    if c.customer_id != p.user_id:
        raise NotFound("Claim not found")
    if c.status not in OPEN:
        raise Conflict(f"Claim is {c.status}; only open claims can be withdrawn", code="invalid_state")
    c.status = "WITHDRAWN"
    _timeline(s, c, p, "withdrawn", reason)
    emit_event(s, ctx, "claim.withdrawn", snapshot(c))
    return c


# ------------------------------------------------------------------ staff actions


def request_info(s: Session, ctx: ServiceContext, p: Principal, c: Claim, body: RequestInfo) -> Claim:
    _expect(c, body.version, "SUBMITTED", "IN_REVIEW")
    c.status, c.info_request = "INFO_REQUESTED", body.message
    _timeline(s, c, p, "info_requested", body.message)
    emit_event(s, ctx, "claim.info_requested", snapshot(c))
    return c


def recommend(s: Session, ctx: ServiceContext, p: Principal, c: Claim, body: Recommend) -> Claim:
    """Underwriter (or admin) recommendation; the final decision stays with an admin (BR-CLM-5)."""
    _expect(c, body.version, "SUBMITTED", "IN_REVIEW")
    if body.recommendation == "APPROVE" and body.amount is not None and body.amount > min(c.amount_claimed, c.sum_insured):
        raise BusinessRuleViolation("Recommended amount cannot exceed the amount claimed or the sum insured", rule="BR-CLM-6", code="amount_too_high")
    c.status = "IN_REVIEW"
    c.recommendation, c.recommendation_note, c.recommended_by = body.recommendation, body.note, p.user_id
    c.recommended_amount = (body.amount or c.amount_claimed) if body.recommendation == "APPROVE" else None
    _timeline(s, c, p, f"recommended_{body.recommendation.lower()}", body.note, internal=True)
    return c


def decide(s: Session, ctx: ServiceContext, p: Principal, c: Claim, body: Decide) -> Claim:
    """Final decision: admin only (enforced by the route) (BR-CLM-5, BR-CLM-6)."""
    _expect(c, body.version, "SUBMITTED", "IN_REVIEW")
    if body.decision == "APPROVE" and ctx.settings.claims_require_kyc and kyc_status(ctx, p.token, c.customer_id) != "VERIFIED":
        raise BusinessRuleViolation(
            "The customer's identity (KYC) is not verified; verify it before approving a payout.", rule="BR-CLM-10", code="claim_kyc_not_verified"
        )
    if body.decision == "APPROVE":
        amount = body.approved_amount or c.recommended_amount or c.amount_claimed
        if amount > min(c.amount_claimed, c.sum_insured):
            raise BusinessRuleViolation("Approved amount cannot exceed the amount claimed or the sum insured", rule="BR-CLM-6", code="amount_too_high")
        c.status, c.approved_amount = "APPROVED", amount
    else:
        c.status, c.approved_amount = "REJECTED", None
    c.decision_reason, c.decided_by, c.decided_at = body.reason, p.user_id, utcnow()
    _timeline(s, c, p, c.status.lower(), body.reason)
    emit_event(s, ctx, f"claim.{c.status.lower()}", snapshot(c))
    return c


def stats(s: Session) -> dict[str, Any]:
    rows = s.execute(select(Claim.status, Claim.amount_claimed, Claim.approved_amount)).all()
    by_status: dict[str, int] = {}
    for st, _, _ in rows:
        by_status[st] = by_status.get(st, 0) + 1
    decided = by_status.get("APPROVED", 0) + by_status.get("REJECTED", 0)
    return {
        "by_status": by_status,
        "open_claims": sum(by_status.get(x, 0) for x in OPEN),
        "awaiting_decision": by_status.get("SUBMITTED", 0) + by_status.get("IN_REVIEW", 0),
        "amount_claimed_open": sum((a for st, a, _ in rows if st in OPEN), Decimal("0")),
        "amount_approved": sum((ap for st, _, ap in rows if st == "APPROVED" and ap is not None), Decimal("0")),
        "approval_rate": round(by_status.get("APPROVED", 0) / decided, 3) if decided else None,
    }


# ------------------------------------------------------------------ events in


def on_assessed(env: EventEnvelope, s: Session, ctx: ServiceContext) -> None:
    a = env.payload
    c = s.get(Claim, a["claim_id"])
    if c is None:
        return
    keys = ("status", "recommendation", "summary", "reasons", "missing_documents", "questions", "citations", "model", "guardrails")
    c.ai_assessment = {k: a.get(k) for k in keys} | {"assessed_at": env.occurred_at.isoformat()}
    if c.status == "SUBMITTED":
        c.status = "IN_REVIEW"
    label = (a.get("recommendation") or "NEEDS_REVIEW").replace("_", " ").lower()
    _timeline(s, c, None, "ai_assessed", f"AI claim check: {label}.", internal=True)


HANDLERS = {"claim.assessed": on_assessed}
