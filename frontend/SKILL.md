---
name: insurance-frontend
description: Build or change the insurance platform web app (customer portal + back office) in TypeScript/React/Vite. Use for any task touching frontend/.
---

# Frontend – SKILL

## Load first
`docs/specs/frontend.md`, `context/domain-glossary.md` (use the customer-facing names: "In force", "Declined", product names), the OpenAPI specs of the services you call (`services/*/specs/openapi.yaml`).
Types in `src/api/types.ts` must mirror those specs – if a field is missing in the spec, ask; never invent an endpoint or field.

## Stack
| | |
|---|---|
| Language | TypeScript 5 (strict) |
| Framework | React 18 (function components + hooks), Vite 5 |
| Testing | Vitest (unit), Playwright for UI walkthroughs (optional, CI-ready) |
| Lint | ESLint 9 + typescript-eslint + react-hooks |
| Runtime | nginx-unprivileged serving `dist/`, `/api` proxied to the gateway |

## Folder structure
```
frontend/
├── src/
│   ├── api/client.ts     # fetch wrapper: token refresh, problem+json → ApiError, idempotency keys
│   ├── api/types.ts      # mirrors OpenAPI schemas (money = decimal string)
│   ├── components/       # Layout (role-aware rail), ui.tsx (Stamp, Field, ErrorNote, useLoad)
│   ├── pages/            # customer pages; pages/admin/* back-office pages
│   ├── lib/format.ts     # inr(), date(), explain() (+ format.test.ts)
│   └── styles.css        # design tokens + components (no CSS framework)
├── nginx.conf  Dockerfile  vite.config.ts  eslint.config.js  tsconfig.json
```

## Conventions
- All HTTP through `api()` – never call `fetch` directly; never put tokens in URLs or localStorage.
- Money is a string from the API; display with `inr()` only, never do premium arithmetic client-side.
- Show errors with `<ErrorNote>` (turns problem+json into one actionable sentence, incl. rule id).
- Status is shown with `<Stamp status=… />`; labels from `STATUS_LABELS` (customer language).
- Copy: sentence case, plain verbs, buttons say what happens ("Pay ₹…", "Apply for this policy").
- Accessibility: labels on every input (`<Field>`), visible focus, keyboard-operable rows, reduced motion respected.

## Commands
```bash
cd frontend
npm ci
npm run dev          # http://localhost:5173, proxies /api to GATEWAY_URL (default http://localhost:8080)
npm run lint && npm run typecheck && npm test
npm run build        # dist/
docker build -t insurance/frontend .
```
