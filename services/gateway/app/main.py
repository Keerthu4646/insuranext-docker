"""API Gateway: single entry point (/api/*). Edge authentication, rate limiting, routing,
request ids, CORS and security headers. Downstream services re-verify tokens (defense in depth).
Run: uvicorn app.main:create_app --factory"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from insurance_common.context import actor_var, request_id_var
from insurance_common.errors import AppError, problem
from insurance_common.logging import configure_logging
from insurance_common.security import TokenVerifier

from .config import Settings
from .ratelimit import RateLimiter

log = logging.getLogger("gateway")

PUBLIC = {
    ("POST", "/auth/register"),
    ("POST", "/auth/login"),
    ("POST", "/auth/refresh"),
    ("POST", "/auth/logout"),
    ("GET", "/auth/.well-known/jwks.json"),
}
HOP_BY_HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding", "upgrade", "host", "content-length"}
BLOCKED_SUFFIXES = ("/metrics", "/health/live", "/health/ready")


def create_app(settings: Settings | None = None, transport: httpx.AsyncBaseTransport | None = None, verifier: TokenVerifier | None = None) -> FastAPI:
    settings = settings or Settings()
    configure_logging(settings.service_name, settings.log_level)
    verifier = verifier or TokenVerifier(
        issuer=settings.jwt_issuer, audience=settings.jwt_audience, tenant=settings.tenant_id, public_key_pem=settings.jwt_public_key, jwks_url=settings.auth_jwks_url
    )
    limiter = RateLimiter(settings.redis_url)
    state: dict[str, Any] = {}

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        state["client"] = httpx.AsyncClient(transport=transport, timeout=settings.upstream_timeout_seconds, follow_redirects=False)
        yield
        await state["client"].aclose()

    app = FastAPI(title="Insurance API Gateway", version="1.0.0", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
    )

    @app.get("/health/live")
    async def live() -> dict:
        return {"status": "ok", "service": settings.service_name}

    @app.get("/health/ready")
    async def ready() -> JSONResponse:
        client: httpx.AsyncClient = state["client"]

        async def check(name: str, base: str) -> tuple[str, str]:
            try:
                r = await client.get(f"{base}/health/live", timeout=2)
                return name, "ok" if r.status_code == 200 else "fail"
            except Exception:
                return name, "fail"

        upstreams = sorted(set(settings.routes.values()))
        results = dict(await asyncio.gather(*(check(f"{httpx.URL(b).host}:{httpx.URL(b).port or 80}", b) for b in upstreams)))
        ok = all(v == "ok" for v in results.values())
        return JSONResponse({"status": "ok" if ok else "degraded", "upstreams": results}, status_code=200 if ok else 503)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    async def proxy(path: str, request: Request) -> Response:
        rid = request.headers.get("x-request-id", "")[:64] or str(uuid.uuid4())
        request_id_var.set(rid)
        actor_var.set("anonymous")
        start = time.perf_counter()
        resp = await _proxy(path, request, rid)
        resp.headers.update(
            {
                "X-Request-ID": rid,
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Referrer-Policy": "no-referrer",
                "Strict-Transport-Security": "max-age=31536000; includeSubDomains",
            }
        )
        log.info(
            "proxy",
            extra={
                "data": {
                    "method": request.method,
                    "path": f"/{path}",
                    "status": resp.status_code,
                    "ms": round((time.perf_counter() - start) * 1000, 1),
                    "actor": actor_var.get(),
                }
            },
        )
        return resp

    async def _proxy(path: str, request: Request, rid: str) -> Response:
        upstream_path = "/" + path
        segment = path.split("/", 1)[0]
        base = settings.routes.get(segment)
        if base is None or upstream_path.endswith(BLOCKED_SUFFIXES):
            return problem(404, "Not Found", "No such route", "route_not_found")
        client_ip = request.headers.get("x-forwarded-for", "").split(",")[0].strip() or (request.client.host if request.client else "unknown")
        is_login = upstream_path == "/auth/login"
        if not limiter.allow(f"ip:{client_ip}", settings.rate_limit_per_minute) or (
            is_login and not limiter.allow(f"login:{client_ip}", settings.login_rate_limit_per_minute)
        ):
            return problem(429, "Too Many Requests", "Rate limit exceeded", "rate_limited")
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > settings.max_body_bytes:
            return problem(413, "Payload Too Large", "Request body too large", "payload_too_large")
        if (request.method, upstream_path) not in PUBLIC:
            auth = request.headers.get("authorization", "")
            if not auth.lower().startswith("bearer "):
                return problem(401, "Unauthorized", "Missing bearer token", "unauthorized")
            try:
                principal = await asyncio.to_thread(verifier.verify, auth[7:])
                actor_var.set(principal.user_id)
            except AppError as e:
                return problem(e.status_code, e.title, e.detail, e.code)
        headers = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP | {"x-request-id", "x-forwarded-for", "x-forwarded-proto"}}
        headers.update({"X-Request-ID": rid, "X-Forwarded-For": client_ip, "X-Forwarded-Proto": request.url.scheme})
        body = await request.body()
        if len(body) > settings.max_body_bytes:
            return problem(413, "Payload Too Large", "Request body too large", "payload_too_large")
        try:
            r = await state["client"].request(request.method, f"{base}{upstream_path}", params=request.query_params, headers=headers, content=body)
        except httpx.TimeoutException:
            return problem(504, "Gateway Timeout", f"{segment} timed out", "upstream_timeout")
        except httpx.TransportError:
            return problem(502, "Bad Gateway", f"{segment} unavailable", "upstream_unavailable")
        out_headers = {k: v for k, v in r.headers.items() if k.lower() not in HOP_BY_HOP | {"content-encoding"}}
        return Response(content=r.content, status_code=r.status_code, headers=out_headers)

    return app
