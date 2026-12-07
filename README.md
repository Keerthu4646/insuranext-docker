# InsuraNext Platform

A microservices insurance application. Customers get quotes, buy policies and pay premiums.
Underwriters and admins review applications, manage premium rules and send notifications. Every
generated document is structured, versioned and retrievable as a **RAG source**.

- **Backend:** 8 Python 3.12 / FastAPI microservices, one PostgreSQL database each, Redis Streams events
  (transactional outbox), plus a Python API gateway
- **Frontend:** TypeScript / React / Vite (customer portal + back office)
- **Built with:** spec-driven development, context engineering and harness engineering

## Read in this order
| Deliverable | Where |
|---|---|
| 1. Service breakdown + architecture diagrams | [`docs/architecture.md`](docs/architecture.md) |
| 2. Specs per service (architecture, security, API, data model, acceptance criteria) | [`docs/specs/`](docs/specs), OpenAPI in `services/*/specs/openapi.yaml` |
| 2. SKILL.md per service (language, framework, conventions, structure, test/build) | `services/*/SKILL.md`, `frontend/SKILL.md` |
| Context engineering (domain, rules, formulas, events, tenant, open questions) | [`context/`](context), [`AGENTS.md`](AGENTS.md), [`contracts/events.yaml`](contracts/events.yaml) |
| 3. Harness: guardians, verification, governance | [`harness/`](harness), [`docs/sdd-workflow.md`](docs/sdd-workflow.md), `.github/` |
| 4. Code, tests, deployment | `services/`, `libs/`, `frontend/`, `tests/e2e/`, `docker-compose.yml`, `deploy/helm/`, `.github/workflows/` |

## Services
| Service | Path prefix (via gateway `/api`) | Database |
|---|---|---|
| auth-service | `/auth` | auth_db |
| customer-service | `/customers` | customer_db |
| premium-service | `/premium` | premium_db |
| policy-service | `/quotes`, `/policies` | policy_db |
| payment-service | `/payments` | payment_db |
| notification-service | `/notifications` | notification_db |
| admin-service | `/admin` | admin_db |
| document-service | `/documents` | document_db |

## Run it

**Docker Compose** (recommended)
```bash
cp config/env/.env.dev.example .env        # edit the passwords
docker compose up -d --build --wait
open http://localhost:3000                  # sign in as BOOTSTRAP_ADMIN_EMAIL, or register a customer
python scripts/smoke_e2e.py                 # black-box journey through the gateway
```

**Without Docker** (local PostgreSQL 16 + Redis 7)
```bash
make install
# create databases auth_db … document_db owned by user insurance/insurance, then:
make run-local                              # gateway on :8080
cd frontend && npm run dev                  # UI on :5173
```

**RAG on Azure (Blob Storage + AI Foundry):** see [`docs/azure-rag-setup.md`](docs/azure-rag-setup.md).

**Claims + AI guardrails:** customers file claims (verified KYC required), underwriters recommend, an **admin makes the final decision**; the AI claim check and *Ask InsuraNext* use Azure AI Foundry `gpt-5-nano` with prompt validation, record-access checks and LLM response validation, see [`harness/guardrails.md`](harness/guardrails.md) (BR-AI-1..4).

**Deploy to Azure (Container Apps + AI Foundry):** `.\scripts\windows\deploy-azure.ps1`, see [`docs/azure-deploy.md`](docs/azure-deploy.md).

**Windows (PowerShell):** see [`docs/windows-guide.md`](docs/windows-guide.md). Scripts are in `scripts\windows\`.

**Kubernetes:** see [`deploy/helm/insurance-platform/README.md`](deploy/helm/insurance-platform/README.md).

## Verify
```bash
make verify     # ruff, secret scan, architecture checks, OpenAPI drift, all service tests, e2e, frontend
```

## Demo data
- Admin: from `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD`.
- Underwriter: create one in the back office under **Staff accounts**.
- Mock payments: any UPI ID (e.g. `name@okbank`) or card token (`tok_visa_4242`) succeeds. `…@fail` or `tok_fail…` is declined.
- Premium rules: seed rule set v1 (illustrative; see `context/open-questions.md`). Changing it needs two admins (maker-checker).
