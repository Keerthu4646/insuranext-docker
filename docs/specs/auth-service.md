# Auth / Identity Service – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, SQLAlchemy 2, PyJWT (RS256), bcrypt |
| Database | `auth_db` (PostgreSQL) |
| OpenAPI | `services/auth-service/specs/openapi.yaml` |
| Rules | BR-AUTH-1..5, BR-GOV-1..2 |

## Responsibility
Owns identities, credentials and roles. Issues RS256 access tokens and rotating refresh tokens, and
publishes the public signing keys (JWKS). This is the only component that ever sees a password or
the private signing key.

## Architecture & security
- bcrypt (cost 12) password hashes. Unknown emails are checked against a dummy hash, so response
  timing doesn't reveal which accounts exist.
- Access token claims: `sub, email, roles, tenant, typ=access, iss, aud, iat, exp, jti`; lifetime 15 min.
- Refresh token: 48 random bytes, stored as SHA-256, 7-day lifetime, single use. Reuse revokes all of
  the user's tokens (theft detection).
- Lockout: 5 consecutive failures → 15 min lock (BR-AUTH-3). The gateway also rate-limits `/auth/login` per IP.
- The signing key comes from `JWT_PRIVATE_KEY` (secret store) in staging and prod. In dev it is
  generated once and persisted to a volume. `kid` supports rotation: publish the new key in JWKS
  before signing with it.
- Self-registration can only create `customer`. Staff accounts are created by an admin (BR-AUTH-1),
  and the first admin is bootstrapped from env (BR-AUTH-5).

## API
<!-- BEGIN:api -->
| Method | Path | Summary | Auth |
|---|---|---|---|
| GET | `/auth/audit-log` | List audit entries (admin) | Bearer JWT |
| GET | `/auth/.well-known/jwks.json` | Public signing keys (JWKS) | public |
| POST | `/auth/register` | Self-register a customer | public |
| POST | `/auth/login` | Exchange credentials for tokens | public |
| POST | `/auth/refresh` | Rotate refresh token | public |
| POST | `/auth/logout` | Revoke refresh token | public |
| GET | `/auth/me` | Current user | Bearer JWT |
| POST | `/auth/users` | Create staff or customer user (admin) | Bearer JWT |
| GET | `/auth/users` | List users (admin) | Bearer JWT |
| PATCH | `/auth/users/{user_id}` | Update user status/roles (admin) | Bearer JWT |
<!-- END:api -->

## Data model
<!-- BEGIN:data -->
- **users**: `id` (PK), `email`, `password_hash`, `roles`, `is_active`, `failed_attempts`, `locked_until`, `created_at`, `last_login_at`
- **refresh_tokens**: `id` (PK), `user_id`, `token_hash`, `expires_at`, `revoked_at`, `created_at`
- *Platform tables in every service DB:* `outbox_events`, `processed_events`, `audit_log`
<!-- END:data -->

## Events
Produces `user.registered`. Consumes none.

## Acceptance criteria
- **AC-AUTH-1** Registering creates a `customer` user, emits `user.registered`, and never returns the password or hash.
- **AC-AUTH-2** Weak passwords are rejected with 422, and the password is not echoed back.
- **AC-AUTH-3** Duplicate email (case-insensitive) → 409.
- **AC-AUTH-4** Login returns an RS256 token that verifies against the published JWKS with the correct roles, tenant and `typ`.
- **AC-AUTH-5** Five failed logins lock the account (`account_locked`).
- **AC-AUTH-6** An unknown email returns the same error as a wrong password.
- **AC-AUTH-7** Refresh rotates the token, and reusing an old token revokes the whole family.
- **AC-AUTH-8** Logout revokes the refresh token.
- **AC-AUTH-9** Only admins can create staff users.
- **AC-AUTH-10** Registration cannot set roles (extra fields rejected).
- **AC-AUTH-11** An admin can disable a user, the disabled user can't log in, and the change is audited.

## Configuration
`JWT_PRIVATE_KEY`, `JWT_KID`, `ACCESS_TOKEN_TTL_SECONDS`, `REFRESH_TOKEN_TTL_DAYS`, `MAX_FAILED_LOGINS`,
`LOCKOUT_MINUTES`, `BOOTSTRAP_ADMIN_EMAIL`, `BOOTSTRAP_ADMIN_PASSWORD`, `BCRYPT_ROUNDS`, plus common settings.
