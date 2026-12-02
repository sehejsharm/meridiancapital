"""Rate limits at the API's edge: an in-process token bucket per address and account.

Two classes of request are limited, each with its own bucket per (address, account):

* ``auth``  — sign-in and every route that checks a password or a code. Bursts of
  ``MERIDIAN_RATE_AUTH`` (default 30 per 60 s). The lockouts in app/security.py still
  count wrong answers; this caps how fast anyone can ask at all.
* ``write`` — every other change (POST, PUT, PATCH, DELETE). ``MERIDIAN_RATE_WRITE``
  (default 120 per 60 s).

Reads are not limited here (the dashboard polls them, and they change nothing). The
trading controls (``/api/control/*`` and an algorithm's start and stop) are never
limited: they keep exactly the gates they had, and a stop must always get through.

The account is the bearer token's subject when its signature checks out, else
"anon"; the address is security.client_ip (the real visitor, from the relay). The
numbers are generous: a person never meets them, a script hammering the API does.
"""

from __future__ import annotations

import re
import threading
import time

from fastapi import Request
from fastapi.responses import JSONResponse

from app.config import settings

AUTH_PATHS = frozenset({
    "/api/auth/login", "/api/auth/verify", "/api/auth/passkeys/authenticate",
    "/api/auth/totp/enroll", "/api/auth/totp/confirm", "/api/auth/totp/recovery-codes", "/api/auth/totp",
    "/api/operators/me/password",
    "/api/investor/login", "/api/investor/activate", "/api/investor/activate/confirm",
    "/api/investor/reset-request", "/api/investor/password", "/api/investor/security/reset-request",
    "/api/investor/recovery-codes",
})
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_TRADING = re.compile(r"^/api/(control/.+|algos/[^/]+/(start|stop))$")


def parse(spec: str, default: tuple[int, float]) -> tuple[int, float]:
    """ "burst/seconds" -> (capacity, seconds to refill it). A bad value keeps the default."""
    try:
        n, sec = spec.split("/", 1)
        cap, window = int(n), float(sec)
        if cap >= 1 and window > 0:
            return cap, window
    except (ValueError, AttributeError):
        pass
    return default


class TokenBucket:
    """Capacity ``cap``, refilled at cap/window tokens per second, per key."""

    def __init__(self, cap: int, window: float, max_keys: int = 10_000):
        self.cap = cap
        self.rate = cap / window
        self.max_keys = max_keys
        self._b: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()

    def take(self, key: str, now: float | None = None) -> float:
        """0 when allowed (a token spent), else the seconds until one is free."""
        t = time.monotonic() if now is None else now
        with self._lock:
            tokens, last = self._b.get(key, (float(self.cap), t))
            tokens = min(float(self.cap), tokens + (t - last) * self.rate)
            if tokens >= 1.0:
                self._b[key] = (tokens - 1.0, t)
                self._trim(t)
                return 0.0
            self._b[key] = (tokens, t)
            return (1.0 - tokens) / self.rate

    def _trim(self, now: float) -> None:
        if len(self._b) <= self.max_keys:
            return
        full = self.cap / self.rate
        for k in [k for k, (_, last) in self._b.items() if now - last > full]:
            self._b.pop(k, None)

    def reset(self) -> None:
        with self._lock:
            self._b.clear()


buckets: dict[str, TokenBucket] = {}


def configure() -> None:
    buckets["auth"] = TokenBucket(*parse(settings.rate_auth, (30, 60.0)))
    buckets["write"] = TokenBucket(*parse(settings.rate_write, (120, 60.0)))


def reset() -> None:
    for b in buckets.values():
        b.reset()


configure()


def classify(method: str, path: str) -> str | None:
    if path in AUTH_PATHS and method in _UNSAFE:
        return "auth"
    if method not in _UNSAFE or _TRADING.match(path):
        return None
    return "write"


def _principal(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if not auth.lower().startswith("bearer "):
        return "anon"
    from app.security import decode_token

    try:
        return str(decode_token(auth[7:].strip()).get("sub") or "anon")[:64]
    except ValueError:
        return "anon"


def check(request: Request) -> JSONResponse | None:
    """A 429 to send instead of running the route, or None."""
    kind = classify(request.method, request.scope.get("path", ""))
    if kind is None:
        return None
    from app.security import client_ip

    wait = buckets[kind].take(f"{client_ip(request)}|{_principal(request)}")
    if not wait:
        return None
    retry = max(1, int(wait + 0.999))
    return JSONResponse(status_code=429, content={"detail": f"too many requests; retry in {retry}s"},
                        headers={"Retry-After": str(retry)})
