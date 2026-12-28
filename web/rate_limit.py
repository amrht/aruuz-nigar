"""Requests one visitor may make a minute, for the pages that do real work (scansion, rhymes, the API).

Counted in memory, per gunicorn worker, so the real ceiling is this times the workers running. Only on Cloud
Run unless RATE_LIMIT_PER_MINUTE is set; 0 switches it off. Static files, plain pages and /heartbeat are not counted.
"""

import os
import threading
import time

from flask import Flask, jsonify, request

WINDOW_SECONDS = 60
MAX_VISITORS = 20_000


class RateLimiter:
    def __init__(self, limit: int, window: float = WINDOW_SECONDS):
        self.limit = limit
        self.window = window
        self._hits: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def wait(self, key: str, now: float | None = None) -> int:
        """Count one request. 0 when it may go ahead, otherwise the seconds to wait."""
        now = time.monotonic() if now is None else now
        with self._lock:
            start, count = self._hits.get(key, (now, 0))
            if now - start >= self.window:
                start, count = now, 0
            if count >= self.limit:
                return max(1, int(start + self.window - now + 0.999))
            if key not in self._hits and len(self._hits) >= MAX_VISITORS:
                self._hits = {k: v for k, v in self._hits.items() if now - v[0] < self.window}
                if len(self._hits) >= MAX_VISITORS:
                    self._hits.clear()
            self._hits[key] = (start, count + 1)
            return 0


def visitor_address() -> str:
    """Cloud Run adds the visitor's address at the end of X-Forwarded-For; anything before it can be made up."""
    if os.environ.get("K_SERVICE"):
        last = request.headers.get("X-Forwarded-For", "").split(",")[-1].strip()
        if last:
            return last
    return request.remote_addr or ""


def install(app: Flask) -> None:
    limit = int(os.environ.get("RATE_LIMIT_PER_MINUTE") or (120 if os.environ.get("K_SERVICE") else 0))
    if limit <= 0:
        return
    limiter = RateLimiter(limit)

    @app.before_request
    def refuse_floods():
        if request.method != "POST" and not request.path.startswith(("/api/", "/qafiya")):
            return None
        seconds = limiter.wait(visitor_address())
        if not seconds:
            return None
        response = jsonify({"error": f"Too many requests. Try again in {seconds} seconds."})
        response.status_code = 429
        response.headers["Retry-After"] = str(seconds)
        return response
