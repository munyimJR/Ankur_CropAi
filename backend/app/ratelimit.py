"""Small in-memory sliding-window rate limiter.

State is per process, so with several workers the effective limit is multiplied; run a
single worker (the default in the Dockerfile) or put a gateway limiter in front for
production-scale traffic.
"""
import time
from collections import defaultdict, deque
from threading import Lock
from typing import Deque, Dict

from fastapi import HTTPException, Request, status

from app.config import settings


def client_ip(request: Request) -> str:
    """The address rate limits are counted against.

    Behind trusted proxies each one appends the address it saw to X-Forwarded-For, so only the entries
    near the END are trustworthy; a client can put anything it likes at the front. With N trusted
    proxies the real client is the Nth entry from the end.
    """
    if settings.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            parts = [p.strip() for p in forwarded.split(",") if p.strip()]
            hops = settings.TRUSTED_PROXY_HOPS
            if parts:
                return parts[-hops] if len(parts) >= hops else parts[0]
    return request.client.host if request.client else "unknown"


class RateLimiter:
    def __init__(self, limit: int, window_seconds: int, name: str = "requests"):
        self.limit = limit
        self.window = window_seconds
        self.name = name
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def _prune(self, key: str, now: float) -> Deque[float]:
        hits = self._hits[key]
        while hits and now - hits[0] > self.window:
            hits.popleft()
        if not hits:
            self._hits.pop(key, None)
            return deque()
        return hits

    def check(self, key: str) -> None:
        """Raise 429 if `key` has already used up its budget."""
        if not settings.RATE_LIMIT_ENABLED:
            return
        now = time.monotonic()
        with self._lock:
            hits = self._prune(key, now)
            if len(hits) >= self.limit:
                retry_after = max(1, int(self.window - (now - hits[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many {self.name}. Try again in {retry_after} seconds.",
                    headers={"Retry-After": str(retry_after)},
                )

    def hit(self, key: str) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        with self._lock:
            self._hits[key].append(time.monotonic())

    def clear(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def __call__(self, request: Request) -> None:
        """FastAPI dependency: count every call from this client IP."""
        key = client_ip(request)
        self.check(key)
        self.hit(key)


# Per-IP limits used as route dependencies
login_limiter = RateLimiter(30, 300, "login attempts")
register_limiter = RateLimiter(10, 3600, "registrations")
# Generous: a venue's shared Wi-Fi puts every judge behind one address.
demo_limiter = RateLimiter(60, 3600, "demo sessions")
scan_limiter = RateLimiter(30, 60, "scan requests")
# Per-account failed-login budget (counted only on failures)
login_failures = RateLimiter(8, 900, "failed sign-ins for this account")
# Endpoints that call out to other services or run heavy computation
advisor_limiter = RateLimiter(20, 60, "advisor questions")
vegetation_limiter = RateLimiter(20, 60, "satellite requests")
explain_limiter = RateLimiter(10, 60, "explanation requests")

ALL_LIMITERS = (
    login_limiter,
    register_limiter,
    demo_limiter,
    scan_limiter,
    login_failures,
    advisor_limiter,
    vegetation_limiter,
    explain_limiter,
)
