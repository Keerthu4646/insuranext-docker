"""Rule-set schema, seed rule set v1 and the pure premium formula
(see context/premium-formulas.md – the authoritative definition)."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from insurance_common.errors import BusinessRuleViolation

Product = Literal["HEALTH", "MOTOR", "LIFE"]
Frequency = Literal["ANNUAL", "MONTHLY"]
TWO = Decimal("0.01")


def money(v: Decimal) -> Decimal:
    return v.quantize(TWO, rounding=ROUND_HALF_UP)


class AgeBand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    min_age: int = Field(ge=0, le=120)
    max_age: int = Field(ge=0, le=120)
    factor: Decimal = Field(gt=0, le=20)


class ProductRules(BaseModel):
    model_config = ConfigDict(extra="forbid")
    base_rate: Decimal = Field(gt=0, description="Per 1,000 sum insured per year")
    min_premium: Decimal = Field(ge=0)
    min_sum_insured: Decimal = Field(gt=0)
    max_sum_insured: Decimal = Field(gt=0)
    min_age: int = Field(ge=0)
    max_age: int = Field(le=120)
    min_term: int = Field(ge=1)
    max_term: int = Field(le=50)
    max_age_at_expiry: int | None = None
    age_bands: list[AgeBand] = Field(min_length=1)
    loadings: dict[str, Decimal] = Field(default_factory=dict)
    term_discounts: dict[str, Decimal] = Field(default_factory=dict)
    ncb_slab: dict[str, Decimal] | None = None
    older_vehicle_age_threshold: int | None = None

    @model_validator(mode="after")
    def _consistent(self) -> ProductRules:
        if self.min_sum_insured > self.max_sum_insured or self.min_age > self.max_age or self.min_term > self.max_term:
            raise ValueError("min must be <= max")
        bands = sorted(self.age_bands, key=lambda b: b.min_age)
        if bands[0].min_age > self.min_age or bands[-1].max_age < self.max_age:
            raise ValueError("age bands must cover the eligible age range")
        for a, b in zip(bands, bands[1:], strict=False):
            if b.min_age != a.max_age + 1:
                raise ValueError("age bands must be contiguous and non-overlapping")
        for k, v in {**self.loadings, **self.term_discounts, **(self.ncb_slab or {})}.items():
            if not (Decimal(0) <= v <= Decimal(5)):
                raise ValueError(f"percentage {k} out of range")
        return self


class RuleSetConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: Literal["INR"] = "INR"
    tax_rate: Decimal = Field(ge=0, le=1)
    monthly_loading: Decimal = Field(ge=0, le=1)
    max_total_discount: Decimal = Field(ge=0, le=1)
    products: dict[Product, ProductRules]


SEED_RULESET_V1: dict = {
    "currency": "INR",
    "tax_rate": "0.18",
    "monthly_loading": "0.05",
    "max_total_discount": "0.50",
    "products": {
        "HEALTH": {
            "base_rate": "15.00",
            "min_premium": "3000",
            "min_sum_insured": "100000",
            "max_sum_insured": "10000000",
            "min_age": 18,
            "max_age": 65,
            "min_term": 1,
            "max_term": 3,
            "age_bands": [
                {"min_age": 18, "max_age": 35, "factor": "1.0"},
                {"min_age": 36, "max_age": 45, "factor": "1.3"},
                {"min_age": 46, "max_age": 55, "factor": "1.8"},
                {"min_age": 56, "max_age": 65, "factor": "2.5"},
            ],
            "loadings": {"smoker": "0.50", "pre_existing_condition": "0.25"},
            "term_discounts": {"2": "0.05", "3": "0.10"},
        },
        "MOTOR": {
            "base_rate": "28.00",
            "min_premium": "2000",
            "min_sum_insured": "50000",
            "max_sum_insured": "5000000",
            "min_age": 18,
            "max_age": 75,
            "min_term": 1,
            "max_term": 3,
            "age_bands": [
                {"min_age": 18, "max_age": 25, "factor": "1.4"},
                {"min_age": 26, "max_age": 60, "factor": "1.0"},
                {"min_age": 61, "max_age": 75, "factor": "1.2"},
            ],
            "loadings": {"older_vehicle": "0.20"},
            "older_vehicle_age_threshold": 5,
            "term_discounts": {"2": "0.05", "3": "0.10"},
            "ncb_slab": {"0": "0", "1": "0.20", "2": "0.25", "3": "0.35", "4": "0.45", "5": "0.50"},
        },
        "LIFE": {
            "base_rate": "1.20",
            "min_premium": "2500",
            "min_sum_insured": "500000",
            "max_sum_insured": "50000000",
            "min_age": 18,
            "max_age": 60,
            "min_term": 5,
            "max_term": 40,
            "max_age_at_expiry": 75,
            "age_bands": [
                {"min_age": 18, "max_age": 30, "factor": "1.0"},
                {"min_age": 31, "max_age": 40, "factor": "1.5"},
                {"min_age": 41, "max_age": 50, "factor": "2.4"},
                {"min_age": 51, "max_age": 60, "factor": "4.0"},
            ],
            "loadings": {"smoker": "0.50", "hazardous_occupation": "0.40"},
        },
    },
}


# ----------------------------------------------------------------- calculation contract


class InsuredInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date_of_birth: date
    smoker: bool = False
    pre_existing_conditions: list[str] = Field(default_factory=list, max_length=20)
    hazardous_occupation: bool = False


class MotorInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vehicle_age_years: int = Field(ge=0, le=30)
    claim_free_years: int = Field(ge=0, le=50)


class CalculationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product: Product
    sum_insured: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    term_years: int = Field(ge=1, le=50)
    payment_frequency: Frequency = "ANNUAL"
    insured: InsuredInput
    motor: MotorInput | None = None

    @model_validator(mode="after")
    def _motor_required(self) -> CalculationRequest:
        if self.product == "MOTOR" and self.motor is None:
            raise ValueError("motor details are required for MOTOR")
        return self


class PremiumBreakdown(BaseModel):
    product: Product
    rule_set_version: int
    currency: str
    sum_insured: Decimal
    term_years: int
    age: int
    base_premium: Decimal
    age_factor: Decimal
    loadings: dict[str, Decimal]
    loading_pct: Decimal
    discounts: dict[str, Decimal]
    discount_pct: Decimal
    min_premium_applied: bool
    net_annual_premium: Decimal
    tax_rate: Decimal
    tax_amount: Decimal
    gross_annual_premium: Decimal
    payment_frequency: Frequency
    installments_per_year: int
    installment_amount: Decimal


def age_on(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def calculate(cfg: RuleSetConfig, version: int, req: CalculationRequest, today: date) -> PremiumBreakdown:
    rules = cfg.products.get(req.product)
    if rules is None:
        raise BusinessRuleViolation(f"Product {req.product} not offered", rule="BR-PRM-4")
    age = age_on(req.insured.date_of_birth, today)
    # Eligibility (BR-PRM-4) – never price an ineligible risk.
    if not rules.min_age <= age <= rules.max_age:
        raise BusinessRuleViolation(f"Age {age} outside eligible range {rules.min_age}-{rules.max_age}", rule="BR-PRM-4", code="ineligible_age")
    if not rules.min_sum_insured <= req.sum_insured <= rules.max_sum_insured:
        raise BusinessRuleViolation(f"Sum insured outside {rules.min_sum_insured}-{rules.max_sum_insured}", rule="BR-PRM-4", code="ineligible_sum_insured")
    if not rules.min_term <= req.term_years <= rules.max_term:
        raise BusinessRuleViolation(f"Term outside {rules.min_term}-{rules.max_term} years", rule="BR-PRM-4", code="ineligible_term")
    if rules.max_age_at_expiry and age + req.term_years > rules.max_age_at_expiry:
        raise BusinessRuleViolation(f"Age at expiry exceeds {rules.max_age_at_expiry}", rule="BR-PRM-4", code="ineligible_term")

    base = req.sum_insured / Decimal(1000) * rules.base_rate
    age_factor = next(b.factor for b in rules.age_bands if b.min_age <= age <= b.max_age)

    loadings: dict[str, Decimal] = {}
    L = rules.loadings
    if req.insured.smoker and "smoker" in L:
        loadings["smoker"] = L["smoker"]
    if req.insured.pre_existing_conditions and "pre_existing_condition" in L:
        loadings["pre_existing_condition"] = L["pre_existing_condition"]
    if req.insured.hazardous_occupation and "hazardous_occupation" in L:
        loadings["hazardous_occupation"] = L["hazardous_occupation"]
    if req.motor and rules.older_vehicle_age_threshold is not None and req.motor.vehicle_age_years > rules.older_vehicle_age_threshold and "older_vehicle" in L:
        loadings["older_vehicle"] = L["older_vehicle"]
    loading_pct = sum(loadings.values(), Decimal(0))

    discounts: dict[str, Decimal] = {}
    if rules.ncb_slab and req.motor:
        slab_key = str(min(req.motor.claim_free_years, max(int(k) for k in rules.ncb_slab)))
        if rules.ncb_slab.get(slab_key, Decimal(0)) > 0:
            discounts["no_claim_bonus"] = rules.ncb_slab[slab_key]
    if str(req.term_years) in rules.term_discounts:
        discounts["multi_year_term"] = rules.term_discounts[str(req.term_years)]
    discount_pct = min(sum(discounts.values(), Decimal(0)), cfg.max_total_discount)

    raw_net = base * age_factor * (1 + loading_pct) * (1 - discount_pct)
    min_applied = raw_net < rules.min_premium
    net = money(max(raw_net, rules.min_premium))
    tax = money(net * cfg.tax_rate)
    gross = money(net + tax)
    if req.payment_frequency == "MONTHLY":
        per_year, installment = 12, money(gross * (1 + cfg.monthly_loading) / 12)
    else:
        per_year, installment = 1, gross

    return PremiumBreakdown(
        product=req.product,
        rule_set_version=version,
        currency=cfg.currency,
        sum_insured=req.sum_insured,
        term_years=req.term_years,
        age=age,
        base_premium=money(base),
        age_factor=age_factor,
        loadings=loadings,
        loading_pct=loading_pct,
        discounts=discounts,
        discount_pct=discount_pct,
        min_premium_applied=min_applied,
        net_annual_premium=net,
        tax_rate=cfg.tax_rate,
        tax_amount=tax,
        gross_annual_premium=gross,
        payment_frequency=req.payment_frequency,
        installments_per_year=per_year,
        installment_amount=installment,
    )
