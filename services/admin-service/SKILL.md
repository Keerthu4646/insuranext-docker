---
name: admin-service
description: Build, change or test the Admin (Back office) microservice of the insurance platform (Python/FastAPI, database admin_db). Use for any task touching services/admin-service.
---

# Admin (Back office) service – SKILL

## Load this context first (context engineering)
1. `context/domain-glossary.md`, `context/business-rules.md` (RBAC matrix, BR-POL-5), `context/event-catalog.md`, `contracts/events.yaml`, `context/tenant-context.yaml`
2. `docs/specs/admin-service.md` (responsibility, security, acceptance criteria) and `services/admin-service/specs/openapi.yaml`
3. `harness/guardrails.md`
If a term, formula, rule, field or event you need is not in these files: **stop and ask** – record it in `context/open-questions.md`. Do not guess.

## Stack
| | |
|---|---|
| Language | Python 3.12 (typed; `from __future__ import annotations` where useful) |
| Framework | FastAPI, Pydantic 2, SQLAlchemy 2 (sync sessions), Alembic |
| Shared library | `libs/insurance_common` (security, events/outbox, audit, errors, app factory) – cross-cutting only |
| Database | PostgreSQL `admin_db` (owned exclusively by this service); SQLite in-memory in tests |
| Extra deps | — |
| Sync dependencies | policy-service (POST /policies/{id}/decision) |
| Events produced | — |
| Events consumed | policy.*, payment.* |

## Folder structure
```
services/admin-service/
├── app/
│   ├── main.py        # create_app() factory – wiring only
│   ├── config.py      # Settings(ServiceSettings) – env vars only
│   ├── models.py      # SQLAlchemy models + INFRA = infra_models(Base)
│   ├── schemas.py     # Pydantic request/response models (extra="forbid" on inputs)   [if present]
│   ├── api.py         # FastAPI routers – thin; call domain functions
│   └── handlers.py (read models), api.py (reviews + reports)
├── migrations/        # Alembic (env.py reads DATABASE_URL)
├── specs/openapi.yaml # COMMITTED CONTRACT – generated, reviewed, drift-tested
├── tests/             # conftest.py, test_*.py (AC-… names), test_contract.py
├── Dockerfile  alembic.ini  pyproject.toml  requirements.txt
```

## Conventions
- Endpoints: `def` (sync) handlers, `with ctx.db.session() as s:` per request; return Pydantic models, never ORM objects or dicts of ORM fields.
- AuthZ on every route: `Depends(require_roles(...))` or `Depends(get_principal)`. Ownership checks return **404** for non-owners.
- State change ⇒ in the **same transaction**: domain change + `emit_event(s, ctx, "<type>", payload)` + `record_audit(s, ctx, principal, "<action>", ...)`.
- Errors: raise `NotFound / Conflict / Forbidden / BusinessRuleViolation(rule="BR-…")` – rendered as problem+json. Never return error dicts.
- Money: `Decimal`, `Numeric(14,2)` columns, decimal strings in JSON. Dates: `date`; timestamps UTC-aware (`utcnow()`, `aware()`).
- Event handlers: `def handler(env, session, ctx)`; registered in `HANDLERS`; must be idempotent and must not call other services synchronously.
- Settings come only from environment variables (`Settings(ServiceSettings)`); no secrets, URLs with credentials or keys in code.
- Naming: snake_case modules/functions, PascalCase models; test names start with `test_ac_<svc>_<n>_` for acceptance criteria.

## Service-specific rules
- Admin-service never changes policy state itself – it delegates decisions to policy-service with the staff token.
- Reports read ONLY local read models (`policy_facts`, `payment_facts`); never query other services for reporting.
- All endpoints are staff-only (`require_roles(*STAFF_ROLES)`).

## Commands
```bash
cd services/admin-service
pip install -e ../../libs/insurance_common -r requirements.txt pytest pytest-cov   # install
pytest -q --cov=app --cov-fail-under=80                                         # unit + integration + contract tests
ruff check . && ruff format --check .                                           # lint (config: /ruff.toml)
DATABASE_URL=postgresql+psycopg://… alembic upgrade head                        # migrate
DATABASE_URL=postgresql+psycopg://… alembic revision --autogenerate -m "<msg>"  # new migration (review it!)
uvicorn app.main:create_app --factory --reload --port 8000                      # run locally
docker build -f services/admin-service/Dockerfile -t insurance/admin-service . # build image (from repo root)
python ../../scripts/export_openapi.py                                          # regenerate spec AFTER spec approval
```

## Definition of done
Spec approved → code → tests for every new AC → `test_contract.py` green (spec regenerated deliberately) → migration added if models changed → `harness/check_architecture.py` and `check_secrets.py` pass → PR checklist complete.
