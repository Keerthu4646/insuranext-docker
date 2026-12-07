"""Unit tests for the pure premium formula (context/premium-formulas.md)."""

from datetime import date
from decimal import Decimal

import pytest

from app.rules import SEED_RULESET_V1, CalculationRequest, RuleSetConfig, age_on, calculate
from insurance_common.errors import BusinessRuleViolation

CFG = RuleSetConfig.model_validate(SEED_RULESET_V1)
TODAY = date(2026, 12, 1)


def req(**kw):
    base = {"product": "HEALTH", "sum_insured": "500000", "term_years": 1, "payment_frequency": "ANNUAL", "insured": {"date_of_birth": "1986-06-15"}}
    base.update(kw)
    return CalculationRequest.model_validate(base)


def test_golden_health_example():
    r = calculate(CFG, 1, req(insured={"date_of_birth": "1986-06-15", "smoker": True}), TODAY)
    assert r.age == 40
    assert r.base_premium == Decimal("7500.00")
    assert r.age_factor == Decimal("1.3")
    assert r.net_annual_premium == Decimal("14625.00")
    assert r.tax_amount == Decimal("2632.50")
    assert r.gross_annual_premium == Decimal("17257.50")
    assert r.installment_amount == Decimal("17257.50")
    assert r.loadings == {"smoker": Decimal("0.50")}


def test_monthly_installment_has_loading():
    r = calculate(CFG, 1, req(payment_frequency="MONTHLY"), TODAY)
    # net 9750, gross 11505, monthly = 11505 * 1.05 / 12 = 1006.6875 -> 1006.69
    assert r.gross_annual_premium == Decimal("11505.00")
    assert r.installments_per_year == 12
    assert r.installment_amount == Decimal("1006.69")


def test_motor_ncb_older_vehicle_and_term_discount():
    r = calculate(
        CFG,
        1,
        req(product="MOTOR", sum_insured="800000", term_years=2, insured={"date_of_birth": "1990-01-01"}, motor={"vehicle_age_years": 7, "claim_free_years": 3}),
        TODAY,
    )
    # base 800*28=22400, age 36 ->1.0, +20% older vehicle, discount 35%+5%=40%
    assert r.loadings == {"older_vehicle": Decimal("0.20")}
    assert r.discount_pct == Decimal("0.40")
    assert r.net_annual_premium == Decimal("16128.00")


def test_discount_is_capped():
    r = calculate(
        CFG,
        1,
        req(product="MOTOR", sum_insured="800000", term_years=3, insured={"date_of_birth": "1990-01-01"}, motor={"vehicle_age_years": 1, "claim_free_years": 9}),
        TODAY,
    )
    assert r.discount_pct == Decimal("0.50")  # 50% NCB + 10% term capped at 50%


def test_min_premium_applies():
    r = calculate(CFG, 1, req(product="LIFE", sum_insured="500000", term_years=10, insured={"date_of_birth": "2000-01-01"}), TODAY)
    assert r.min_premium_applied is True
    assert r.net_annual_premium == Decimal("2500.00")


@pytest.mark.parametrize(
    "override,code",
    [
        ({"insured": {"date_of_birth": "1950-01-01"}}, "ineligible_age"),
        ({"insured": {"date_of_birth": "2015-01-01"}}, "ineligible_age"),
        ({"sum_insured": "50000"}, "ineligible_sum_insured"),
        ({"term_years": 5}, "ineligible_term"),
        ({"product": "LIFE", "term_years": 30, "insured": {"date_of_birth": "1970-01-01"}}, "ineligible_term"),
    ],
)
def test_ineligible_inputs_are_never_priced(override, code):
    with pytest.raises(BusinessRuleViolation) as e:
        calculate(CFG, 1, req(**override), TODAY)
    assert e.value.code == code and e.value.rule == "BR-PRM-4"


def test_age_boundary_birthday():
    assert age_on(date(1986, 12, 1), TODAY) == 40
    assert age_on(date(1986, 12, 2), TODAY) == 39


def test_motor_requires_motor_details():
    with pytest.raises(ValueError):
        req(product="MOTOR")


def test_invalid_rule_set_rejected():
    bad = {**SEED_RULESET_V1, "products": {"HEALTH": {**SEED_RULESET_V1["products"]["HEALTH"], "age_bands": [{"min_age": 18, "max_age": 30, "factor": "1"}]}}}
    with pytest.raises(ValueError):
        RuleSetConfig.model_validate(bad)
