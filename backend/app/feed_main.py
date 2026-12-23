"""meridian-feed: the dashboard's live socket, in its own process (app/feed.py says why).

    uvicorn app.feed_main:app --host 127.0.0.1 --port 8081       (deploy/meridian-feed.service)

It serves /ws/live and /health and nothing else. It reads the database and writes nothing;
it controls no algorithm. Caddy sends /ws/live here first and to the API's own copy only when
this process is down, so stopping it never stops the feed.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator

from fastapi import FastAPI, Query, WebSocket, status

from app import feed, gc_tuning, telemetry, ws_compress
from app.config import settings
from app.hub import Hub
from app.routers.ws import serve_live
from shared.db import Database

log = logging.getLogger("meridian.feed")

# How often the feed checks that the API is still publishing (app/feed.py STALE_SEC).
WATCH_SECONDS = 5.0


class FeedState:
    db: Database | None = None
    hub: Hub | None = None


state = FeedState()


async def _send_away(ws: WebSocket, reason: str) -> None:
    await state.hub.disconnect(ws)
    with contextlib.suppress(Exception):
        await asyncio.wait_for(ws.close(code=status.WS_1013_TRY_AGAIN_LATER, reason=reason[:120]), timeout=1.0)


async def _watch_publisher() -> None:
    """With the API's status gone stale, close the open sockets: each dashboard then reads the
    API directly and shows what is true, instead of a status that stopped being."""
    while True:
        await asyncio.sleep(WATCH_SECONDS)
        try:
            reason = await asyncio.to_thread(feed.stale_reason, state.db)
            if reason and state.hub and state.hub.clients:
                log.warning("live feed: closing %d socket(s): %s", len(state.hub.clients), reason)
                # Side by side: one that is not reading takes a second over it, and the others must not wait.
                await asyncio.gather(*(_send_away(ws, reason) for ws in list(state.hub.clients)))
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("live feed: the publisher check failed")


@contextlib.asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    if not settings.jwt_secret or len(settings.jwt_secret) < 32:
        raise RuntimeError("MERIDIAN_JWT_SECRET must be set (the same environment file as the API)")
    ws_compress.use_small_windows()
    db = Database(settings.db_path)
    state.db = db
    state.hub = Hub(db, status_provider=lambda: feed.published_status(db),
                    snapshot_key=lambda: feed.published_key(db))
    await state.hub.start()
    watcher = asyncio.create_task(_watch_publisher(), name="meridian-feed-watch")
    gc_tuning.settle_after_startup()     # startup's objects, frozen: the collector's full passes skip them
    tidying = gc_tuning.start_tidying()
    try:
        yield
    finally:
        if tidying:
            tidying.cancel()
        gc_tuning.release()
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
        await state.hub.stop()


app = FastAPI(title="Meridian live feed", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None,
              telemetry=telemetry.FRAMEWORK_OFF)


@app.get("/health")
async def health() -> dict:
    """Up or not, and nothing else (the API's /health is the one with detail)."""
    return {"ok": True, "service": "meridian-feed"}


@app.websocket("/ws/live")
async def live(ws: WebSocket, ticket: str = Query(..., max_length=4096)) -> None:
    await serve_live(ws, ticket, state.db, state.hub,
                     refuse=lambda: feed.stale_reason(state.db))
