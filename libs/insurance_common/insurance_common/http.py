"""Outbound service-to-service HTTP client with token propagation, timeouts and safe retries."""

from __future__ import annotations

import logging
import time
from typing import Any

import httpx

from .context import request_id_var
from .errors import UpstreamError

log = logging.getLogger("http")

RETRYABLE_STATUS = {502, 503, 504}


class ServiceClient:
    def __init__(self, name: str, base_url: str, transport: httpx.BaseTransport | None = None, timeout: float = 5.0, retries: int = 2) -> None:
        self.name = name
        self.retries = retries
        self._client = httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)

    def request(self, method: str, path: str, *, token: str | None = None, json: Any = None, params: dict | None = None) -> httpx.Response:
        headers = {"X-Request-ID": request_id_var.get()}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        idempotent = method.upper() in {"GET", "HEAD", "OPTIONS"}
        attempts = self.retries + 1 if idempotent else 1
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                resp = self._client.request(method, path, headers=headers, json=json, params=params)
                if resp.status_code in RETRYABLE_STATUS and attempt < attempts - 1:
                    time.sleep(0.2 * (attempt + 1))
                    continue
                return resp
            except httpx.TransportError as e:
                last_exc = e
                log.warning("call to %s failed (attempt %s): %s", self.name, attempt + 1, e)
                if attempt < attempts - 1:
                    time.sleep(0.2 * (attempt + 1))
        raise UpstreamError(f"{self.name} unavailable") from last_exc

    def close(self) -> None:
        self._client.close()
