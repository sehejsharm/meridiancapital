"""WebSocket fan-out.

One poller watches the database for a new engine snapshot or new events and
pushes to every connected dashboard. Clients never poll the database directly,
so a roomful of open browser tabs costs one reader, not N.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from typing import Any

from fastapi import WebSocket

from app.log_redact import redact_events
from shared.db import K_SNAPSHOT, Database

# How often the hub looks for a new snapshot or journal line. It was 1 s, so a figure waited up
# to a second here on its way to the deck. A look costs a few indexed reads (measured: the
# follower and the feed together at 0.1 s use about 1% more of a core than at 1-2 s); the
# heartbeat stays once a second whatever this is (HEARTBEAT_SECONDS below).
POLL_SECONDS = 0.1
# The status carries the server's clock and each process's uptime, so its text
# differed every second and it was pushed every second: 1.6 KB a second to every
# open dashboard, each one replacing the status at the top of the page and
# re-rendering all of it. It is pushed when something other than those clocks
# changes, and otherwise this often, so the clocks in it never go stale.
STATUS_REFRESH_SECONDS = 15.0
_VOLATILE = frozenset({"now_ist", "uptime_sec", "restart_backoff_remaining", "published_at"})


def stable_status(value: Any) -> Any:
    """The status without its clock-like fields: what "did anything change?" is asked of."""
    if isinstance(value, dict):
        return {k: stable_status(v) for k, v in value.items() if k not in _VOLATILE}
    if isinstance(value, list):
        return [stable_status(v) for v in value]
    return value


# Every quiet second carries a heartbeat. The dashboard judges the link by the
# time since its last message, so with nothing running (no snapshots, no
# events) a 20-second heartbeat made a healthy connection read as stale after
# 1.5s and dead after 12s. A ping is a few dozen bytes.
HEARTBEAT_SECONDS = 1.0
HELLO_TIMEOUT_SEC = 10.0   # a new socket that cannot take its hello in this long is dropped
# A broadcast gives each dashboard this long to take a message. One socket that stopped reading
# (a phone gone to sleep mid-send, a dead network path with a full send buffer) used to hold the
# whole loop: every other dashboard lost its heartbeat, declared the link dead and reconnected.
# Sends now go out side by side and a socket that cannot take one in time is closed and dropped;
# its browser reconnects on its own.
SEND_TIMEOUT_SEC = 5.0
# How often a failing poll is written to the service log (it was swallowed silently).
_ERROR_LOG_SEC = 60.0

log = logging.getLogger("meridian.hub")


class Hub:
    def __init__(self, db: Database, status_provider, snapshot_key=None):
        self.db = db
        self.status_provider = status_provider
        # Which kv key holds the snapshot to show: the built-in's by default,
        # a running program's when only a program is trading.
        self.snapshot_key = snapshot_key or (lambda: K_SNAPSHOT)
        self.clients: set[WebSocket] = set()
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._last_rev: tuple = ("", -1)
        self._last_event_id = 0
        self._last_status: str = ""
        self._status_sent_at = 0.0
        self._error_logged_at = float("-inf")

    async def start(self) -> None:
        self._last_event_id = max((e["id"] for e in self.db.events(limit=1)), default=0)
        self._task = asyncio.create_task(self._poll(), name="meridian-hub")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def connect(self, ws: WebSocket) -> None:
        # The hello (the full state) goes first, and only then does the socket join the broadcast
        # list, under the lock broadcasts take: a broadcast waits for it and arrives after, newer.
        # Joined before the hello was built, a busy server sent a status first and the hello then
        # replaced it with older figures (seen 21 Nov 2026 under load).
        # The heartbeat is announced so the dashboard can tell a silent, dead
        # socket (a phone back from the background) from a quiet one.
        async with self._lock:
            hello = {"type": "hello", "heartbeat": HEARTBEAT_SECONDS, "data": await self._full_state()}
            await asyncio.wait_for(self._send(ws, hello), timeout=HELLO_TIMEOUT_SEC)
            self.clients.add(ws)

    async def disconnect(self, ws: WebSocket) -> None:
        async with self._lock:
            self.clients.discard(ws)

    async def _full_state(self) -> dict:
        key = await asyncio.to_thread(self.snapshot_key)
        snapshot = await asyncio.to_thread(self.db.kv_get, key, None)
        status = await asyncio.to_thread(self.status_provider)
        events = await asyncio.to_thread(self.db.events, 60)
        return {"snapshot": snapshot, "status": status, "events": redact_events(list(reversed(events)))}

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self.clients)
        if not targets:
            return
        text = json.dumps(message, default=str)      # encoded once, whatever the number of dashboards

        async def deliver(ws: WebSocket) -> WebSocket | None:
            try:
                await asyncio.wait_for(ws.send_text(text), timeout=SEND_TIMEOUT_SEC)
                return None
            except asyncio.CancelledError:
                raise
            except Exception:                         # closed, broken, or too slow to take it
                return ws

        results = await asyncio.gather(*(deliver(ws) for ws in targets))
        dead = [ws for ws in results if ws is not None]
        if dead:
            async with self._lock:
                for ws in dead:
                    self.clients.discard(ws)
            for ws in dead:
                # Closed so its read loop (app/routers/ws.py) ends and the browser reconnects; a close
                # to a socket that is not reading must not hold this loop up either.
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(ws.close(), timeout=1.0)

    @staticmethod
    async def _send(ws: WebSocket, message: dict) -> None:
        await ws.send_text(json.dumps(message, default=str))

    def _read_tick(self) -> tuple:
        """One second's reads, on a worker thread: the snapshot's (key, revision), the snapshot
        itself only when that moved, new events, and the status with its comparison text."""
        key = self.snapshot_key()
        rev = (key, self.db.kv_rev(key))
        snap = self.db.kv_get(key, None) if rev != self._last_rev else None
        new_events = self.db.events(100, self._last_event_id)
        status = self.status_provider()
        return rev, snap, new_events, status, json.dumps(stable_status(status), default=str, sort_keys=True)

    async def _poll(self) -> None:
        idle = 0.0
        while True:
            try:
                if self.clients:
                    sent = False
                    # Every database read of the second in one trip to a worker thread.
                    rev, snap, new_events, status, encoded = await asyncio.to_thread(self._read_tick)
                    if rev != self._last_rev:
                        self._last_rev = rev
                        if snap:
                            await self.broadcast({"type": "snapshot", "data": snap})
                            sent = True

                    if new_events:
                        self._last_event_id = max(e["id"] for e in new_events)
                        await self.broadcast({"type": "events", "data": redact_events(list(reversed(new_events)))})
                        sent = True

                    due = time.monotonic() - self._status_sent_at >= STATUS_REFRESH_SECONDS
                    # None: the feed process before the API has published one (app/feed.py). Nothing
                    # is sent rather than a blank that would wipe the dashboard's status.
                    if status is not None and (encoded != self._last_status or due):
                        self._last_status = encoded
                        self._status_sent_at = time.monotonic()
                        await self.broadcast({"type": "status", "data": status})
                        sent = True

                    idle = 0.0 if sent else idle + POLL_SECONDS
                    if idle >= HEARTBEAT_SECONDS:
                        idle = 0.0
                        await self.broadcast({"type": "ping", "ts": time.time()})
            except asyncio.CancelledError:
                raise
            except Exception:
                # The feed carries on next second; the cause is written down, once a minute at most.
                now = time.monotonic()
                if now - self._error_logged_at >= _ERROR_LOG_SEC:
                    self._error_logged_at = now
                    log.exception("live feed: a poll failed; retrying every second")
            await asyncio.sleep(POLL_SECONDS)
