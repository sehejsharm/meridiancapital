from __future__ import annotations

import asyncio
import contextlib
import time

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect, status

from app import devices, operators
from app.deps import ctx
from app.security import authenticate_ws_ticket

router = APIRouter(tags=["stream"])

# How often an open socket re-checks the session it was opened under: a revoked
# or signed-out device stops receiving the live feed within this long.
RECHECK_SEC = 15.0
# A dashboard only listens. What a client sends all the same is read, which is how a close is noticed, and thrown
# away; one that goes on sending is closed: reading it took more than half a core, on a machine that has two.
MAX_HEARD = 20


async def _watch_session(ws: WebSocket, payload: dict, expires: int, db) -> None:
    """Close the socket when the session behind it ends: the device revoked or
    signed out, every session ended, an operator's account disabled, deleted or
    its password reset, or the session's own expiry reached."""
    while True:
        await asyncio.sleep(RECHECK_SEC)
        problem = await asyncio.to_thread(
            lambda: devices.session_problem(db, payload) or operators.session_problem(db, payload))
        if problem is None and expires and time.time() >= expires:
            problem = "session expired"
        if problem:
            with contextlib.suppress(Exception):
                await ws.close(code=status.WS_1008_POLICY_VIOLATION, reason=problem[:120])
            return


async def serve_live(ws: WebSocket, ticket: str, db, hub, refuse=None) -> None:
    """One dashboard's live socket, from the ticket check to the close. Served by the API
    (below) and by the separate live-feed process (app/feed_main.py), which Caddy prefers.
    ``refuse``: a reason not to serve right now (the feed process with the API's status stale)."""
    try:
        principal = await asyncio.to_thread(authenticate_ws_ticket, ticket, db)
    except ValueError:
        await ws.close(code=status.WS_1008_POLICY_VIOLATION, reason="invalid ticket")
        return
    if refuse is not None:
        reason = await asyncio.to_thread(refuse)
        if reason:
            await ws.close(code=status.WS_1013_TRY_AGAIN_LATER, reason=reason[:120])
            return

    await ws.accept()
    try:
        await hub.connect(ws)
    except Exception:            # the hello could not be sent: a dead or stalled socket
        await hub.disconnect(ws)
        try:
            await ws.close()
        except Exception:
            pass
        return
    claims = {"dev": principal.device, "piat": principal.issued_ms, "sub": principal.subject,
              "role": principal.role, "osid": principal.op_session}
    watcher = asyncio.create_task(_watch_session(ws, claims, principal.expires or 0, db))
    try:
        for _ in range(MAX_HEARD):
            await ws.receive_text()
        await ws.close(code=status.WS_1008_POLICY_VIOLATION, reason="this socket only listens")
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        watcher.cancel()
        await hub.disconnect(ws)


@router.websocket("/ws/live")
async def live(ws: WebSocket, ticket: str = Query(..., max_length=4096)) -> None:
    # The fallback: Caddy sends the feed to app/feed_main.py first, and here only when it is down.
    c = ctx()
    await serve_live(ws, ticket, c.db, c.hub)
