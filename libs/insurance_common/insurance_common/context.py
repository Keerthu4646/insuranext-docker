"""Request-scoped context (request id, actor) carried through logs, events and outbound calls."""

from __future__ import annotations

import contextvars
import uuid

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")
actor_var: contextvars.ContextVar[str] = contextvars.ContextVar("actor", default="anonymous")


def current_request_id() -> str:
    rid = request_id_var.get()
    return rid if rid != "-" else str(uuid.uuid4())
