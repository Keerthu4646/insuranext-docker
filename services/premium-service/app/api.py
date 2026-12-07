from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from insurance_common.audit import record_audit
from insurance_common.db import utcnow
from insurance_common.errors import BusinessRuleViolation, Conflict, Forbidden, NotFound
from insurance_common.events import emit_event
from insurance_common.security import ROLE_ADMIN, Principal, get_principal, require_roles

from .models import PremiumCalculation, RuleSet
from .rules import CalculationRequest, PremiumBreakdown, RuleSetConfig, calculate

router = APIRouter(prefix="/premium", tags=["premium"])


class CalculationResult(BaseModel):
    calculation_id: str
    breakdown: PremiumBreakdown


class RuleSetIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    config: RuleSetConfig
    notes: str | None = Field(default=None, max_length=1000)


class RuleSetOut(BaseModel):
    version: int
    status: str
    config: RuleSetConfig
    notes: str | None
    created_by: str
    created_at: datetime
    activated_by: str | None
    activated_at: datetime | None


class ProductLimits(BaseModel):
    product: str
    min_sum_insured: str
    max_sum_insured: str
    min_age: int
    max_age: int
    min_term: int
    max_term: int
    risk_factors: list[str]


def _out(r: RuleSet) -> RuleSetOut:
    return RuleSetOut(
        version=r.version,
        status=r.status,
        config=RuleSetConfig.model_validate(r.config),
        notes=r.notes,
        created_by=r.created_by,
        created_at=r.created_at,
        activated_by=r.activated_by,
        activated_at=r.activated_at,
    )


def active_rule_set(s: Session) -> RuleSet:
    rs = s.scalar(select(RuleSet).where(RuleSet.status == "ACTIVE"))
    if rs is None:
        raise BusinessRuleViolation("No active premium rule set", rule="BR-PRM-1", code="no_active_rule_set")
    return rs


def today_local(tz: str = "Asia/Kolkata") -> date:
    return datetime.now(ZoneInfo(tz)).date()


@router.post("/calculate", response_model=CalculationResult, summary="Calculate premium with the active rule set")
def calculate_premium(body: CalculationRequest, request: Request, principal: Principal = Depends(get_principal)) -> CalculationResult:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        rs = active_rule_set(s)
        breakdown = calculate(RuleSetConfig.model_validate(rs.config), rs.version, body, today_local())
        calc = PremiumCalculation(
            rule_set_version=rs.version,
            requested_by=principal.user_id,
            request=body.model_dump(mode="json"),
            result=breakdown.model_dump(mode="json"),
        )
        s.add(calc)
        s.flush()
        return CalculationResult(calculation_id=calc.id, breakdown=breakdown)


@router.get("/products", response_model=list[ProductLimits], summary="Eligibility limits from the active rule set")
def products(request: Request, _: Principal = Depends(get_principal)) -> list[ProductLimits]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        cfg = RuleSetConfig.model_validate(active_rule_set(s).config)
    out = []
    for name, p in cfg.products.items():
        factors = sorted(p.loadings) + (["no_claim_bonus"] if p.ncb_slab else [])
        out.append(
            ProductLimits(
                product=name,
                min_sum_insured=str(p.min_sum_insured),
                max_sum_insured=str(p.max_sum_insured),
                min_age=p.min_age,
                max_age=p.max_age,
                min_term=p.min_term,
                max_term=p.max_term,
                risk_factors=factors,
            )
        )
    return out


@router.get("/rule-sets", response_model=list[RuleSetOut], summary="List rule sets (admin)")
def list_rule_sets(request: Request, _: Principal = Depends(require_roles(ROLE_ADMIN))) -> list[RuleSetOut]:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return [_out(r) for r in s.scalars(select(RuleSet).order_by(RuleSet.version.desc()))]


@router.get("/rule-sets/active", response_model=RuleSetOut, summary="Active rule set")
def get_active(request: Request, _: Principal = Depends(get_principal)) -> RuleSetOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        return _out(active_rule_set(s))


@router.get("/rule-sets/{version}", response_model=RuleSetOut, summary="Get rule set (admin)")
def get_rule_set(version: int, request: Request, _: Principal = Depends(require_roles(ROLE_ADMIN))) -> RuleSetOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        rs = s.get(RuleSet, version)
        if rs is None:
            raise NotFound("Rule set not found")
        return _out(rs)


@router.post("/rule-sets", status_code=status.HTTP_201_CREATED, response_model=RuleSetOut, summary="Create DRAFT rule set (admin)")
def create_rule_set(body: RuleSetIn, request: Request, principal: Principal = Depends(require_roles(ROLE_ADMIN))) -> RuleSetOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        version = (s.scalar(select(func.max(RuleSet.version))) or 0) + 1
        rs = RuleSet(version=version, status="DRAFT", config=body.config.model_dump(mode="json"), notes=body.notes, created_by=principal.user_id)
        s.add(rs)
        s.flush()
        record_audit(s, ctx, principal, "ruleset.create", "rule_set", str(version))
        return _out(rs)


@router.put("/rule-sets/{version}", response_model=RuleSetOut, summary="Update DRAFT rule set (admin)")
def update_rule_set(version: int, body: RuleSetIn, request: Request, principal: Principal = Depends(require_roles(ROLE_ADMIN))) -> RuleSetOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        rs = s.get(RuleSet, version)
        if rs is None:
            raise NotFound("Rule set not found")
        if rs.status != "DRAFT":
            raise Conflict("Only DRAFT rule sets can be modified", code="immutable_rule_set")  # BR-PRM-3
        rs.config, rs.notes = body.config.model_dump(mode="json"), body.notes
        record_audit(s, ctx, principal, "ruleset.update", "rule_set", str(version))
        return _out(rs)


@router.post("/rule-sets/{version}/activate", response_model=RuleSetOut, summary="Activate DRAFT rule set (admin, maker-checker)")
def activate_rule_set(version: int, request: Request, principal: Principal = Depends(require_roles(ROLE_ADMIN))) -> RuleSetOut:
    ctx = request.app.state.ctx
    with ctx.db.session() as s:
        rs = s.get(RuleSet, version)
        if rs is None:
            raise NotFound("Rule set not found")
        if rs.status != "DRAFT":
            raise Conflict("Only DRAFT rule sets can be activated", code="invalid_state")
        if ctx.settings.premium_maker_checker and rs.created_by == principal.user_id:  # BR-PRM-2
            record_audit(s, ctx, principal, "ruleset.activate", "rule_set", str(version), outcome="DENIED")
            s.commit()
            raise Forbidden("Maker-checker: a different admin must activate this rule set", code="maker_checker")
        for current in s.scalars(select(RuleSet).where(RuleSet.status == "ACTIVE")):
            current.status = "RETIRED"
        rs.status, rs.activated_by, rs.activated_at = "ACTIVE", principal.user_id, utcnow()
        emit_event(s, ctx, "premium.ruleset.activated", {"version": version, "activated_by": principal.user_id})
        record_audit(s, ctx, principal, "ruleset.activate", "rule_set", str(version))
        return _out(rs)
