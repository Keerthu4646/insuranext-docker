from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select

from insurance_common.security import ALL_ROLES, ROLE_CUSTOMER, STAFF_ROLES, Principal, require_roles

from . import domain
from .models import Policy, PolicyStatusHistory, Quote
from .schemas import CancelRequest, DecisionRequest, HistoryOut, PolicyOut, PolicyStatus, Product, PurchaseRequest, QuoteOut, QuoteRequest

quotes = APIRouter(prefix="/quotes", tags=["quotes"])
policies = APIRouter(prefix="/policies", tags=["policies"])


@quotes.post("", status_code=status.HTTP_201_CREATED, response_model=QuoteOut, summary="Request a priced quote")
def create_quote(body: QuoteRequest, request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> QuoteOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return domain.quote_out(domain.create_quote(s, ctx, p, body))


@quotes.get("", response_model=list[QuoteOut], summary="List my quotes")
def list_quotes(request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> list[QuoteOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        rows = list(s.scalars(select(Quote).where(Quote.customer_id == p.user_id).order_by(Quote.created_at.desc()).limit(100)))
        for q in rows:
            domain.refresh_quote_status(ctx, q)
        return [domain.quote_out(q) for q in rows]


@quotes.get("/{quote_id}", response_model=QuoteOut, summary="Get a quote")
def get_quote(quote_id: str, request: Request, p: Principal = Depends(require_roles(*ALL_ROLES))) -> QuoteOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        q = domain.get_quote_for(s, p, quote_id)
        domain.refresh_quote_status(ctx, q)
        return domain.quote_out(q)


@policies.post("", status_code=status.HTTP_201_CREATED, response_model=PolicyOut, summary="Buy a policy from a quote")
def purchase(body: PurchaseRequest, request: Request, p: Principal = Depends(require_roles(ROLE_CUSTOMER))) -> PolicyOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return domain.policy_out(domain.purchase(s, ctx, p, body))


@policies.get("", response_model=list[PolicyOut], summary="List policies (own for customers, all for staff)")
def list_policies(
    request: Request,
    status_: PolicyStatus | None = Query(None, alias="status"),
    product: Product | None = None,
    customer_id: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    p: Principal = Depends(require_roles(*ALL_ROLES)),
) -> list[PolicyOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        stmt = select(Policy).order_by(Policy.created_at.desc()).limit(limit)
        if not p.is_staff:
            stmt = stmt.where(Policy.customer_id == p.user_id)
        elif customer_id:
            stmt = stmt.where(Policy.customer_id == customer_id)
        if status_:
            stmt = stmt.where(Policy.status == status_)
        if product:
            stmt = stmt.where(Policy.product == product)
        return [domain.policy_out(x) for x in s.scalars(stmt)]


@policies.get("/{policy_id}", response_model=PolicyOut, summary="Get a policy")
def get_policy(policy_id: str, request: Request, p: Principal = Depends(require_roles(*ALL_ROLES))) -> PolicyOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return domain.policy_out(domain.get_policy_for(s, p, policy_id))


@policies.get("/{policy_id}/history", response_model=list[HistoryOut], summary="Policy status history")
def history(policy_id: str, request: Request, p: Principal = Depends(require_roles(*ALL_ROLES))) -> list[HistoryOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        domain.get_policy_for(s, p, policy_id)
        rows = s.scalars(select(PolicyStatusHistory).where(PolicyStatusHistory.policy_id == policy_id).order_by(PolicyStatusHistory.id))
        return [HistoryOut.model_validate(r, from_attributes=True) for r in rows]


@policies.post("/{policy_id}/decision", response_model=PolicyOut, summary="Approve or reject (underwriter/admin)")
def decide(policy_id: str, body: DecisionRequest, request: Request, p: Principal = Depends(require_roles(*STAFF_ROLES))) -> PolicyOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return domain.policy_out(domain.decide(s, ctx, p, policy_id, body.decision, body.reason))


@policies.post("/{policy_id}/cancel", response_model=PolicyOut, summary="Cancel a policy")
def cancel(policy_id: str, body: CancelRequest, request: Request, p: Principal = Depends(require_roles(*ALL_ROLES))) -> PolicyOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return domain.policy_out(domain.cancel(s, ctx, p, policy_id, body.reason))
