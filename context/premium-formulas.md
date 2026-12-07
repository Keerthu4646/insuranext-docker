# Premium Formulas (authoritative)

> Values below are the **seed rule set v1**. They are illustrative, not actuarially certified —
> see `open-questions.md` Q1. All numbers are stored in the premium service's rule set and can be
> changed by admins through a new rule-set version (maker-checker). Code MUST read values from
> the active rule set, never hard-code them.

## Inputs
`product`, `sum_insured` (INR), `term_years`, `payment_frequency` (`ANNUAL`|`MONTHLY`),
`insured.date_of_birth` → `age` (completed years on calculation date, tz Asia/Kolkata),
`insured.smoker`, `insured.pre_existing_conditions` (HEALTH), `vehicle_age_years` (MOTOR),
`claim_free_years` (MOTOR), `hazardous_occupation` (LIFE).

## Formula
```
base            = sum_insured / 1000 × base_rate[product]
age_factor      = age_bands[product] lookup (inclusive bounds)
loading_pct     = Σ applicable loadings
discount_pct    = min( ncb_pct + term_discount_pct , max_total_discount )
net_annual      = max( base × age_factor × (1 + loading_pct) × (1 − discount_pct) , min_premium[product] )
gst             = net_annual × tax_rate
gross_annual    = net_annual + gst
installment     = gross_annual                                   if ANNUAL
                = gross_annual × (1 + monthly_loading) / 12      if MONTHLY
```
Rounding: `Decimal`, `ROUND_HALF_UP`, 2 decimal places, applied to `net_annual`, `gst`,
`gross_annual`, `installment` only (intermediates are unrounded).

## Seed rule set v1

| Parameter | HEALTH | MOTOR | LIFE |
|---|---|---|---|
| base_rate (per 1,000 SI / yr) | 15.00 | 28.00 | 1.20 |
| min_premium (INR / yr) | 3,000 | 2,000 | 2,500 |
| SI min – max (INR) | 1,00,000 – 1,00,00,000 | 50,000 – 50,00,000 | 5,00,000 – 5,00,00,000 |
| eligible age | 18–65 | 18–75 (owner) | 18–60 |
| term_years | 1–3 | 1–3 | 5–40 (age + term ≤ 75) |

**Age bands**
- HEALTH: 18–35 → 1.0, 36–45 → 1.3, 46–55 → 1.8, 56–65 → 2.5
- MOTOR: 18–25 → 1.4, 26–60 → 1.0, 61–75 → 1.2
- LIFE: 18–30 → 1.0, 31–40 → 1.5, 41–50 → 2.4, 51–60 → 4.0

**Loadings** (additive)
- `smoker` +50% (HEALTH, LIFE)
- `pre_existing_condition` +25% (HEALTH, if `pre_existing_conditions` non-empty)
- `older_vehicle` +20% (MOTOR, if `vehicle_age_years` > 5)
- `hazardous_occupation` +40% (LIFE)

**Discounts**
- MOTOR NCB slab by claim-free years: 0→0%, 1→20%, 2→25%, 3→35%, 4→45%, 5+→50%
- Multi-year term (HEALTH, MOTOR only): 2 yrs → 5%, 3 yrs → 10%
- `max_total_discount` = 50%

**Tax & frequency**: `tax_rate` = 18% (GST), `monthly_loading` = 5%.

## Worked example (golden test `test_golden_health_example`)
HEALTH, SI 5,00,000, age 40, smoker, no PEC, term 1, ANNUAL:
base = 500 × 15 = 7,500 → × 1.3 = 9,750 → × 1.5 = 14,625.00 net → GST 2,632.50 → gross **17,257.50**.
