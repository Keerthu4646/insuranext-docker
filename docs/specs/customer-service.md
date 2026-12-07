# Customer Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2 |
| Database | `customer_db` |
| OpenAPI | `services/customer-service/specs/openapi.yaml` |
| Rules | BR-CUS-1..2 |

## Responsibility
Owns customer profiles (PII) and KYC status. `customer_id` equals the auth `user_id`, so no ID
mapping is needed anywhere.

## Architecture & security
- Customers only reach their own profile through `/customers/me`; there is no ID-based path for customers.
- Staff can search and read profiles; only admins can verify KYC.
- Minimised PII: only the last 4 characters of the national ID are accepted and stored.
- Profile changes are published as `customer.created` / `customer.updated`, so other services keep
  contact read models instead of calling this service synchronously.

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/customers/audit-log` | List audit entries (admin) | Bearer JWT |
| GET | `/customers/me` | Get my profile | Bearer JWT |
| PUT | `/customers/me` | Update my profile | Bearer JWT |
| POST | `/customers/me` | Create my profile | Bearer JWT |
| GET | `/customers` | Search customers (staff) | Bearer JWT |
| GET | `/customers/{customer_id}` | Get customer (staff) | Bearer JWT |
| POST | `/customers/me/kyc` | Apply for KYC with one government ID (customer) | Bearer JWT |
| POST | `/customers/{customer_id}/kyc/verify` | Verify a submitted KYC application (admin) | Bearer JWT |
| POST | `/customers/{customer_id}/kyc/reject` | Reject a submitted KYC application with a reason (admin) | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **customers**: `id` (PK), `email`, `full_name`, `date_of_birth`, `phone`, `address_line1`, `address_line2`, `city`, `state`, `postal_code`, `country`, `national_id_last4`, `kyc_status`, `kyc_id_type`, `kyc_id_last4`, `kyc_id_hash`, `kyc_submitted_at`, `kyc_rejection_reason`, `kyc_verified_by`, `kyc_verified_at`, `created_at`, `updated_at`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Produces `customer.created`, `customer.updated`. Consumes none.

## Acceptance criteria
- **AC-CUS-1** A customer can create and read their profile. The email comes from the token, and `customer.created` is emitted.
- **AC-CUS-2** Only one profile per customer (409 on second create).
- **AC-CUS-3** Validation: E.164 phone, age 18+, national ID limited to 4 characters, and rejected input is not echoed.
- **AC-CUS-4** Customers cannot read other profiles or list customers.
- **AC-CUS-5** Staff can search; only admins can verify KYC; actions are audited.
- **AC-CUS-6** Profile updates emit `customer.updated`.
- **AC-CUS-7** KYC application guardrails: wrong format or Aadhaar check digit, name/date-of-birth mismatch and missing consent are refused; the full ID number is never returned; failed attempts are audited without the number; an admin can verify only a SUBMITTED application and must give a reason to reject; a rejected customer can apply again (BR-CUS-4..7).
- **AC-CUS-8** The same ID cannot be linked to two accounts (`kyc_id_in_use`).
- **AC-CUS-9** Staff reads of a customer record are logged as `customer.view`.
