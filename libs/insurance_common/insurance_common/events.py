"""Event envelope, event buses (Redis Streams / in-memory), transactional outbox relay and
idempotent consumers."""

from __future__ import annotations

import json
import logging
import socket
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .context import current_request_id
from .db import new_id, utcnow

if TYPE_CHECKING:
    from .service import ServiceContext

log = logging.getLogger("events")


class EventEnvelope(BaseModel):
    event_id: str = Field(default_factory=new_id)
    event_type: str
    event_version: int = 1
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    producer: str
    correlation_id: str = "-"
    tenant: str
    payload: dict[str, Any]


class EventBus(Protocol):
    def publish(self, envelope: EventEnvelope) -> None: ...
    def read(self, group: str, consumer: str, count: int = 50, block_ms: int = 1000) -> list[tuple[str, EventEnvelope]]: ...
    def ack(self, group: str, message_id: str) -> None: ...
    def ping(self) -> bool: ...


class InMemoryEventBus:
    """Single-process bus used by tests and the in-process end-to-end harness."""

    def __init__(self) -> None:
        self._log: list[EventEnvelope] = []
        self._offsets: dict[str, int] = {}
        self._lock = threading.Lock()

    def publish(self, envelope: EventEnvelope) -> None:
        with self._lock:
            self._log.append(envelope)

    def read(self, group: str, consumer: str, count: int = 50, block_ms: int = 0) -> list[tuple[str, EventEnvelope]]:
        with self._lock:
            start = self._offsets.get(group, 0)
            return [(str(i), e) for i, e in enumerate(self._log[start : start + count], start=start)]

    def ack(self, group: str, message_id: str) -> None:
        with self._lock:
            self._offsets[group] = max(self._offsets.get(group, 0), int(message_id) + 1)

    def ping(self) -> bool:
        return True

    @property
    def published(self) -> list[EventEnvelope]:
        return list(self._log)


class RedisStreamsEventBus:
    def __init__(self, url: str, stream: str) -> None:
        import redis  # noqa: PLC0415 – optional dependency, only needed when REDIS_URL is set

        self.r = redis.Redis.from_url(url, decode_responses=True)
        self.stream = stream
        self._groups: set[str] = set()
        self._recovered: set[str] = set()

    def _ensure_group(self, group: str) -> None:
        if group in self._groups:
            return
        try:
            self.r.xgroup_create(self.stream, group, id="0", mkstream=True)
        except Exception as e:  # BUSYGROUP = already exists
            if "BUSYGROUP" not in str(e):
                raise
        self._groups.add(group)

    def publish(self, envelope: EventEnvelope) -> None:
        self.r.xadd(self.stream, {"envelope": envelope.model_dump_json()}, maxlen=1_000_000, approximate=True)

    def read(self, group: str, consumer: str, count: int = 50, block_ms: int = 1000) -> list[tuple[str, EventEnvelope]]:
        self._ensure_group(group)
        # First re-deliver our own pending (unacked) messages after a crash, then new ones.
        start = "0" if group not in self._recovered else ">"
        resp = self.r.xreadgroup(group, consumer, {self.stream: start}, count=count, block=None if start == "0" else block_ms)
        if start == "0" and not (resp and resp[0][1]):
            self._recovered.add(group)
            return []
        out: list[tuple[str, EventEnvelope]] = []
        for _stream, messages in resp or []:
            for msg_id, fields in messages:
                try:
                    out.append((msg_id, EventEnvelope.model_validate_json(fields["envelope"])))
                except Exception:
                    log.exception("dropping malformed message %s", msg_id)
                    self.r.xack(self.stream, group, msg_id)
        return out

    def ack(self, group: str, message_id: str) -> None:
        self.r.xack(self.stream, group, message_id)

    def ping(self) -> bool:
        return bool(self.r.ping())


# --------------------------------------------------------------------------- outbox


def emit_event(session: Session, ctx: ServiceContext, event_type: str, payload: dict[str, Any]) -> EventEnvelope:
    """Write an event to the outbox in the caller's transaction (published after commit)."""
    env = EventEnvelope(
        event_type=event_type,
        producer=ctx.settings.service_name,
        correlation_id=current_request_id(),
        tenant=ctx.settings.tenant_id,
        payload=json.loads(json.dumps(payload, default=str)),
    )
    session.add(ctx.infra.OutboxEvent(event_id=env.event_id, event_type=event_type, envelope=json.loads(env.model_dump_json())))
    return env


def relay_outbox(ctx: ServiceContext, batch: int = 100) -> int:
    Outbox = ctx.infra.OutboxEvent
    published = 0
    with ctx.db.session() as s:
        rows = s.scalars(select(Outbox).where(Outbox.published_at.is_(None)).order_by(Outbox.created_at).limit(batch).with_for_update(skip_locked=True)).all()
        for row in rows:
            try:
                ctx.bus.publish(EventEnvelope.model_validate(row.envelope))
                row.published_at = utcnow()
                published += 1
            except Exception:
                row.attempts += 1
                log.exception("outbox publish failed for %s", row.event_id)
                break
    return published


# --------------------------------------------------------------------------- consumer

Handler = Callable[[EventEnvelope, Session, "ServiceContext"], None]


class EventConsumer:
    MAX_ATTEMPTS = 5

    def __init__(self, ctx: ServiceContext, handlers: dict[str, Handler]) -> None:
        self.ctx = ctx
        self.handlers = handlers
        self.group = ctx.settings.service_name
        self.consumer = f"{socket.gethostname()}-{id(self)}"
        self._failures: dict[str, int] = {}

    def handle(self, env: EventEnvelope) -> bool:
        handler = self.handlers.get(env.event_type)
        if handler is None or env.tenant != self.ctx.settings.tenant_id:
            return False
        Processed = self.ctx.infra.ProcessedEvent
        with self.ctx.db.session() as s:
            if s.get(Processed, env.event_id) is not None:
                return False  # idempotency: already processed
            handler(env, s, self.ctx)
            s.add(Processed(event_id=env.event_id, event_type=env.event_type))
        return True

    def poll_once(self, block_ms: int = 0, raise_errors: bool = False) -> int:
        handled = 0
        for msg_id, env in self.ctx.bus.read(self.group, self.consumer, count=50, block_ms=block_ms):
            try:
                if self.handle(env):
                    handled += 1
                self.ctx.bus.ack(self.group, msg_id)
            except Exception:
                if raise_errors:
                    raise
                n = self._failures[env.event_id] = self._failures.get(env.event_id, 0) + 1
                log.exception("handler failed for %s (%s) attempt %s", env.event_type, env.event_id, n)
                if n >= self.MAX_ATTEMPTS:
                    log.error("dead-lettering event %s", env.event_id, extra={"data": {"envelope": env.model_dump(mode="json")}})
                    self.ctx.bus.ack(self.group, msg_id)
                break  # keep ordering; retry on next poll
        return handled
