# Frontend – Specification

| | |
|---|---|
| Language / framework | TypeScript 5, React 18, Vite 5, Vitest, ESLint |
| Served by | nginx-unprivileged (static) – `/api` proxied to the gateway (same origin) |

## Responsibility
One app with role-aware navigation.
- **Customer:** profile, quote with a transparent premium breakdown, apply, policies with stamped
  status, pay (UPI / card token), documents with natural-language search, messages.
- **Underwriter / admin:** review queue with detail, notes and decisions; reports.
- **Admin only:** premium rule versions (copy to draft → another admin activates), notification
  templates and broadcast, staff accounts.

## Security
Access token in memory only; refresh token in `sessionStorage` (cleared when the tab closes); silent
refresh on 401; logout revokes the refresh token. Strict CSP in nginx, no `eval`, no tokens in URLs.
A fresh `Idempotency-Key` per payment attempt.

## Acceptance criteria
- **AC-FE-1** Problem+json errors are shown as one actionable sentence (with the rule id when present).
- **AC-FE-2** Money shows Indian digit grouping (₹10,00,000.00).
- **AC-FE-3** Navigation shows only what the user's roles allow.
- **AC-FE-4** `npm run lint`, `typecheck`, `test` and `build` pass in CI.
