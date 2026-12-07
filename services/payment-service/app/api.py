import hashlib
import json
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from sqlalchemy import func, select

from insurance_common.audit import record_audit
from insurance_common.db import utcnow
from insurance_common.errors import BusinessRuleViolation, Conflict, NotFound, UpstreamError
from insurance_common.events import emit_event
from insurance_common.security import ALL_ROLES, ROLE_ADMIN, ROLE_CUSTOMER, Principal, require_roles

from .models import Payment
from .schemas import PaymentOut, PaymentRequest, RefundRequest

router = APIRouter(prefix="/payments", tags=["payments"])


def _mask(req: PaymentRequest) -> str:
    if req.card_token:
        return f"card ****{req.card_token[-4:]}"
    user, _, bank = (req.upi_vpa or "").partition("@")
    return f"{user[:1]}***@{bank}"


def _payload(p: Payment) -> dict:
    return PaymentOut.model_validate(p).model_dump(mode="json")


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=PaymentOut,
    summary="Pay the next installment of a policy",
    responses={200: {"description": "Idempotent replay of an earlier request"}},
)
def create_payment(
    body: PaymentRequest,
    request: Request,
    response: Response,
    idempotency_key: str = Header(..., alias="Idempotency-Key", min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_\-]+$"),
    p: Principal = Depends(require_roles(ROLE_CUSTOMER)),
) -> PaymentOut:
    ctx = request.app.state.ctx
    req_hash = hashlib.sha256(json.dumps(body.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
    with ctx.db.session() as s:
        # BR-PAY-2 idempotency
        existing = s.scalar(select(Payment).where(Payment.customer_id == p.user_id, Payment.idempotency_key == idempotency_key))
        if existing:
            if existing.request_hash != req_hash:
                raise Conflict("Idempotency-Key reused with a different request", code="idempotency_conflict")
            response.status_code = 200
            return PaymentOut.model_validate(existing)

        # BR-PAY-1/3: amount & eligibility come from the policy service, never the client
        resp = ctx.client("policy", ctx.settings.policy_service_url).request("GET", f"/policies/{body.policy_id}", token=p.token)
        if resp.status_code == 404:
            raise NotFound("Policy not found")
        if resp.status_code != 200:
            raise UpstreamError("policy-service error")
        pol = resp.json()
        if pol["customer_id"] != p.user_id:
            raise NotFound("Policy not found")
        if pol["status"] not in ("APPROVED", "ACTIVE"):
            raise BusinessRuleViolation(f"Policy is {pol['status']}; payment not allowed", rule="BR-PAY-3", code="policy_not_payable")
        per_year = 12 if pol["payment_frequency"] == "MONTHLY" else 1
        paid_count = s.scalar(select(func.count()).select_from(Payment).where(Payment.policy_id == pol["id"], Payment.status == "SUCCEEDED")) or 0
        if paid_count >= pol["term_years"] * per_year or (pol.get("paid_until") and pol.get("end_date") and pol["paid_until"] >= pol["end_date"]):
            raise BusinessRuleViolation("Policy is fully paid", rule="BR-PAY-3", code="fully_paid")

        amount = Decimal(pol["installment_amount"])
        provider = ctx.extras["provider"]
        result = provider.charge(amount, pol["currency"], body.method, body.instrument, reference=pol["id"])
        pay = Payment(
            policy_id=pol["id"],
            customer_id=p.user_id,
            amount=amount,
            currency=pol["currency"],
            method=body.method,
            method_masked=_mask(body),
            status="SUCCEEDED" if result.success else "FAILED",
            provider=provider.name,
            provider_ref=result.provider_ref,
            failure_reason=result.failure_reason,
            idempotency_key=idempotency_key,
            request_hash=req_hash,
            paid_at=utcnow() if result.success else None,
        )
        s.add(pay)
        s.flush()
        emit_event(s, ctx, "payment.completed" if result.success else "payment.failed", _payload(pay))
        record_audit(s, ctx, p, "payment.charge", "payment", pay.id, outcome=pay.status, details={"policy_id": pol["id"], "amount": str(amount)})
        return PaymentOut.model_validate(pay)


@router.get("", response_model=list[PaymentOut], summary="List payments (own for customers, all for staff)")
def list_payments(
    request: Request, policy_id: str | None = None, limit: int = Query(100, ge=1, le=500), p: Principal = Depends(require_roles(*ALL_ROLES))
) -> list[PaymentOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        stmt = select(Payment).order_by(Payment.created_at.desc()).limit(limit)
        if not p.is_staff:
            stmt = stmt.where(Payment.customer_id == p.user_id)
        if policy_id:
            stmt = stmt.where(Payment.policy_id == policy_id)
        return [PaymentOut.model_validate(x) for x in s.scalars(stmt)]


@router.get("/{payment_id}", response_model=PaymentOut, summary="Get a payment")
def get_payment(payment_id: str, request: Request, p: Principal = Depends(require_roles(*ALL_ROLES))) -> PaymentOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        pay = s.get(Payment, payment_id)
        if pay is None or (not p.is_staff and pay.customer_id != p.user_id):
            raise NotFound("Payment not found")
        return PaymentOut.model_validate(pay)


@router.post("/{payment_id}/refund", response_model=PaymentOut, summary="Refund a payment (admin)")
def refund(payment_id: str, body: RefundRequest, request: Request, p: Principal = Depends(require_roles(ROLE_ADMIN))) -> PaymentOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        pay = s.get(Payment, payment_id)
        if pay is None:
            raise NotFound("Payment not found")
        if pay.status != "SUCCEEDED":  # BR-PAY-5
            raise Conflict(f"Payment is {pay.status}; only SUCCEEDED payments can be refunded", code="invalid_state")
        result = ctx.extras["provider"].refund(pay.provider_ref or "", pay.amount)
        if not result.success:
            raise UpstreamError("Refund failed at provider")
        pay.status, pay.refunded_at, pay.refunded_by, pay.refund_reason = "REFUNDED", utcnow(), p.user_id, body.reason
        emit_event(s, ctx, "payment.refunded", _payload(pay))
        record_audit(s, ctx, p, "payment.refund", "payment", pay.id, details={"reason": body.reason})
        return PaymentOut.model_validate(pay)
