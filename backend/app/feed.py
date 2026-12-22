"""The live feed's link between the API and its own process (app/feed_main.py).

The dashboard's live socket used to be served by the API process itself. That process also
answers every REST call, and one Python process tops out around a hundred requests a second:
pushed past that, the feed's once-a-second heartbeat slipped to two to five seconds and the
dashboards declared the link dead. The feed now runs as its own process (meridian-feed) on its
own core, and nothing the API is doing can hold it up.

Everything the feed sends already lives in the database (snapshots written by the programs, the
journal) except the system status, which only the API can work out: it holds the supervisors
and the scheduler. So the API publishes the status here, once a second when it changes and every
few seconds regardless, and the feed reads it. A status the API has stopped publishing (the API
down or restarting) is never passed off as current: past STALE_SEC the feed closes its sockets
and refuses new ones, and the dashboard falls back to reading the API directly, which shows the
truth (lib/useLive.ts).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time

from app import late
from shared.db import K_SNAPSHOT, Database

K_FEED_STATUS = "feed:status"
PUBLISH_SECONDS = 1.0
# Written at least this often even when nothing changed, so the feed can tell a quiet API from a gone one.
REFRESH_SECONDS = 5.0
# How long one of these waits for a database something else is holding: the next one is newer.
PUBLISH_WAIT_SEC = 2.0
# Older than this and the API is taken to be down: the feed stops serving (see above).
STALE_SEC = 30.0

log = logging.getLogger("meridian.feed")


def _stable(status) -> str:
    from app.hub import stable_status

    return json.dumps(stable_status(status), default=str, sort_keys=True)


class StatusPublisher:
    """Runs in the API: works out the status and the snapshot key, and writes them for the feed."""

    def __init__(self, db: Database, status_provider, snapshot_key):
        self.db = db
        self.status_provider = status_provider
        self.snapshot_key = snapshot_key
        self._task: asyncio.Task | None = None
        self._last = ""
        self._written_at = 0.0
        self._error_logged_at = float("-inf")

    def publish_once(self) -> bool:
        """One round, on a worker thread. True when it wrote."""
        status = self.status_provider()
        key = self.snapshot_key()
        stable = _stable({"status": status, "key": key})
        now = time.time()
        if stable == self._last and now - self._written_at < REFRESH_SECONDS:
            return False
        with self.db.brief(PUBLISH_WAIT_SEC):
            self.db.kv_set(K_FEED_STATUS, {"status": status, "snapshot_key": key, "published_at": now},
                           wait_for_disk=False)        # from one process to another, and replaced in seconds
        self._last, self._written_at = stable, now
        return True

    async def start(self) -> None:
        self._task = asyncio.create_task(self._run(), name="meridian-feed-publisher")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task

    async def _run(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.publish_once)
            except asyncio.CancelledError:
                raise
            except late.FAILED as e:
                # Written every few seconds whatever else happens, so this is how a database that cannot be
                # written is noticed, and told to the phone (app/late.py), with nothing else to save.
                await asyncio.to_thread(late.event, self.db, "warn", f"live feed: the status could not be saved: {e}",
                                        source="api")
            except Exception:
                now = time.monotonic()
                if now - self._error_logged_at >= 60.0:
                    self._error_logged_at = now
                    log.exception("live feed: publishing the status failed; retrying every second")
            await asyncio.sleep(PUBLISH_SECONDS)


# ── read by the feed process ─────────────────────────────────────────────────
def published(db: Database) -> dict | None:
    value = db.kv_get(K_FEED_STATUS, None)
    return value if isinstance(value, dict) else None


def published_status(db: Database):
    p = published(db)
    return p.get("status") if p else None


def published_key(db: Database) -> str:
    p = published(db)
    return str(p.get("snapshot_key") or K_SNAPSHOT) if p else K_SNAPSHOT


def status_age(db: Database, now: float | None = None) -> float | None:
    """Seconds since the API last published, or None if it never has."""
    p = published(db)
    if not p or not isinstance(p.get("published_at"), (int, float)):
        return None
    return max(0.0, (now if now is not None else time.time()) - float(p["published_at"]))


def stale_reason(db: Database, now: float | None = None) -> str | None:
    """Why the feed should not serve right now, or None when the API's status is current."""
    age = status_age(db, now)
    if age is None:
        return "the control plane has not published its status yet"
    if age > STALE_SEC:
        return f"the control plane's status is {int(age)} s old"
    return None
