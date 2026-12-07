"""Structured JSON logging with PII/secret redaction (guardian: BR-GOV-2)."""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any

from .context import actor_var, request_id_var

SENSITIVE_KEYS = re.compile(
    r"(password|passwd|secret|token|authorization|api[_-]?key|national_id|card|cvv|phone|email|vpa)",
    re.IGNORECASE,
)
EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+)")
BEARER_RE = re.compile(r"Bearer\s+[A-Za-z0-9\-_.]+", re.IGNORECASE)


def mask_value(value: Any) -> str:
    s = str(value)
    if len(s) <= 4:
        return "****"
    return "****" + s[-4:]


def redact(obj: Any) -> Any:
    """Recursively mask sensitive keys in dicts/lists and scrub emails/bearer tokens in strings."""
    if isinstance(obj, dict):
        return {k: (mask_value(v) if SENSITIVE_KEYS.search(str(k)) and v is not None else redact(v)) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return BEARER_RE.sub("Bearer ****", EMAIL_RE.sub(r"\1***@\2", obj))
    return obj


class JsonFormatter(logging.Formatter):
    def __init__(self, service: str) -> None:
        super().__init__()
        self.service = service

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "service": self.service,
            "logger": record.name,
            "msg": redact(record.getMessage()),
            "request_id": request_id_var.get(),
            "actor": actor_var.get(),
        }
        extra = getattr(record, "data", None)
        if extra:
            entry["data"] = redact(extra)
        if record.exc_info:
            entry["exc"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(service: str, level: str = "INFO") -> None:
    root = logging.getLogger()
    for h in list(root.handlers):
        if getattr(h, "_insurance", False):
            root.removeHandler(h)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service))
    handler._insurance = True  # type: ignore[attr-defined]
    root.addHandler(handler)
    root.setLevel(level)
