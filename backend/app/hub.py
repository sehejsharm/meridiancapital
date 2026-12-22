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
import os
import sqlite3
import time
from collections import deque
from collections.abc import Coroutine
from typing import Any

from fastapi import WebSocket

from app.file_watch import FileWatch
from app.log_redact import redact_events
from shared.db import K_SNAPSHOT, Database

# How often the hub asks SQLite whether anything at all was committed since it last looked
# (PRAGMA data_version: about 1.5 microseconds, no lock taken, no table read). Only when something was
# does it read the snapshot, the journal and the status. It used to read all three every 0.1 s
# (every 1 s before that), so a new figure waited 50 ms on average here and the reads ran ten times
# a second whether or not anything had changed.
CHECK_SECONDS = 0.02
# ...and it reads them at least this often whatever SQLite says: the API's own copy of the feed takes
# its status from the running processes, not the database. The heartbeat is separate (below).
POLL_SECONDS = 1.0
# With a dashboard connected, the kernel says when the database's log is written to (app/file_watch.py) and
# SQLite is asked then, so a new figure does not wait for the next look and nothing wakes the process while
# nothing is written. It is asked this often all the same, in case a report goes missing. Where the kernel
# cannot be asked, every CHECK_SECONDS, as before (which is also the most often a busy database is read).
QUIET_CHECK_SECONDS = 0.25
# The report comes while a commit is being written; other connections see the commit only when it is
# complete, which in this database's mode is once the disk has it. So SQLite is asked again after each of
# these pauses until it shows.
SETTLE_PAUSES = (0.0, 0.0, 0.001, 0.001, 0.002, 0.004, 0.008, 0.016, 0.02, 0.02, 0.02)
# The status carries the server's clock and each process's uptime, so its text
# differed every second and it was pushed every second: 1.6 KB a second to every
# open dashboard, each one replacing the status at the top of the page and
# re-rendering all of it. It is pushed when something other than those clocks
# changes, and otherwise this often, so the clocks in it never go stale.
STATUS_REFRESH_SECONDS = 15.0
# With no dashboard connected there is nothing to read or send, so the loop sleeps until one connects
# (connect() wakes it), and looks again at least this often all the same. Waking every CHECK_SECONDS
# regardless cost about 130 ms of CPU a minute doing nothing (measured 21 Dec 2026), in each process
# that runs a hub. The API's own copy of the feed has no dashboards at all while the feed process is up.
IDLE_CHECK_SECONDS = 1.0
# Journal lines sent in one message. A longer burst goes as several, one after another: only its newest 100
# lines used to be sent, and the order or the failed exit before them never showed on an open dashboard.
LINES_PER_MESSAGE = 500
_VOLATILE = frozenset({"now_ist", "uptime_sec", "published_at"})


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
# A dashboard has this long to take a message. One that cannot (a phone gone to sleep mid-send, a dead
# network path with a full send buffer) is closed and dropped, and its browser reconnects on its own.
SEND_TIMEOUT_SEC = 5.0
# The others wait for it this long at most: after that it is sent what it missed by itself, in order, until it
# has caught up. Every dashboard used to wait the whole 5 s, and one more for the close: 6 s without a
# message, on every open screen, for one phone in a tunnel (measured 22 Dec 2026).
MOMENT_SEC = 0.1
MAX_BEHIND = 100           # messages; further behind than that, a new connection and its hello are quicker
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
        # The dashboards that are not up to date, each with what it is to be sent next (see _catch_up()).
        self._behind: dict[WebSocket, deque[str]] = {}
        self._side: set[asyncio.Task] = set()             # sending, catching up, closing: kept so they are not collected
        self._lock = asyncio.Lock()
        self._task: asyncio.Task | None = None
        self._last_rev: tuple = ("", -1)
        self._last_event_id = 0
        self._last_status: str = ""
        self._status_sent_at = 0.0
        self._error_logged_at = float("-inf")
        self._watch: sqlite3.Connection | None = None     # used only on the event loop's thread
        self._version: int | None = None
        self._wake: asyncio.Event | None = None           # set by connect() and _heard(); made in start()
        folder, name = os.path.split(os.path.realpath(db.path))
        self._folder, self._log_name = folder, f"{name}-wal"
        self._log_watch = FileWatch(self._heard)
        self._written = False                             # a write was reported and not looked into yet
        self._written_at = float("-inf")

    async def start(self) -> None:
        self._last_event_id = max((e["id"] for e in self.db.events(limit=1)), default=0)
        self._wake = asyncio.Event()
        self._task = asyncio.create_task(self._poll(), name="meridian-hub")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        for task in list(self._side):
            task.cancel()
        self._log_watch.close()
        self._close_watch()

    def _close_watch(self) -> None:
        if self._watch is not None:
            with contextlib.suppress(Exception):
                self._watch.close()
            self._watch = None

    def _changed(self) -> bool | None:
        """Whether anything was committed to the database, by any connection in any process, since the
        last call. None when SQLite cannot say (busy, or no file behind this database): the caller then
        reads on its own schedule. Runs on the event loop's thread: it takes no lock and never waits
        (busy_timeout 0), so it cannot hold the loop up."""
        try:
            if self._watch is None:
                self._watch = sqlite3.connect(str(self.db.path), isolation_level=None)
                self._watch.execute("PRAGMA busy_timeout=0")
            version = self._watch.execute("PRAGMA data_version").fetchone()[0]
        except Exception:
            self._close_watch()
            return None
        changed = version != self._version
        self._version = version
        return changed

    def _heard(self, _folder: str, name: str, _finished: bool) -> None:
        """The kernel's report of a write in the database's folder. No name: reports were lost."""
        if name and name != self._log_name:
            return
        self._written, self._written_at = True, time.monotonic()
        self._wake.set()

    async def _look(self) -> bool | None:
        """_changed(), asked again for a moment when a write has been reported (SETTLE_PAUSES says why)."""
        changed = self._changed()
        if self._written:
            self._written = False
            for pause in SETTLE_PAUSES:
                if changed is not False:
                    break
                await asyncio.sleep(pause)
                changed = self._changed()
        return changed

    async def connect(self, ws: WebSocket) -> None:
        # The hello (the full state) goes first, and what is broadcast while it is on its way follows it,
        # newer: the state is read, and the socket joins, under the lock broadcasts take. Joined before the
        # hello was built, a busy server sent a status first and the hello then replaced it with older
        # figures (seen 21 Nov 2026 under load). The hello itself is sent without the lock: a socket that
        # did not take it held up every other dashboard for up to 10 s.
        # The heartbeat is announced so the dashboard can tell a silent, dead
        # socket (a phone back from the background) from a quiet one.
        async with self._lock:
            state = await self._full_state()
            if not self.clients and state["events"]:
                # With no dashboard open the lines were not followed: go on from this hello, not from there.
                self._last_event_id = state["events"][-1]["id"]
            self._behind[ws] = deque()
            self.clients.add(ws)
            if self._wake is not None:
                self._wake.set()                          # the loop may be resting with no one to send to
        try:
            hello = {"type": "hello", "heartbeat": HEARTBEAT_SECONDS, "data": state}
            await asyncio.wait_for(ws.send_text(json.dumps(hello, default=str)), timeout=HELLO_TIMEOUT_SEC)
            await self._catch_up(ws)
        except BaseException:
            await self.disconnect(ws)
            raise

    async def disconnect(self, ws: WebSocket) -> None:
        self.clients.discard(ws)
        self._behind.pop(ws, None)

    def _read_full_state(self) -> dict:
        snapshot = self.db.kv_get(self.snapshot_key(), None)
        status = self.status_provider()
        events = self.db.events(60)
        return {"snapshot": snapshot, "status": status, "events": redact_events(list(reversed(events)))}

    async def _full_state(self) -> dict:
        # One trip to a worker thread for the whole hello (it was four, one after another).
        return await asyncio.to_thread(self._read_full_state)

    async def broadcast(self, message: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self.clients)
        if not targets:
            return
        text = json.dumps(message, default=str)      # encoded once, whatever the number of dashboards
        sends: dict[asyncio.Task, WebSocket] = {}
        for ws in targets:
            if (missed := self._behind.get(ws)) is not None:
                missed.append(text)
            else:
                sends[self._aside(self._deliver(ws, text))] = ws
        if not sends:
            return
        done, slow = await asyncio.wait(sends, timeout=MOMENT_SEC)
        for task in slow:
            if (ws := sends[task]) in self.clients:       # it may have left meanwhile
                self._behind[ws] = deque()
                self._aside(self._catch_up(ws, task))
        for task in done:
            if not task.result():
                await self._drop(sends[task])

    @staticmethod
    async def _deliver(ws: WebSocket, text: str) -> bool:
        try:
            await asyncio.wait_for(ws.send_text(text), timeout=SEND_TIMEOUT_SEC)
            return True
        except asyncio.CancelledError:
            raise
        except Exception:                             # closed, broken, or too slow to take it
            return False

    async def _catch_up(self, ws: WebSocket, sending: asyncio.Task | None = None) -> None:
        """Send one dashboard what was broadcast while it was busy with an earlier message, in order. After
        that it is sent to with the others again."""
        ok = sending is None or await sending
        while ok and (missed := self._behind.get(ws)):
            ok = len(missed) <= MAX_BEHIND and await self._deliver(ws, missed.popleft())
        if ok:
            self._behind.pop(ws, None)
        else:
            await self._drop(ws)

    async def _drop(self, ws: WebSocket) -> None:
        """Off the list, and closed so that its read loop (app/routers/ws.py) ends and the browser reconnects.
        Nobody waits for the close: a socket that is not reading takes its time over that too."""
        if ws not in self.clients:
            return
        await self.disconnect(ws)

        async def close() -> None:
            with contextlib.suppress(Exception):
                await asyncio.wait_for(ws.close(), timeout=1.0)

        self._aside(close())

    def _aside(self, work: Coroutine) -> asyncio.Task:
        task = asyncio.create_task(work)
        self._side.add(task)
        task.add_done_callback(self._side.discard)
        return task

    def _read_tick(self) -> tuple:
        """One second's reads, on a worker thread: the snapshot's (key, revision), the snapshot
        itself only when that moved, new events, and the status with its comparison text."""
        key = self.snapshot_key()
        rev = (key, self.db.kv_rev(key))
        snap = self.db.kv_get(key, None) if rev != self._last_rev else None
        new_events = self._new_events()
        status = self.status_provider()
        return rev, snap, new_events, status, json.dumps(stable_status(status), default=str, sort_keys=True)

    def _new_events(self) -> list[dict]:
        """The next journal lines, oldest first, as they are sent. On a worker thread."""
        return redact_events(self.db.events_after(self._last_event_id, LINES_PER_MESSAGE))

    async def _tick(self) -> bool:
        """Read and push whatever is new. True when anything was sent."""
        sent = False
        # Every database read of the tick in one trip to a worker thread.
        rev, snap, new_events, status, encoded = await asyncio.to_thread(self._read_tick)
        if rev != self._last_rev:
            self._last_rev = rev
            if snap:
                await self.broadcast({"type": "snapshot", "data": snap})
                sent = True

        while new_events:
            self._last_event_id = new_events[-1]["id"]
            await self.broadcast({"type": "events", "data": new_events})
            sent = True
            if len(new_events) < LINES_PER_MESSAGE:
                break
            new_events = await asyncio.to_thread(self._new_events)

        due = time.monotonic() - self._status_sent_at >= STATUS_REFRESH_SECONDS
        # None: the feed process before the API has published one (app/feed.py). Nothing
        # is sent rather than a blank that would wipe the dashboard's status.
        if status is not None and (encoded != self._last_status or due):
            self._last_status = encoded
            self._status_sent_at = time.monotonic()
            await self.broadcast({"type": "status", "data": status})
            sent = True
        return sent

    async def _poll(self) -> None:
        last_read = float("-inf")
        last_sent = time.monotonic()
        while True:
            again = False                                 # look again in CHECK_SECONDS, whatever is reported
            self._wake.clear()                            # a report or a connection from here on cuts the rest short
            try:
                if self.clients:
                    changed = await self._look()
                    now = time.monotonic()
                    again = changed is None
                    # A commit: read now. SQLite cannot say: read every 0.1 s, as before this check.
                    # Neither: read once a second all the same (a status that lives outside the database).
                    if changed or (changed is None and now - last_read >= 0.1) or now - last_read >= POLL_SECONDS:
                        last_read, again = now, True
                        if await self._tick():
                            last_sent = time.monotonic()
                    if time.monotonic() - last_sent >= HEARTBEAT_SECONDS:
                        last_sent = time.monotonic()
                        await self.broadcast({"type": "ping", "ts": time.time()})
            except asyncio.CancelledError:
                raise
            except Exception:
                # The feed carries on at the next check; the cause is written down, once a minute at most.
                now = time.monotonic()
                if now - self._error_logged_at >= _ERROR_LOG_SEC:
                    self._error_logged_at = now
                    log.exception("live feed: a poll failed; retrying")
                last_read = time.monotonic()      # a failing read is retried on the slow schedule, not 50 times a second
            await self._rest(again, min(last_read + POLL_SECONDS, last_sent + HEARTBEAT_SECONDS))

    async def _rest(self, again: bool, due: float) -> None:
        """Until the next look: with no dashboard, until one connects (IDLE_CHECK_SECONDS at most); with one,
        until a write is reported, or the next read or heartbeat is ``due``, QUIET_CHECK_SECONDS at most."""
        if not self.clients:                              # no await since: connect() cannot slip in
            self._log_watch.follow(())
            await self._woken(IDLE_CHECK_SECONDS)
        elif again or not self._log_watch.follow((self._folder,)):
            await asyncio.sleep(CHECK_SECONDS)
            # A commit is written in several pieces, each reported: what was reported a while ago is
            # complete by now, and the look that follows covers it.
            if time.monotonic() - self._written_at > CHECK_SECONDS / 2:
                self._written = False
        else:
            await self._woken(min(QUIET_CHECK_SECONDS, max(0.001, due - time.monotonic())))

    async def _woken(self, seconds: float) -> None:
        with contextlib.suppress(asyncio.TimeoutError):
            await asyncio.wait_for(self._wake.wait(), timeout=seconds)
