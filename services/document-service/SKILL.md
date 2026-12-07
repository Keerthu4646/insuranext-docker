---
name: document-service
description: Build, change or test the Document / RAG microservice of the insurance platform (Python/FastAPI, database document_db). Use for any task touching services/document-service.
---

# Document / RAG service – SKILL

## Load this context first (context engineering)
1. `context/domain-glossary.md`, `context/business-rules.md` (BR-DOC-1..11), `context/event-catalog.md`, `contracts/events.yaml`, `context/tenant-context.yaml`
2. `docs/specs/document-service.md` (responsibility, security, acceptance criteria) and `services/document-service/specs/openapi.yaml`
3. `harness/guardrails.md`
If a term, formula, rule, field or event you need is not in these files: **stop and ask** – record it in `context/open-questions.md`. Do not guess.

## Stack
| | |
|---|---|
| Language | Python 3.12 (typed; `from __future__ import annotations` where useful) |
| Framework | FastAPI, Pydantic 2, SQLAlchemy 2 (sync sessions), Alembic |
| Shared library | `libs/insurance_common` (security, events/outbox, audit, errors, app factory) – cross-cutting only |
| Database | PostgreSQL `document_db` (owned exclusively by this service); SQLite in-memory in tests |
| Extra deps | openai (Azure AI Foundry v1 endpoint), azure-storage-blob, azure-identity |
| Sync dependencies | — |
| Events produced | document.generated |
| Events consumed | quote.created, policy.submitted|approved|rejected|activated, payment.completed |

## Folder structure
```
services/document-service/
├── app/
│   ├── main.py        # create_app() factory – wiring only
│   ├── config.py      # Settings(ServiceSettings) – env vars only
│   ├── models.py      # SQLAlchemy models + INFRA = infra_models(Base)
│   ├── schemas.py     # Pydantic request/response models (extra="forbid" on inputs)   [if present]
│   ├── api.py         # FastAPI routers – thin; call domain functions
│   └── doc_templates.py (TEMPLATE_VERSION, SECTION_IDS, templates), domain.py (store/index/search), embedding.py (Embedder)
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
- Documents are generated ONLY from events via templates – no endpoint may create or edit document content (BR-DOC-1).
- Section ids per type are fixed in `SECTION_IDS`; changing wording or structure requires bumping `TEMPLATE_VERSION` and updating the spec (BR-DOC-2).
- Ownership filters belong in the SQL query, never as a post-filter (BR-DOC-3). Every hit returns a citation (BR-DOC-4).
- Azure: storage adapter in `storage.py` (Blob), models in `llm.py` / `embedding.py` via the OpenAI SDK against the Foundry **v1** endpoint (`/openai/v1/`, no api-version). Never call Azure SDKs from `api.py` or `domain.py` directly.
- Summaries (`app/summary.py`) use only the document's own sections, keep only cited points and fall back to extractive (BR-DOC-10). PDFs (`app/pdf.py`, fpdf2 core fonts: Latin-1 only, map typography with `latin1()`) are rendered on request (BR-DOC-11).
- External calls in ingestion must degrade gracefully (BR-DOC-8): never raise out of an event handler because Blob or embeddings failed.
- The prompt lives in `assistant.py` (`SYSTEM_PROMPT`). Changing it is a spec change: update `docs/specs/document-service.md` and the tests in `tests/test_rag_pipeline.py`.
- Tests never call Azure: use `FakeBlobStore` / `FakeChat` (conftest) and `httpx.MockTransport` for request-shape tests.
- Template wording is product/legal content: take it from approved product terms – never invent coverage, exclusions or limits.

## Commands
```bash
cd services/document-service
pip install -e ../../libs/insurance_common -r requirements.txt pytest pytest-cov   # install
pytest -q --cov=app --cov-fail-under=80                                         # unit + integration + contract tests
ruff check . && ruff format --check .                                           # lint (config: /ruff.toml)
DATABASE_URL=postgresql+psycopg://… alembic upgrade head                        # migrate
DATABASE_URL=postgresql+psycopg://… alembic revision --autogenerate -m "<msg>"  # new migration (review it!)
uvicorn app.main:create_app --factory --reload --port 8000                      # run locally
docker build -f services/document-service/Dockerfile -t insurance/document-service . # build image (from repo root)
python ../../scripts/export_openapi.py                                          # regenerate spec AFTER spec approval
```

## Definition of done
Spec approved → code → tests for every new AC → `test_contract.py` green (spec regenerated deliberately) → migration added if models changed → `harness/check_architecture.py` and `check_secrets.py` pass → PR checklist complete.
