"""Database helpers: engine/session factory, portable column types and the infrastructure tables
(outbox, processed events, audit log) every service owns in its own database."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Integer, String, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool

JSONType = JSON().with_variant(JSONB(), "postgresql")


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id() -> str:
    return str(uuid.uuid4())


class Database:
    def __init__(self, url: str, pool_size: int = 5) -> None:
        kwargs: dict[str, Any] = {"future": True}
        if url.startswith("sqlite"):
            kwargs["connect_args"] = {"check_same_thread": False}
            if ":memory:" in url or url in ("sqlite://", "sqlite:///"):
                kwargs["poolclass"] = StaticPool
        else:
            kwargs.update(pool_size=pool_size, max_overflow=pool_size, pool_pre_ping=True)
        self.engine = create_engine(url, **kwargs)
        self.SessionLocal = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    @contextmanager
    def session(self) -> Iterator[Session]:
        s = self.SessionLocal()
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()


@dataclass(frozen=True)
class InfraModels:
    OutboxEvent: type
    ProcessedEvent: type
    AuditLog: type


def infra_models(Base: type) -> InfraModels:
    """Declare the platform infrastructure tables on a service's declarative Base."""

    class OutboxEvent(Base):  # type: ignore[valid-type, misc]
        __tablename__ = "outbox_events"
        event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
        event_type: Mapped[str] = mapped_column(String(80), index=True)
        envelope: Mapped[dict] = mapped_column(JSONType)
        created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
        published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)
        attempts: Mapped[int] = mapped_column(Integer, default=0)

    class ProcessedEvent(Base):  # type: ignore[valid-type, misc]
        __tablename__ = "processed_events"
        event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
        event_type: Mapped[str] = mapped_column(String(80))
        processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    class AuditLog(Base):  # type: ignore[valid-type, misc]
        __tablename__ = "audit_log"
        id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
        occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
        actor_id: Mapped[str] = mapped_column(String(64), index=True)
        actor_roles: Mapped[str] = mapped_column(String(120), default="")
        action: Mapped[str] = mapped_column(String(80), index=True)
        resource_type: Mapped[str] = mapped_column(String(60))
        resource_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
        outcome: Mapped[str] = mapped_column(String(20), default="SUCCESS")
        request_id: Mapped[str] = mapped_column(String(64), default="-")
        details: Mapped[dict | None] = mapped_column(JSONType, nullable=True)

    return InfraModels(OutboxEvent, ProcessedEvent, AuditLog)


def aware(dt: datetime | None) -> datetime | None:
    """SQLite drops tzinfo; normalise to UTC-aware for comparisons."""
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)
