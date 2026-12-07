# Payment Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2 |
| Database | `payment_db` |
| OpenAPI | `services/payment-service/specs/openapi.yaml` |
| Rules | BR-PAY-1..5 |

## Responsibility
Charges policy installments through a `PaymentProvider` adapter (mock sandbox included; real gateway
pending Q4), records payments and processes admin refunds.

## Architecture & security
- **PCI-DSS scope minimisation:** only provider tokens (`tok_…`) or UPI VPAs are accepted. Anything
  resembling a card number (12–19 digits) is rejected, and methods are stored masked.
- **Amount integrity:** the amount and eligibility always come from policy-service (forwarded
  customer token), never from the client.
- **Idempotency:** the `Idempotency-Key` header is mandatory and unique per customer. A replay with
  the same body returns the original (200); a different body → 409.
- **Over-payment guard:** this service counts its own succeeded payments against
  `term_years × installments_per_year`, so it doesn't depend on eventual consistency.
- Declined charges are stored as FAILED and emitted as `payment.failed`.
- Refunds are admin-only, apply only to SUCCEEDED payments, and are audited.

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/payments/audit-log` | List audit entries (admin) | Bearer JWT |
| POST | `/payments` | Pay the next installment of a policy | Bearer JWT |
| GET | `/payments` | List payments (own for customers, all for staff) | Bearer JWT |
| GET | `/payments/{payment_id}` | Get a payment | Bearer JWT |
| POST | `/payments/{payment_id}/refund` | Refund a payment (admin) | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **payments**: `id` (PK), `policy_id`, `customer_id`, `amount`, `currency`, `method`, `method_masked`, `status`, `provider`, `provider_ref`, `failure_reason`, `idempotency_key`, `request_hash`, `created_at`, `paid_at`, `refunded_at`, `refunded_by`, `refund_reason`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Produces `payment.completed`, `payment.failed`, `payment.refunded`. Consumes none.

## Acceptance criteria
- **AC-PAY-1** The amount comes from the policy, clients can't send one, and a successful charge emits `payment.completed`.
- **AC-PAY-2** Idempotency: replay returns the same payment; a different body is 409; the header is mandatory.
- **AC-PAY-3** Only APPROVED/ACTIVE policies are payable.
- **AC-PAY-4** Fully paid policies are rejected.
- **AC-PAY-5** Raw card numbers are rejected and not echoed.
- **AC-PAY-6** Declines are recorded as FAILED with `payment.failed`.
- **AC-PAY-7** Customers can't pay for or view other customers' payments.
- **AC-PAY-8** Refunds are admin-only, apply to SUCCEEDED payments only, and are audited with an event.
