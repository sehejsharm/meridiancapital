"""Which request each database statement was for, and how long it took.

One click can be followed from the browser to the statement it ran. Its answer carries an id (``X-Request-ID``);
the dashboard's relay and the API log that id (app/telemetry.py), with how long its statements took; and a slow
statement is logged here with it::

    journalctl -u meridian-api | grep "slow statement"

A statement is timed until the next one on its connection, or the end of its block, so reading its rows counts.
Only its text is logged: the values it was given never are, and what is quoted inside it is blanked."""

from __future__ import annotations

import contextvars
import logging
import re
import threading
import time

SLOW_MS = 250.0
TELL_AGAIN_SEC = 60.0          # one statement is logged this often at most, however often it is slow
MAX_TEXT = 300

log = logging.getLogger("meridian.db")
_QUOTED = re.compile(r"'(?:[^']|'')*'")
_told: dict[str, float] = {}
_lock = threading.Lock()


class Work:
    """What one request asked of the database: how many statements, and how long they took together."""

    __slots__ = ("request_id", "statements", "ms")

    def __init__(self, request_id: str):
        self.request_id, self.statements, self.ms = request_id, 0, 0.0


# The request being answered. A worker thread is given a copy of its request's context, so it holds there too;
# None in the desk's own loops.
request: contextvars.ContextVar[Work | None] = contextvars.ContextVar("meridian_db_work", default=None)


def book(sql: str, seconds: float) -> None:
    """One statement is over."""
    work, ms = request.get(), seconds * 1000.0
    if work is not None:
        work.statements += 1
        work.ms += ms
    if ms >= SLOW_MS:
        _tell(sql, ms, work.request_id if work is not None else "none")


def _tell(sql: str, ms: float, request_id: str) -> None:
    text = _QUOTED.sub("'…'", " ".join(str(sql).split()))[:MAX_TEXT]
    now = time.monotonic()
    with _lock:
        if now - _told.get(text, float("-inf")) < TELL_AGAIN_SEC:
            return
        if len(_told) >= 500:
            _told.clear()
        _told[text] = now
    log.warning("slow statement %.0f ms, request %s: %s", ms, request_id, text)
