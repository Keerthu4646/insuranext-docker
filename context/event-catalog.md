# Event Catalog (authoritative)

Transport: Redis Streams, stream `insurance.events`, one consumer group per service.
Publishing: **transactional outbox** (event row committed in the same DB transaction as the state change, relayed by a background worker). Consumers are **idempotent** (processed `event_id`s stored in `processed_events`).

Envelope (all events):
```json
{ "event_id": "uuid", "event_type": "policy.approved", "event_version": 1,
  "occurred_at": "ISO-8601 UTC", "producer": "policy-service",
  "correlation_id": "request id", "tenant": "insuranext", "payload": { } }
```

| Event | Producer | Payload (key fields) | Consumers |
|---|---|---|---|
| `user.registered` | auth | user_id, email, roles | – (audit) |
| `customer.created` / `customer.updated` | customer | customer_id, email, full_name, phone | notification (contact read-model) |
| `premium.ruleset.activated` | premium | version, activated_by | – (audit) |
| `quote.created` | policy | quote snapshot | document (QUOTE doc) |
| `policy.submitted` | policy | policy snapshot | admin (review queue, report), notification *notify* |
| `policy.approved` | policy | policy snapshot, reviewer_id | admin (report), document (NOTICE), notification *notify* |
| `policy.rejected` | policy | policy snapshot, reviewer_id, reason | admin, document (NOTICE), notification *notify* |
| `policy.activated` | policy | policy snapshot | admin, document (POLICY_SCHEDULE), notification *notify* |
| `policy.cancelled` | policy | policy snapshot | admin, notification *notify* |
| `payment.completed` | payment | payment snapshot | policy (activate / paid_until), admin, document (RECEIPT), notification *notify* |
| `payment.failed` | payment | payment snapshot | admin, notification *notify* |
| `payment.refunded` | payment | payment snapshot | admin, notification *notify* |
| `document.generated` | document | document_id, doc_type, customer_id, policy_id, title | notification (IN_APP only) |

Policy snapshot = `id, customer_id, quote_id, product, status, sum_insured, term_years, payment_frequency, installment_amount, gross_annual_premium, currency, insured, requested_start_date, start_date, end_date, policy_number, paid_until, rule_set_version, premium_breakdown, decision_reason`.

Payment snapshot = `id, policy_id, customer_id, amount, currency, method, method_masked, status, provider_ref, failure_reason, created_at, paid_at, refunded_at, refund_reason`.

Quote snapshot = `QuoteOut` schema of policy-service (`id, customer_id, product, sum_insured, term_years, payment_frequency, insured, motor, premium_breakdown, rule_set_version, installment_amount, gross_annual_premium, currency, status, valid_until, created_at`).

Versioning: additive changes keep `event_version`; breaking changes bump it and producers publish both versions for one release.
