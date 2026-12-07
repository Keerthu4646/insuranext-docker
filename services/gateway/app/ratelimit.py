"""Fixed-window rate limiter: in-memory per replica, or shared via Redis when REDIS_URL is set."""

from __future__ import annotations

import logging
import threading
import time

log = logging.getLogger("ratelimit")


class RateLimiter:
    def __init__(self, redis_url: str | None = None) -> None:
        self._mem: dict[str, tuple[int, int]] = {}
        self._lock = threading.Lock()
        self._redis = None
        if redis_url:
            import redis  # noqa: PLC0415 – optional

            self._redis = redis.Redis.from_url(redis_url)

    def allow(self, key: str, limit: int, window: int = 60) -> bool:
        bucket = int(time.time() // window)
        k = f"rl:{key}:{bucket}"
        if self._redis is not None:
            try:
                n = self._redis.incr(k)
                if n == 1:
                    self._redis.expire(k, window)
                return n <= limit
            except Exception:  # fail open to in-memory if Redis is down
                log.warning("redis rate limiter unavailable; using in-memory window")
        with self._lock:
            b, n = self._mem.get(key, (bucket, 0))
            n = n + 1 if b == bucket else 1
            self._mem[key] = (bucket, n)
            if len(self._mem) > 100_000:
                self._mem = {kk: v for kk, v in self._mem.items() if v[0] == bucket}
            return n <= limit
