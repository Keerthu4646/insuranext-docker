from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from insurance_common.audit import record_audit
from insurance_common.db import utcnow
from insurance_common.errors import BusinessRuleViolation, Conflict, NotFound
from insurance_common.events import emit_event
from insurance_common.security import ROLE_ADMIN, ROLE_CUSTOMER, STAFF_ROLES, Principal, require_roles

from . import kyc
from .models import Customer
from .schemas import Address, CustomerIn, CustomerOut, KycApply, KycReject

router = APIRouter(prefix="/customers", tags=["customers"])


def to_out(c: Customer) -> CustomerOut:
    return CustomerOut(
        id=c.id,
        email=c.email,
        full_name=c.full_name,
        date_of_birth=c.date_of_birth,
        phone=c.phone,
        address=Address(line1=c.address_line1, line2=c.address_line2, city=c.city, state=c.state, postal_code=c.postal_code, country=c.country),
        national_id_last4=c.national_id_last4,
        kyc_status=c.kyc_status,
        kyc_id_type=c.kyc_id_type,
        kyc_id_last4=c.kyc_id_last4,
        kyc_submitted_at=c.kyc_submitted_at,
        kyc_verified_at=c.kyc_verified_at,
        kyc_rejection_reason=c.kyc_rejection_reason,
        created_at=c.created_at,
        updated_at=c.updated_at,
    )


def _apply(c: Customer, body: CustomerIn) -> None:
    c.full_name, c.date_of_birth, c.phone, c.national_id_last4 = body.full_name, body.date_of_birth, body.phone, body.national_id_last4
    a = body.address
    c.address_line1, c.address_line2, c.city, c.state, c.postal_code, c.country = a.line1, a.line2, a.city, a.state, a.postal_code, a.country


def _event_payload(c: Customer) -> dict:
    return {"customer_id": c.id, "email": c.email, "full_name": c.full_name, "phone": c.phone, "kyc_status": c.kyc_status}


def _get(s: Session, customer_id: str) -> Customer:
    c = s.get(Customer, customer_id)
    if c is None:
        raise NotFound("Customer profile not found", code="profile_not_found")
    return c


@router.post("/me", status_code=status.HTTP_201_CREATED, response_model=CustomerOut, summary="Create my profile")
def create_me(body: CustomerIn, request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> CustomerOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        if s.get(Customer, p.user_id):
            raise Conflict("Profile already exists", code="profile_exists")
        c = Customer(id=p.user_id, email=p.email or "")
        _apply(c, body)
        s.add(c)
        s.flush()
        emit_event(s, ctx, "customer.created", _event_payload(c))
        record_audit(s, ctx, p, "customer.create", "customer", c.id)
        return to_out(c)


@router.get("/me", response_model=CustomerOut, summary="Get my profile")
def get_me(request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> CustomerOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return to_out(_get(s, p.user_id))


@router.put("/me", response_model=CustomerOut, summary="Update my profile")
def update_me(body: CustomerIn, request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> CustomerOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = _get(s, p.user_id)
        _apply(c, body)
        c.updated_at = utcnow()
        emit_event(s, ctx, "customer.updated", _event_payload(c))
        record_audit(s, ctx, p, "customer.update", "customer", c.id)
        return to_out(c)


@router.get("", response_model=list[CustomerOut], summary="Search customers (staff)")
def search(
    request: Request,
    q: str | None = Query(None, max_length=100),
    kyc_status: str | None = Query(None, pattern="^(PENDING|SUBMITTED|VERIFIED|REJECTED)$"),
    limit: int = Query(50, ge=1, le=200),
    _: Principal = Depends(require_roles(*STAFF_ROLES)),
) -> list[CustomerOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        stmt = select(Customer).order_by(Customer.created_at.desc()).limit(limit)
        if q:
            like = f"%{q.lower()}%"
            stmt = stmt.where(or_(Customer.full_name.ilike(like), Customer.email.ilike(like)))
        if kyc_status:
            stmt = stmt.where(Customer.kyc_status == kyc_status)
        return [to_out(c) for c in s.scalars(stmt)]


@router.get("/{customer_id}", response_model=CustomerOut, summary="Get customer (staff)")
def get_customer(customer_id: str, request: Request, p: Principal = Depends(require_roles(*STAFF_ROLES))) -> CustomerOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = _get(s, customer_id)
        record_audit(s, ctx, p, "customer.view", "customer", c.id)  # record access log (BR-SEC-REC)
        return to_out(c)


@router.post("/me/kyc", response_model=CustomerOut, summary="Apply for KYC with one government ID (customer)")
def apply_kyc(body: KycApply, request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> CustomerOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = _get(s, p.user_id)
        if c.kyc_status in ("SUBMITTED", "VERIFIED"):
            raise Conflict(f"KYC is already {c.kyc_status.lower()}", code="kyc_already_" + c.kyc_status.lower())
        problem = kyc.id_problem(body.id_type, body.id_number)
        if problem:
            _reject_attempt(s, ctx, p, c, "invalid_id")
            raise BusinessRuleViolation(problem, rule="BR-CUS-4", code="kyc_invalid_id")
        if not kyc.names_match(c.full_name, body.name_on_id) or body.date_of_birth_on_id != c.date_of_birth:
            _reject_attempt(s, ctx, p, c, "details_mismatch")
            raise BusinessRuleViolation(
                "The name or date of birth on the ID doesn't match your profile. Update your profile or check the ID.", rule="BR-CUS-5", code="kyc_details_mismatch"
            )
        digest = kyc.id_hash(ctx.settings.kyc_id_pepper, body.id_type, body.id_number)
        other = s.scalar(select(Customer.id).where(Customer.kyc_id_hash == digest, Customer.id != c.id))
        if other:
            _reject_attempt(s, ctx, p, c, "id_in_use")
            raise BusinessRuleViolation("This ID is already linked to another account. Contact support.", rule="BR-CUS-6", code="kyc_id_in_use")
        c.kyc_status, c.kyc_id_type, c.kyc_id_last4, c.kyc_id_hash = "SUBMITTED", body.id_type, kyc.mask(body.id_number), digest
        c.kyc_submitted_at, c.kyc_rejection_reason, c.kyc_verified_at, c.kyc_verified_by = utcnow(), None, None, None
        emit_event(s, ctx, "customer.updated", _event_payload(c))
        record_audit(s, ctx, p, "customer.kyc_apply", "customer", c.id, details={"id_type": body.id_type})
        return to_out(c)


def _reject_attempt(_s: Session, ctx, p: Principal, c: Customer, why: str) -> None:
    """Failed KYC attempts are audited (without the ID number) in their own transaction, because the request's
    transaction is rolled back by the error - so repeated probing stays visible."""
    with ctx.db.session() as s2:
        record_audit(s2, ctx, p, "customer.kyc_apply", "customer", c.id, outcome="DENIED", details={"reason": why})


@router.post("/{customer_id}/kyc/verify", response_model=CustomerOut, summary="Verify a submitted KYC application (admin)")
def verify_kyc(customer_id: str, request: Request, p: Principal = Depends(require_roles(ROLE_ADMIN))) -> CustomerOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = _get(s, customer_id)
        if c.kyc_status != "SUBMITTED":
            raise BusinessRuleViolation("Only a submitted KYC application with an ID document can be verified", rule="BR-CUS-7", code="kyc_not_submitted")
        c.kyc_status, c.kyc_verified_by, c.kyc_verified_at = "VERIFIED", p.user_id, utcnow()
        emit_event(s, ctx, "customer.updated", _event_payload(c))
        record_audit(s, ctx, p, "customer.kyc_verify", "customer", c.id, details={"id_type": c.kyc_id_type})
        return to_out(c)


@router.post("/{customer_id}/kyc/reject", response_model=CustomerOut, summary="Reject a submitted KYC application with a reason (admin)")
def reject_kyc(customer_id: str, body: KycReject, request: Request, p: Principal = Depends(require_roles(ROLE_ADMIN))) -> CustomerOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = _get(s, customer_id)
        if c.kyc_status != "SUBMITTED":
            raise BusinessRuleViolation("Only a submitted KYC application can be rejected", rule="BR-CUS-7", code="kyc_not_submitted")
        c.kyc_status, c.kyc_rejection_reason, c.kyc_id_hash = "REJECTED", body.reason, None
        emit_event(s, ctx, "customer.updated", _event_payload(c))
        record_audit(s, ctx, p, "customer.kyc_reject", "customer", c.id)
        return to_out(c)
