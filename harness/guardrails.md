# Harness: Guardrails per Microservice

Every guardrail below is **executable** (a test, script, middleware or CI gate). Nothing relies only on reviewers remembering.

## 1. Guardians (prevent bad input, bad output and leaked secrets)

| Guardian | Where | Enforced by |
|---|---|---|
| Strict input schemas (`extra="forbid"`, patterns, ranges, lengths) | every `schemas.py` / request model | Pydantic; 422 tests in each service |
| Validation errors never echo input values | `insurance_common/errors.py` | `test_ac_auth_2`, `test_ac_cus_3`, `test_ac_pay_5` |
| Output whitelisting (response models; no hashes or internal fields) | every endpoint `response_model=` | `test_ac_auth_1`, contract tests |
| Business-rule eligibility (never price an ineligible risk) | premium `calculate()` | `test_ineligible_inputs_are_never_priced` |
| Raw card number rejection | payment `PaymentRequest` | `test_ac_pay_5` |
| Document structure guardian (fixed section ids) | document `store_document()` assertion | `test_ac_doc_2` |
| PII/secret redaction in logs | `insurance_common/logging.py` (`redact`) | JSON log formatter on all services |
| Body-size limit, security headers, request ids | gateway + service middleware | `test_ac_gw_6`, `test_ac_gw_7` |
| No secrets in code | `harness/check_secrets.py`, gitleaks, `.pre-commit-config.yaml` | CI `guardians` job |
| Container hardening | Dockerfiles (non-root uid 10001), Helm (read-only FS, drop ALL, seccomp) | Trivy scan in CI |

## 2. Verification (prove it works)

| Check | Command | Gate |
|---|---|---|
| Unit tests (pure domain logic, e.g. premium golden tests) | `pytest` per service | CI `service-tests` |
| Integration tests (API + DB + outbox + consumers, fakes for upstreams) | `pytest` per service | CI `service-tests`, coverage ≥ 80% |
| **Contract tests vs OpenAPI** – implementation must equal the committed spec | `tests/test_contract.py` + `scripts/export_openapi.py --check` | CI `guardians` + `service-tests` |
| Every non-public operation declares bearer security | `test_every_operation_declares_auth_or_is_public` | CI |
| **Event contracts** – every event produced end to end carries its required keys | `contracts/events.yaml` + `tests/e2e` | CI `e2e` |
| End-to-end (all 8 services in-process, real event flow) | `pytest tests/e2e` | CI `e2e` |
| Migrations apply, downgrade and match models on PostgreSQL | `alembic upgrade head && alembic check && alembic downgrade base` | CI `service-tests` |
| Black-box smoke through the gateway | `scripts/smoke_e2e.py` | CI `compose-smoke`, CD post-deploy |
| Lint and format | `ruff check . && ruff format --check .` (incl. bandit `S` rules) | CI `guardians` |
| Frontend lint, typecheck, unit tests, build | `npm run lint/typecheck/test/build` | CI `frontend` |
| Helm lint + Kubernetes schema validation | `helm lint`, `kubeconform` | CI `helm` |
| Architecture fitness (no cross-service imports or DB access, required harness files, audit present) | `harness/check_architecture.py` | CI `guardians` |

## 3. Governance (control who changes what, and keep a record)

| Control | Implementation |
|---|---|
| Audit logging | `record_audit()` in the same transaction as every state change → `audit_log` table per service; admin read API `GET /<prefix>/audit-log`; HTTP mutating requests and 401/403s logged by middleware (`audit.http`) |
| Role-based access | `require_roles()` on every route; RBAC matrix in `context/business-rules.md`; tested per service (`*_customers_cannot_*`, `*_admin_only*`) |
| Maker-checker | premium rule activation (BR-PRM-2) |
| Review checkpoints before merge | `.github/CODEOWNERS` (domain + security owners), PR template checklist, branch protection (`harness/governance.md`) |
| Spec approval before code | `docs/sdd-workflow.md`; spec/contract files owned by architects and product owners |
| Release checkpoints | CD: staging auto-deploy + smoke; production behind the GitHub `production` environment approval; `helm --atomic` rollback |
| Traceability | Business rule IDs (BR-…) → acceptance criteria (AC-…) → test names (`test_ac_…`) |


## AI guardrails (runtime, BR-AI-1..4) – `libs/insurance_common/insurance_common/guardrails.py`
| Guardrail | Where | What it does |
|---|---|---|
| Verified KYC documents | customer-service `/customers/me/kyc`, claims-service filing + admin approval | ID format + Aadhaar Verhoeff check, name/DOB must match the profile, only last 4 + HMAC hash stored, one ID per account, admin verifies; claims need VERIFIED KYC (BR-CUS-4..7, BR-CLM-10) |
| Prompt validation | `check_prompt` on /documents/ask, /documents/rag-context, claim descriptions and replies | normalise, length and "real words" checks, reject prompt injection (422 `prompt_injection`), redact Aadhaar/PAN/card numbers before storage and the model (BR-AI-1..2) |
| Record access | SQL ownership filter + `owned_hits` before every prompt; `get_claim`/`_get` | only public + own records reach the model; reads logged (`claim.view`, `document.view`, `customer.view`); denials audited as DENIED (BR-AI-3, BR-CLM-8) |
| LLM response validation | `check_output` + `validate_citations` on answers and the claim check | citations must exist; amounts, policy/claim numbers and ids must be in the sources; no promises of approval/payment; PII redacted; JSON schema + verdict enum for the claim check; failures fall back to source wording; flags returned as `guardrails` and audited (BR-AI-4) |
Add a guardrail by extending `guardrails.py` with a test in `services/document-service/tests/test_guardrails.py`; never call a model with raw user text.
