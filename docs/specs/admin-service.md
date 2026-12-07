# Admin (Back-office) Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2 |
| Database | `admin_db` |
| OpenAPI | `services/admin-service/specs/openapi.yaml` |

## Responsibility
The back office for "view incoming policies, decide, report": the underwriting review queue
(assignment, notes, decisions) and reporting read models. Premium configuration and notification
management are owned by their own services and used through the same gateway.

## Architecture & security
- The review queue is built from `policy.submitted`, including risk flags (the premium loadings) and
  a full policy snapshot.
- Decisions are **delegated** to policy-service with the reviewer's own token: policy-service stays
  the single writer and re-checks RBAC for the real actor. Conflicts (409) and validation errors are
  passed through.
- Reports come from `policy_facts` and `payment_facts`, which are fed by events. The OLTP services
  are never queried for reporting.
- Staff only (`underwriter`, `admin`). Every assignment, note and decision is audited.

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/admin/audit-log` | List audit entries (admin) | Bearer JWT |
| GET | `/admin/reviews` | Incoming policies / review queue | Bearer JWT |
| GET | `/admin/reviews/{policy_id}` | Review detail with notes | Bearer JWT |
| POST | `/admin/reviews/{policy_id}/assign` | Assign reviewer (defaults to self) | Bearer JWT |
| POST | `/admin/reviews/{policy_id}/notes` | Add review note | Bearer JWT |
| POST | `/admin/reviews/{policy_id}/decision` | Approve / reject via policy-service | Bearer JWT |
| GET | `/admin/reports/summary` | Portfolio & operations summary | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **payment_facts**: `payment_id` (PK), `policy_id`, `amount`, `status`, `updated_at`
- **policy_facts**: `policy_id` (PK), `product`, `status`, `sum_insured`, `gross_annual_premium`, `submitted_at`, `decided_at`
- **review_notes**: `id` (PK), `policy_id`, `author_id`, `note`, `created_at`
- **review_tasks**: `policy_id` (PK), `customer_id`, `product`, `insured_name`, `sum_insured`, `gross_annual_premium`, `risk_flags`, `status`, `assigned_to`, `decided_by`, `decision_reason`, `decided_at`, `submitted_at`, `snapshot`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Consumes `policy.submitted/approved/rejected/activated/cancelled`, `payment.completed/failed/refunded`.
Produces none (decisions are emitted by policy-service).

## Acceptance criteria
- **AC-ADM-1** Submitted policies appear in the queue with risk flags and the insured's name.
- **AC-ADM-2** Customers have no access to reviews or reports.
- **AC-ADM-3** A decision is sent to policy-service with the staff token, and the task leaves the queue.
- **AC-ADM-4** Rejection requires a reason.
- **AC-ADM-5** A conflict from policy-service is surfaced as 409.
- **AC-ADM-6** Assignment (defaults to self) and notes work, and the detail view shows notes and the snapshot.
- **AC-ADM-7** The summary report shows status/product counts, premium in force, collected and failed payments, and approval rate.
