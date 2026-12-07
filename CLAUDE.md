# Agent instructions (context engineering entrypoint)

You are working on a **microservices** insurance platform. It is one system, not separate apps. Before generating anything:

## 1. Load context in this order
1. `context/domain-glossary.md`: use these terms exactly.
2. `context/business-rules.md`: rule IDs (BR-…) you must cite in code, errors and tests.
3. `context/premium-formulas.md`: the only allowed pricing logic.
4. `context/event-catalog.md` + `contracts/events.yaml`: event names and payloads.
5. `context/tenant-context.yaml`: tenant, currency, tax, timezone.
6. `context/open-questions.md`: known gaps and the assumption currently implemented.
7. The **SKILL.md** of the service you are changing (`services/<svc>/SKILL.md`, `services/gateway/SKILL.md`, `frontend/SKILL.md`).
8. The service spec `docs/specs/<svc>.md` and its `specs/openapi.yaml`.

## 2. Hard rules
- **Never guess.** If a term, rule, formula, field, event or endpoint is not defined above, stop and ask the user. Add the question to `context/open-questions.md`.
- Spec first: no endpoint, field or event without an approved spec change (`docs/sdd-workflow.md`).
- Stay inside one service's folder per change unless the spec says otherwise. Share only via `libs/insurance_common` (cross-cutting code only) and APIs/events.
- Every state change: domain change + `emit_event` + `record_audit` in one transaction.
- No secrets, credentials or real personal data in code, tests or fixtures.
- Run `make verify` before proposing a change.

## 3. Model routing (suggested)
| Task | Model |
|---|---|
| Architecture, specs, security review, cross-service design | Claude Opus 5.5 |
| Code generation from approved specs, tests, refactoring | Claude Sonnet 5.5 |
| Lightweight work: notification templates, document wording drafts, docs, changelogs | Claude Haiku 5.5 |
