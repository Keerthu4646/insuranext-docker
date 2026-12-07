---
name: api-gateway
description: Change routing, edge authentication, rate limiting or headers of the insurance platform API gateway (Python/FastAPI + httpx). Use for any task touching services/gateway.
---

# API Gateway – SKILL

## Load first
`docs/specs/gateway.md`, `docs/architecture.md` §5 (security), `harness/guardrails.md`.

## Stack
Python 3.12, FastAPI, httpx `AsyncClient` (streaming-free proxy), `insurance_common.security.TokenVerifier` (JWKS), optional Redis for shared rate-limit windows. No database.

## Folder structure
```
services/gateway/
├── app/
│   ├── main.py       # create_app(): proxy route /api/{path}, health, edge guardrails
│   ├── config.py     # Settings: ROUTES map, JWKS URL, limits, CORS
│   └── ratelimit.py  # fixed-window limiter (memory / Redis)
├── tests/test_gateway.py
└── Dockerfile  pyproject.toml
```

## Conventions & rules
- Routing is data (`ROUTES` env JSON: first path segment → base URL). Adding a service = add a route + update `docs/specs/gateway.md`.
- Public routes are an explicit allow-list (`PUBLIC`). Everything else requires a valid token **at the edge**; services verify again.
- Never route `/metrics` or `/health/*` of services publicly. Never log bodies or Authorization headers.
- Keep the gateway free of business logic – no response shaping, no aggregation of domain data.

## Commands
```bash
cd services/gateway
pip install -e ../../libs/insurance_common pytest
pytest -q
uvicorn app.main:create_app --factory --port 8080
docker build -f services/gateway/Dockerfile -t insurance/gateway .
```
