"""Service context and FastAPI application factory.

`create_service_app` wires every cross-cutting guardrail the same way for every service:
request ids, security headers, body-size limit, access/audit logging, problem+json errors,
health/readiness probes, Prometheus metrics, outbox relay and event-consumer workers.
"""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Histogram, generate_latest
from sqlalchemy import text
from starlette.middleware.base import BaseHTTPMiddleware

from .audit import audit_router
from .config import ServiceSettings
from .context import actor_var, request_id_var
from .db import Database, InfraModels
from .errors import install_error_handlers, problem
from .events import EventBus, EventConsumer, Handler, InMemoryEventBus, RedisStreamsEventBus, relay_outbox
from .http import ServiceClient
from .logging import configure_logging
from .security import TokenVerifier

log = logging.getLogger("service")


@dataclass
class ServiceContext:
    settings: ServiceSettings
    db: Database
    infra: InfraModels
    bus: EventBus
    verifier: TokenVerifier | None
    http_transport: httpx.BaseTransport | None = None
    consumer: EventConsumer | None = None
    extras: dict[str, Any] = field(default_factory=dict)
    _clients: dict[str, ServiceClient] = field(default_factory=dict)

    def client(self, name: str, base_url: str) -> ServiceClient:
        if name not in self._clients:
            self._clients[name] = ServiceClient(name, base_url, transport=self.http_transport)
        return self._clients[name]


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, settings: ServiceSettings, registry: CollectorRegistry) -> None:
        super().__init__(app)
        self.settings = settings
        self.requests = Counter("http_requests_total", "HTTP requests", ["method", "route", "status"], registry=registry)
        self.latency = Histogram("http_request_seconds", "HTTP latency", ["method", "route"], registry=registry)
        self.log = logging.getLogger("access")

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        rid = request.headers.get("x-request-id") or str(uuid.uuid4())
        if len(rid) > 64:
            rid = rid[:64]
        request_id_var.set(rid)
        actor_var.set("anonymous")
        cl = request.headers.get("content-length")
        if cl and cl.isdigit() and int(cl) > self.settings.max_body_bytes:
            return problem(413, "Payload Too Large", "Request body too large", "payload_too_large")
        start = time.perf_counter()
        response = await call_next(request)
        elapsed = time.perf_counter() - start
        route = request.scope.get("route")
        route_path = getattr(route, "path", "unmatched")
        self.requests.labels(request.method, route_path, response.status_code).inc()
        self.latency.labels(request.method, route_path).observe(elapsed)
        response.headers["X-Request-ID"] = rid
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = response.headers.get("Cache-Control", "no-store")
        principal = getattr(request.state, "principal", None)
        data = {
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "ms": round(elapsed * 1000, 1),
            "actor": principal.user_id if principal else "anonymous",
        }
        if request.method not in ("GET", "HEAD", "OPTIONS") or response.status_code in (401, 403):
            logging.getLogger("audit.http").info("request", extra={"data": data})
        elif not request.url.path.startswith(("/health", "/metrics")):
            self.log.info("request", extra={"data": data})
        return response


def _build_bus(settings: ServiceSettings) -> EventBus:
    if settings.redis_url:
        return RedisStreamsEventBus(settings.redis_url, settings.event_stream)
    return InMemoryEventBus()


def _build_verifier(settings: ServiceSettings) -> TokenVerifier | None:
    if not settings.jwt_public_key and not settings.auth_jwks_url:
        return None
    return TokenVerifier(
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        tenant=settings.tenant_id,
        public_key_pem=settings.jwt_public_key,
        jwks_url=settings.auth_jwks_url,
    )


class Workers:
    def __init__(self, ctx: ServiceContext) -> None:
        self.ctx = ctx
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self._threads.append(threading.Thread(target=self._outbox_loop, name="outbox-relay", daemon=True))
        if self.ctx.consumer:
            self._threads.append(threading.Thread(target=self._consumer_loop, name="event-consumer", daemon=True))
        for t in self._threads:
            t.start()

    def stop(self) -> None:
        self._stop.set()
        for t in self._threads:
            t.join(timeout=5)

    def _outbox_loop(self) -> None:
        while not self._stop.is_set():
            try:
                if relay_outbox(self.ctx) == 0:
                    self._stop.wait(self.ctx.settings.outbox_poll_seconds)
            except Exception:
                log.exception("outbox relay error")
                self._stop.wait(5)

    def _consumer_loop(self) -> None:
        assert self.ctx.consumer is not None
        while not self._stop.is_set():
            try:
                if self.ctx.consumer.poll_once(block_ms=1000) == 0 and not self.ctx.settings.redis_url:
                    self._stop.wait(0.5)
            except Exception:
                log.exception("consumer error")
                self._stop.wait(5)


def create_service_app(
    *,
    settings: ServiceSettings,
    title: str,
    description: str,
    routers: Iterable[APIRouter],
    metadata: Any,
    infra: InfraModels,
    audit_prefix: str,
    handlers: dict[str, Handler] | None = None,
    startup: Iterable[Callable[[ServiceContext], None]] = (),
    bus: EventBus | None = None,
    verifier: TokenVerifier | None = None,
    http_transport: httpx.BaseTransport | None = None,
    extras: dict[str, Any] | None = None,
) -> FastAPI:
    configure_logging(settings.service_name, settings.log_level)
    db = Database(settings.database_url, settings.db_pool_size)
    ctx = ServiceContext(
        settings=settings,
        db=db,
        infra=infra,
        bus=bus or _build_bus(settings),
        verifier=verifier or _build_verifier(settings),
        http_transport=http_transport,
        extras=extras or {},
    )
    if handlers:
        ctx.consumer = EventConsumer(ctx, handlers)
    if settings.db_auto_create:
        metadata.create_all(db.engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        for hook in startup:
            hook(ctx)
        workers = Workers(ctx) if settings.workers_enabled else None
        if workers:
            workers.start()
        log.info("%s started (env=%s)", settings.service_name, settings.environment)
        yield
        if workers:
            workers.stop()

    app = FastAPI(
        title=title,
        description=description,
        version=settings.service_version,
        lifespan=lifespan,
        docs_url=None if settings.is_prod else "/docs",
        redoc_url=None,
    )
    app.state.ctx = ctx
    registry = CollectorRegistry()
    app.add_middleware(RequestContextMiddleware, settings=settings, registry=registry)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_methods=["*"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Request-ID"],
        )
    install_error_handlers(app)

    health = APIRouter(tags=["health"])

    @health.get("/health/live", include_in_schema=False)
    def live() -> dict[str, str]:
        return {"status": "ok", "service": settings.service_name}

    @health.get("/health/ready", include_in_schema=False)
    def ready() -> JSONResponse:
        checks: dict[str, str] = {}
        try:
            with db.engine.connect() as c:
                c.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "fail"
        try:
            checks["event_bus"] = "ok" if ctx.bus.ping() else "fail"
        except Exception:
            checks["event_bus"] = "fail"
        ok = all(v == "ok" for v in checks.values())
        return JSONResponse({"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503)

    @health.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    app.include_router(health)
    app.include_router(audit_router(audit_prefix))
    for r in routers:
        app.include_router(r)
    return app
