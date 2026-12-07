# Policy Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2 (optimistic locking) |
| Database | `policy_db` |
| OpenAPI | `services/policy-service/specs/openapi.yaml` |
| Rules | BR-POL-1..9 |

## Responsibility
Owns quotes and the policy lifecycle. It is the **single writer** of policy state.

```
            purchase               approve                first payment
  Quote ──────────────► PENDING_REVIEW ───────► APPROVED ───────────────► ACTIVE
                              │  reject                │                      │ admin cancel
                              ▼                        ▼ customer/admin       ▼
                          REJECTED                 CANCELLED              CANCELLED
```

## Architecture & security
- Quote: calls customer-service (profile required, optional KYC gate) and premium-service, both with
  the customer's token. The full breakdown and rule-set version are frozen on the quote.
- Purchase checks quote ownership, status and validity, and the start-date window. The quote becomes
  CONVERTED in the same transaction.
- Decisions are made by underwriter/admin only (called by admin-service with the staff member's
  token). REJECT requires a reason.
- Activation happens **only** via the `payment.completed` event: assigns the policy number, start/end
  dates and `paid_until`. Later installments advance `paid_until`. Payments for non-payable policies
  are audited as `payment_unapplied`.
- Optimistic locking (`row_version`) turns concurrent decision/cancel races into 409.
- Customers get 404 for policies and quotes they don't own.
- Every transition is written to `policy_status_history` and `audit_log`.

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/policies/audit-log` | List audit entries (admin) | Bearer JWT |
| GET | `/quotes` | List my quotes | Bearer JWT |
| POST | `/quotes` | Request a priced quote | Bearer JWT |
| GET | `/quotes/{quote_id}` | Get a quote | Bearer JWT |
| POST | `/policies` | Buy a policy from a quote | Bearer JWT |
| GET | `/policies` | List policies (own for customers, all for staff) | Bearer JWT |
| GET | `/policies/{policy_id}` | Get a policy | Bearer JWT |
| GET | `/policies/{policy_id}/history` | Policy status history | Bearer JWT |
| POST | `/policies/{policy_id}/decision` | Approve or reject (underwriter/admin) | Bearer JWT |
| POST | `/policies/{policy_id}/cancel` | Cancel a policy | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **quotes**: `id` (PK), `customer_id`, `product`, `sum_insured`, `term_years`, `payment_frequency`, `insured`, `motor`, `premium_breakdown`, `rule_set_version`, `calculation_id`, `installment_amount`, `gross_annual_premium`, `currency`, `status`, `valid_until`, `created_at`
- **policies**: `id` (PK), `customer_id`, `quote_id`, `product`, `status`, `sum_insured`, `term_years`, `payment_frequency`, `installment_amount`, `gross_annual_premium`, `currency`, `insured`, `motor`, `premium_breakdown`, `rule_set_version`, `requested_start_date`, `start_date`, `end_date`, `paid_until`, `policy_number`, `decision_by`, `decision_reason`, `decided_at`, `activated_at`, `cancelled_reason`, `created_at`, `updated_at`, `row_version`
- **policy_status_history**: `id` (PK), `policy_id`, `from_status`, `to_status`, `actor_id`, `reason`, `at`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Produces `quote.created`, `policy.submitted`, `policy.approved`, `policy.rejected`, `policy.activated`,
`policy.cancelled`. Consumes `payment.completed`.

## Acceptance criteria
- **AC-POL-1** A quote requires a customer profile (422, BR-POL-1).
- **AC-POL-2** Quotes are priced by premium-service, with the user token propagated; valid 30 days; emits `quote.created`.
- **AC-POL-3** Ineligibility from premium-service is passed through with its rule id.
- **AC-POL-4** MOTOR quotes require vehicle details.
- **AC-POL-5** Purchase creates PENDING_REVIEW, converts the quote, can't be repeated, and emits `policy.submitted`.
- **AC-POL-6** Start date must be within [today, today + 60].
- **AC-POL-7** Expired quotes can't be purchased.
- **AC-POL-8** Customers can't see other customers' quotes or policies.
- **AC-POL-9** Only staff decide; rejection needs a reason; only PENDING_REVIEW can be decided; the event carries reviewer and reason.
- **AC-POL-10** First payment activates the policy with policy number, dates and paid-until; history is recorded.
- **AC-POL-11** Monthly installments advance `paid_until`.
- **AC-POL-12** Duplicate payment events are ignored (idempotent).
- **AC-POL-13** Cancellation rules by role and status.
- **AC-POL-14** Staff can list and filter all policies.
- Configurable: KYC gate (Q3) and straight-through auto-approval (Q7) are tested.
