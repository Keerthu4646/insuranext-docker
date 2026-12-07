# Premium Calculation Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2, `decimal` |
| Database | `premium_db` |
| OpenAPI | `services/premium-service/specs/openapi.yaml` |
| Rules | BR-PRM-1..4; formula in `context/premium-formulas.md` |

## Responsibility
Owns versioned premium rule sets and calculates premiums deterministically. Every calculation is
stored with its inputs, outputs and rule-set version, so any price can be reproduced later.

## Architecture & security
- `calculate()` is a pure function of (rule set, request, date). All parameters come from the ACTIVE
  rule set; none are hard-coded.
- Rule sets are validated on write: contiguous age bands covering the eligible range, min ≤ max, and
  percentages in range.
- Lifecycle: `DRAFT → ACTIVE → RETIRED`. ACTIVE and RETIRED versions are immutable. Activation uses
  maker-checker (a different admin must activate) and is audited, including denied attempts.
- Ineligible risks return 422 with `rule: BR-PRM-4`, never a price.
- Any authenticated user can calculate (the policy service forwards the customer's token). Only
  admins can manage rule sets.

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/premium/audit-log` | List audit entries (admin) | Bearer JWT |
| POST | `/premium/calculate` | Calculate premium with the active rule set | Bearer JWT |
| GET | `/premium/products` | Eligibility limits from the active rule set | Bearer JWT |
| GET | `/premium/rule-sets` | List rule sets (admin) | Bearer JWT |
| POST | `/premium/rule-sets` | Create DRAFT rule set (admin) | Bearer JWT |
| GET | `/premium/rule-sets/active` | Active rule set | Bearer JWT |
| GET | `/premium/rule-sets/{version}` | Get rule set (admin) | Bearer JWT |
| PUT | `/premium/rule-sets/{version}` | Update DRAFT rule set (admin) | Bearer JWT |
| POST | `/premium/rule-sets/{version}/activate` | Activate DRAFT rule set (admin, maker-checker) | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **premium_calculations**: `id` (PK), `rule_set_version`, `requested_by`, `request`, `result`, `created_at`
- **rule_sets**: `version` (PK), `status`, `config`, `notes`, `created_by`, `created_at`, `activated_by`, `activated_at`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Produces `premium.ruleset.activated`. Consumes none.

## Acceptance criteria
- **AC-PRM-1** Calculation returns a full breakdown with the rule-set version and currency, and is persisted.
- **AC-PRM-2** Unauthenticated calls are rejected (401).
- **AC-PRM-3** Ineligible input returns 422 with the business-rule reference.
- **AC-PRM-4** Customers cannot list or create rule sets.
- **AC-PRM-5** Maker-checker: the creator cannot activate; another admin can. The previous version is retired, new calculations use the new version, and both actions (including the denial) are audited.
- **AC-PRM-6** ACTIVE rule sets cannot be modified (409).
- **AC-PRM-7** Invalid rule-set configuration is rejected (422).
- **Golden tests:** worked example in `premium-formulas.md` (₹17,257.50), monthly loading, motor NCB + older-vehicle loading + term discount, discount cap, minimum premium, age boundaries.
