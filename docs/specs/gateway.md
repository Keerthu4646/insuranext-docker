# API Gateway – Specification

| | |
|---|---|
| Language / framework | Python 3.12, FastAPI, httpx (async) |
| State | none (rate-limit windows in Redis when `REDIS_URL` is set) |

## Responsibility
The single public entry point `/api/*`. Routes by the first path segment (`auth, customers, quotes,
policies, premium, payments, notifications, admin, documents`) and forwards the original path.

## Guardrails at the edge
- JWT verification (JWKS) for everything except `register/login/refresh/logout/jwks`. Bad tokens
  never reach a service.
- Per-IP rate limit (default 300/min) and a stricter login limit (10/min).
- 1 MB body limit, hop-by-hop header stripping, `X-Request-ID` generation and propagation,
  `X-Forwarded-*`.
- Security headers (HSTS, nosniff, frame deny, no-referrer); CORS allow-list.
- Internal endpoints (`/metrics`, `/health/*` of services) are not routable from outside.
- `/health/ready` aggregates upstream liveness.

## Acceptance criteria
- **AC-GW-1** Routes by first segment and preserves path and query.
- **AC-GW-2** Missing, foreign-tenant or expired tokens are rejected at the edge, and nothing reaches upstream.
- **AC-GW-3** Public auth routes need no token.
- **AC-GW-4** Unknown and internal routes return 404.
- **AC-GW-5** Login is rate-limited.
- **AC-GW-6** The request id is propagated, security headers are set, and the bearer token is forwarded.
- **AC-GW-7** Bodies over 1 MB are rejected with 413.
