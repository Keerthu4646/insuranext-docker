# Notification Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2 |
| Database | `notification_db` |
| OpenAPI | `services/notification-service/specs/openapi.yaml` |
| Rules | BR-NOT-1..3 |

## Responsibility
Turns lifecycle events into customer messages (IN_APP inbox, EMAIL, SMS) using admin-editable
templates. Admins can also message all or selected customers.

## Architecture & security
- Fully event-driven: keeps its own `contacts` read model from `customer.*` events, with no
  synchronous dependency on customer-service.
- Templates use `$variable` placeholders rendered with `safe_substitute`, so unknown placeholders
  stay as-is and never raise (BR-NOT-2).
- Channel adapters: console (default) and SMTP (Q5). A missing contact marks the channel SKIPPED, a
  provider failure marks it FAILED; neither blocks the consumer.
- Recipient addresses are masked in logs. Broadcasts are admin-only and audited (BR-NOT-3).
- Delivery is at-least-once: a crash after sending but before commit can resend. Consumers dedupe
  on `event_id`.

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/notifications/audit-log` | List audit entries (admin) | Bearer JWT |
| GET | `/notifications/me` | My in-app inbox | Bearer JWT |
| POST | `/notifications/me/{notification_id}/read` | Mark as read | Bearer JWT |
| GET | `/notifications` | All notifications (admin) | Bearer JWT |
| POST | `/notifications/send` | Send / broadcast a notification (admin) | Bearer JWT |
| GET | `/notifications/templates` | List templates (admin) | Bearer JWT |
| PUT | `/notifications/templates/{key}` | Create or update a template (admin) | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **contacts**: `customer_id` (PK), `email`, `phone`, `full_name`, `updated_at`
- **notifications**: `id` (PK), `customer_id`, `channel`, `template_key`, `subject`, `body`, `status`, `status_detail`, `event_id`, `sent_by`, `created_at`, `read_at`
- **templates**: `key` (PK), `subject`, `body`, `sms_body`, `channels`, `is_active`, `updated_by`, `updated_at`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Consumes `customer.created/updated`, `policy.submitted/approved/rejected/activated/cancelled`,
`payment.completed/failed/refunded`, `document.generated`. Produces none.

## Acceptance criteria
- **AC-NOT-1** A lifecycle event creates an IN_APP message and an EMAIL (and SMS where the template says so), personalised from the contact read model.
- **AC-NOT-2** With no contact on file, EMAIL is SKIPPED and IN_APP is still delivered.
- **AC-NOT-3** Unknown template placeholders don't fail rendering.
- **AC-NOT-4** Broadcasts are admin-only, reach every customer, and are audited with the recipient count.
- **AC-NOT-5** Customers can only mark their own messages as read; an unread filter is available.
- **AC-NOT-6** A duplicate event produces one message.
