"""The one answer the desk gives without a session: coarse status for the public status page.

Behind the relay lock like every other route (the dashboard's /status page and its
/api/public-status relay call it server-side), but needs no sign-in. It says only up,
degraded or down for the API, the feed and the last backup (app/public_status.py).
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import public_status
from app.deps import ctx
from app.security import client_ip

router = APIRouter(prefix="/api/public", tags=["public"])

_cache = public_status.Cached()
_limiter = public_status.Limiter()


@router.get("/status")
async def status(request: Request):
    wait = _limiter.check(client_ip(request))
    if wait is not None:
        return JSONResponse(status_code=429, content={"detail": "too many requests"},
                            headers={"Retry-After": str(int(wait))})
    c = ctx()
    return await asyncio.to_thread(_cache.get, lambda: public_status.compute(c.db, c.fleet))


def reset() -> None:
    """For tests: forget the cached answer and the per-caller counts."""
    _cache.clear()
    _limiter.clear()
