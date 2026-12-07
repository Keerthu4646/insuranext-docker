from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select

from insurance_common.audit import record_audit
from insurance_common.security import ALL_ROLES, ROLE_ADMIN, ROLE_CUSTOMER, STAFF_ROLES, Principal, require_roles

from . import domain
from .models import Claim
from .schemas import ClaimCreate, ClaimOut, ClaimStats, ClaimStatus, Decide, Message, Recommend, RequestInfo, Withdraw

router = APIRouter(prefix="/claims", tags=["claims"])
customer = require_roles(ROLE_CUSTOMER)
staff = require_roles(*STAFF_ROLES)
anyone = require_roles(*ALL_ROLES)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ClaimOut, summary="File a claim on one of your active policies")
def file_claim(body: ClaimCreate, request: Request, p: Principal = Depends(customer)) -> ClaimOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = domain.submit(s, ctx, p, body)
        record_audit(s, ctx, p, "claim.submit", "claim", c.id, details={"policy_id": c.policy_id, "amount": str(c.amount_claimed), "type": c.claim_type})
        return domain.to_out(s, c, p)


@router.get("", response_model=list[ClaimOut], summary="List claims (own for customers, all for staff)")
def list_claims(
    request: Request,
    status_: ClaimStatus | None = Query(None, alias="status"),
    policy_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    p: Principal = Depends(anyone),
) -> list[ClaimOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        stmt = select(Claim).order_by(Claim.created_at.desc()).limit(limit)
        if not p.is_staff:
            stmt = stmt.where(Claim.customer_id == p.user_id)
        if status_:
            stmt = stmt.where(Claim.status == status_)
        if policy_id:
            stmt = stmt.where(Claim.policy_id == policy_id)
        return [domain.to_out(s, c, p) for c in s.scalars(stmt)]


@router.get("/stats", response_model=ClaimStats, summary="Claim volumes and amounts (staff)")
def claim_stats(request: Request, _: Principal = Depends(staff)) -> ClaimStats:
    with request.app.state.ctx.db.session() as s:
        return ClaimStats.model_validate(domain.stats(s))


@router.get("/{claim_id}", response_model=ClaimOut, summary="Get a claim with its timeline")
def get_claim(claim_id: str, request: Request, p: Principal = Depends(anyone)) -> ClaimOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = domain.get_claim(s, p, claim_id, ctx)
        record_audit(s, ctx, p, "claim.view", "claim", c.id)  # record access log (BR-CLM-8)
        return domain.to_out(s, c, p)


@router.post("/{claim_id}/respond", response_model=ClaimOut, summary="Reply to an information request (customer)")
def respond(claim_id: str, body: Message, request: Request, p: Principal = Depends(customer)) -> ClaimOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = domain.respond(s, ctx, p, domain.get_claim(s, p, claim_id, ctx), body.message)
        record_audit(s, ctx, p, "claim.respond", "claim", c.id)
        return domain.to_out(s, c, p)


@router.post("/{claim_id}/withdraw", response_model=ClaimOut, summary="Withdraw an open claim (customer)")
def withdraw(claim_id: str, body: Withdraw, request: Request, p: Principal = Depends(customer)) -> ClaimOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = domain.withdraw(s, ctx, p, domain.get_claim(s, p, claim_id, ctx), body.reason)
        record_audit(s, ctx, p, "claim.withdraw", "claim", c.id)
        return domain.to_out(s, c, p)


@router.post("/{claim_id}/request-info", response_model=ClaimOut, summary="Ask the customer for more information (underwriter/admin)")
def request_info(claim_id: str, body: RequestInfo, request: Request, p: Principal = Depends(staff)) -> ClaimOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = domain.request_info(s, ctx, p, domain.get_claim(s, p, claim_id), body)
        record_audit(s, ctx, p, "claim.request_info", "claim", c.id)
        return domain.to_out(s, c, p)


@router.post("/{claim_id}/recommend", response_model=ClaimOut, summary="Recommend approve or reject (underwriter/admin); admin makes the final decision")
def recommend(claim_id: str, body: Recommend, request: Request, p: Principal = Depends(staff)) -> ClaimOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = domain.recommend(s, ctx, p, domain.get_claim(s, p, claim_id), body)
        record_audit(s, ctx, p, "claim.recommend", "claim", c.id, details={"recommendation": body.recommendation})
        return domain.to_out(s, c, p)


@router.post("/{claim_id}/decide", response_model=ClaimOut, summary="Final decision: approve or reject the claim (admin only)")
def decide(claim_id: str, body: Decide, request: Request, p: Principal = Depends(require_roles(ROLE_ADMIN))) -> ClaimOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        c = domain.decide(s, ctx, p, domain.get_claim(s, p, claim_id), body)
        record_audit(
            s,
            ctx,
            p,
            "claim.decide",
            "claim",
            c.id,
            outcome=c.status,
            details={"approved_amount": str(c.approved_amount) if c.approved_amount else None, "recommendation": c.recommendation},
        )
        return domain.to_out(s, c, p)
