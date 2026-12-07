---
name: claims-service
description: Build, change or test the Claims microservice of the insurance platform (Python/FastAPI, database claims_db). Use for any task touching services/claims-service.
---

# Claims service – SKILL

## Load this context first (context engineering)
1. `context/domain-glossary.md`, `context/business-rules.md` (BR-CLM-1..10, BR-AI-1..4, BR-CUS-4..7), `context/event-catalog.md`, `contracts/events.yaml`, `context/tenant-context.yaml`
2. `docs/specs/claims-service.md` (responsibility, security, acceptance criteria) and `services/claims-service/specs/openapi.yaml`
3. `harness/guardrails.md`
If a term, rule, field or event you need is not in these files: **stop and ask** – record it in `context/open-questions.md`. Do not guess.

## Stack
| | |
|---|---|
| Language | Python 3.12 (typed) |
| Framework | FastAPI, Pydantic 2, SQLAlchemy 2 (sync sessions), Alembic |
| Shared library | `libs/insurance_common` (security, events/outbox, audit, errors, **guardrails**, app factory) |
| Database | PostgreSQL `claims_db` (owned exclusively by this service); SQLite in-memory in tests |
| Sync dependencies | policy-service (GET /policies/{id}), customer-service (GET /customers/me, GET /customers/{id} – KYC status) |
| Events produced | claim.submitted, claim.info_requested, claim.withdrawn, claim.approved, claim.rejected |
| Events consumed | claim.assessed (AI claim check from document-service) |

## Folder structure
```
services/claims-service/
├── app/
│   ├── main.py        # create_app() factory – wiring only
│   ├── config.py      # Settings: POLICY_SERVICE_URL, CUSTOMER_SERVICE_URL, CLAIMS_REQUIRE_KYC, check thresholds
│   ├── models.py      # Claim, ClaimEvent (timeline) + INFRA
│   ├── schemas.py     # request/response models, CLAIM_TYPES per product
│   ├── domain.py      # policy checks, KYC gate, state machine, assessment handler
│   └── api.py         # thin routers, audit
├── migrations/  specs/openapi.yaml  tests/
├── Dockerfile  alembic.ini  pyproject.toml  requirements.txt
```

## Service-specific rules
- **Only an admin decides** (`/decide` route requires ROLE_ADMIN); never add a code path that sets APPROVED/REJECTED elsewhere (BR-CLM-5).
- **KYC gate** at filing and again at approval (BR-CLM-10); never cache the KYC status.
- **Every piece of customer free text** goes through `check_prompt` before storage – the AI reads it later (BR-AI-1..2).
- **Record access:** use `domain.get_claim(s, p, id, ctx)` – it enforces ownership, returns 404 and audits denials (BR-CLM-8).
- The AI assessment is advisory and staff-only; customers' `ClaimOut` hides it (BR-CLM-7/8).
- Amounts: `Decimal`; never above the amount claimed or the sum insured (BR-CLM-6).

## Commands
```bash
cd services/claims-service
pip install -e ../../libs/insurance_common -r requirements.txt pytest pytest-cov
pytest -q --cov=app --cov-fail-under=80
ruff check . && ruff format --check .
DATABASE_URL=postgresql+psycopg://… alembic upgrade head
uvicorn app.main:create_app --factory --reload --port 8000
python ../../scripts/export_openapi.py        # regenerate spec AFTER spec approval
```

## Definition of done
Spec approved → code → tests for every new AC → `test_contract.py` green → migration if models changed → `harness/check_architecture.py` and `check_secrets.py` pass → PR checklist complete.
