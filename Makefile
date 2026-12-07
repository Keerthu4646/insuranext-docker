SERVICES := auth customer premium policy payment notification admin document claims
PY ?= python3

.PHONY: install lint test e2e harness verify spec spec-check docs up down smoke run-local stop-local frontend

install:            ## install shared lib + test tooling (use a virtualenv)
	$(PY) -m pip install -e libs/insurance_common bcrypt pytest pytest-cov ruff pyyaml httpx
	cd frontend && npm ci

lint:
	ruff check . && ruff format --check .

test:               ## all service test suites (unit + integration + contract)
	@for s in $(SERVICES); do echo "== $$s-service"; (cd services/$$s-service && $(PY) -m pytest -q -p no:logging) || exit 1; done
	cd services/gateway && $(PY) -m pytest -q -p no:logging

e2e:                ## all services in one process + event contract validation
	$(PY) -m pytest -q -p no:logging tests/e2e

harness:            ## guardians + fitness functions
	$(PY) harness/check_secrets.py
	$(PY) harness/check_architecture.py
	$(PY) scripts/export_openapi.py --check

frontend:
	cd frontend && npm run lint && npm run typecheck && npm test && npm run build

verify: lint harness test e2e frontend   ## everything CI runs (except images/helm)

spec:               ## regenerate OpenAPI contracts + spec tables (ONLY after spec approval)
	$(PY) scripts/export_openapi.py
	$(PY) scripts/gen_spec_tables.py

up:
	test -f .env || cp config/env/.env.dev.example .env
	docker compose up -d --build --wait

down:
	docker compose down

smoke:
	$(PY) scripts/smoke_e2e.py --base-url http://localhost:8080

run-local:          ## no Docker: local Postgres + Redis + uvicorn processes
	bash scripts/run_local.sh

stop-local:
	bash scripts/stop_local.sh
