# Claims Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2 |
| Database | `claims_db` |
| OpenAPI | `services/claims-service/specs/openapi.yaml` |
| Rules | BR-CLM-1..10, BR-AI-1..2 |

## Responsibility
Customers file claims on their active policies and follow them to a decision. Underwriters review,
ask for information and recommend; **an admin makes the final decision**. On every new claim,
document-service runs an AI claim check (RAG over the customer's own policy documents with Azure AI
Foundry `gpt-5-nano`) and the advisory result is shown to staff.

```
customer files ─> SUBMITTED ─(AI check)─> IN_REVIEW ─(underwriter recommends)─> IN_REVIEW ─(admin decides)─> APPROVED | REJECTED
                     └─(staff asks)─> INFO_REQUESTED ─(customer replies)─> IN_REVIEW          customer may withdraw while open
```

## Architecture & security
- **KYC gate (BR-CLM-10):** filing requires the customer's KYC to be VERIFIED (customer-service `GET /customers/me`
  with the customer's token). Approval re-checks it (`GET /customers/{id}` with the admin's token), so a revoked
  or rejected KYC blocks the payout.
- **Prompt validation (BR-AI-1..2):** descriptions and replies are checked with `insurance_common.guardrails.check_prompt`
  before they are stored: injection attempts are rejected, Aadhaar/PAN/card numbers are redacted. The AI only
  ever sees the redacted text.
- **Record access (BR-CLM-8):** customers reach only their own claims (404 otherwise); every read is audited as
  `claim.view`, denied attempts as `claim.access_denied` (in a separate transaction so they survive the 404).
- **Policy facts** (status, period, sum insured, product) come from policy-service, never from the client.
- **Separation of duties:** `/decide` is admin-only; underwriters can only `/recommend` and `/request-info`.
- **Optimistic locking:** staff actions send `version` (= `row_version`); a stale version gets 409.
- **Customer view** hides checks, AI assessment, recommendations and internal timeline entries.

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/claims/audit-log` | List audit entries (admin) | Bearer JWT |
| POST | `/claims` | File a claim on one of your active policies | Bearer JWT |
| GET | `/claims` | List claims (own for customers, all for staff) | Bearer JWT |
| GET | `/claims/stats` | Claim volumes and amounts (staff) | Bearer JWT |
| GET | `/claims/{claim_id}` | Get a claim with its timeline | Bearer JWT |
| POST | `/claims/{claim_id}/respond` | Reply to an information request (customer) | Bearer JWT |
| POST | `/claims/{claim_id}/withdraw` | Withdraw an open claim (customer) | Bearer JWT |
| POST | `/claims/{claim_id}/request-info` | Ask the customer for more information (underwriter/admin) | Bearer JWT |
| POST | `/claims/{claim_id}/recommend` | Recommend approve or reject (underwriter/admin); admin makes the final decision | Bearer JWT |
| POST | `/claims/{claim_id}/decide` | Final decision: approve or reject the claim (admin only) | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **claims**: `id` (PK), `claim_number`, `customer_id`, `policy_id`, `policy_number`, `product`, `insured_name`, `sum_insured`, `claim_type`, `incident_date`, `description`, `amount_claimed`, `currency`, `status`, `checks`, `ai_assessment`, `info_request`, `recommendation`, `recommended_amount`, `recommendation_note`, `recommended_by`, `approved_amount`, `decision_reason`, `decided_by`, `decided_at`, `created_at`, `updated_at`, `row_version`
- **claim_events**: `id` (PK), `claim_id`, `at`, `actor_id`, `actor_role`, `action`, `note`, `internal`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
| Direction | Event | Notes |
|---|---|---|
| produced | `claim.submitted` | redacted description; consumed by document-service (AI check) and notification-service |
| produced | `claim.info_requested`, `claim.withdrawn`, `claim.approved`, `claim.rejected` | notifications; approved/rejected also create a decision letter |
| consumed | `claim.assessed` | AI assessment incl. `guardrails` flags, stored for staff (advisory) |

## Acceptance criteria
- **AC-CLM-1** A customer files a claim; policy facts are copied from policy-service; `claim.submitted` is emitted.
- **AC-CLM-2** Inactive policy, wrong claim type, incident outside the cover period or amount above the sum insured are rejected (422 with rule).
- **AC-CLM-3** A customer cannot claim on another customer's policy (404).
- **AC-CLM-4** Warnings (premium, waiting period, late notification, duplicate) are recorded for staff.
- **AC-CLM-5** Customers list only their own claims; staff see all.
- **AC-CLM-6** Staff request information; the customer replies; the claim returns to review.
- **AC-CLM-7** An underwriter recommends but cannot decide (403).
- **AC-CLM-8** The admin's final approval uses the recommended amount unless overridden.
- **AC-CLM-9** The admin rejects; amounts above the claim or sum insured are refused.
- **AC-CLM-10** A stale `version` is rejected with 409.
- **AC-CLM-11** The customer withdraws an open claim; decided claims cannot be withdrawn.
- **AC-CLM-12** The AI assessment is stored for staff and hidden from the customer.
- **AC-CLM-13** Filing requires VERIFIED KYC; PENDING, SUBMITTED, REJECTED and missing profiles get a specific message.
- **AC-CLM-14** An admin cannot approve when the customer's KYC is no longer verified; rejecting is still possible.
- **AC-CLM-15** Prompt-injection text in a description or reply is rejected (`prompt_injection`).
- **AC-CLM-16** Aadhaar and PAN numbers in a description are redacted before storage and before the event.
- **AC-CLM-17** Claim reads are logged; another customer's attempt is audited as DENIED and answered with 404.
