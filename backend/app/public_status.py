"""The public status page's answer: coarse up / degraded / down, and nothing else.

Anyone may read it (docs/RUNBOOK.md, "Public status page"), so it carries no figure, no
algorithm name, no address, no version and no time stamp of anything the desk did: only a
word for each of three things and whether the market is open.

* ``api`` — the control plane answered and its database opened (slow: degraded).
* ``feed`` — in market hours, how fresh the newest market data is (a running program's
  snapshot or the option chain): fresh within ``FEED_UP_SEC`` is up, within
  ``FEED_DEGRADED_SEC`` degraded, older or none is down. Outside market hours there is no
  feed to judge: it reads ``up`` with ``market_open: false``, and the page says closed.
* ``backup`` — the last nightly backup's age and whether a copy left the machine
  (``app/backups.py``).

The answer is worked out at most every ``CACHE_SEC`` seconds whoever asks, and each caller is
limited to ``LIMIT_PER_MIN`` requests a minute (``Limiter``).
"""

from __future__ import annotations

import threading
import time
from collections import deque

from engine.clock import now_ist

FEED_UP_SEC = 30.0
FEED_DEGRADED_SEC = 120.0
DB_SLOW_MS = 500.0
BACKUP_UP_HOURS = 36.0          # the backup alert's own threshold (backups.BACKUP_STALE_HOURS)
BACKUP_DOWN_HOURS = 72.0
CACHE_SEC = 15.0
LIMIT_PER_MIN = 30
LEVELS = ("up", "degraded", "down")
COMPONENTS = ("api", "feed", "backup")


def worst(*levels: str) -> str:
    return max(levels, key=lambda v: LEVELS.index(v) if v in LEVELS else 2)


def market_open(db, now=None) -> bool:
    from shared.market_calendar import is_trading_day

    now = now or now_ist()
    try:
        holidays = {h["day"] for h in db.holidays()}
    except Exception:
        holidays = set()
    return is_trading_day(now.date(), holidays) and (9, 15) <= (now.hour, now.minute) < (15, 30)


def feed_age(db, fleet) -> float | None:
    """Seconds since the newest market data the desk holds: a running program's snapshot or the chain."""
    from app import market
    from engine.market_feed import K_CHAIN
    from shared.db import snapshot_key

    ages: list[float] = []
    try:
        running = [aid for aid, sup in fleet.all().items() if sup.state.running] if fleet is not None else []
    except Exception:
        running = []
    for aid in running:
        snap = db.kv_get(snapshot_key(aid), None) or {}
        age = market._age(snap.get("ts"))
        if age is not None:
            ages.append(max(0.0, age))
    chain = db.kv_get(K_CHAIN, None) or {}
    age = market._age(chain.get("ts"))
    if age is not None:
        ages.append(max(0.0, age))
    return min(ages) if ages else None


def grade_feed(age: float | None, is_open: bool) -> str:
    if not is_open:
        return "up"
    if age is None or age > FEED_DEGRADED_SEC:
        return "down"
    return "up" if age <= FEED_UP_SEC else "degraded"


def grade_api(db) -> str:
    started = time.perf_counter()
    try:
        with db.conn() as c:
            c.execute("SELECT 1").fetchone()
    except Exception:
        return "down"
    return "degraded" if (time.perf_counter() - started) * 1000.0 > DB_SLOW_MS else "up"


def grade_backup(db) -> str:
    from app import backups

    try:
        st = backups.status(db)
    except Exception:
        return "degraded"
    b = st.get("backup") or {}
    age = b.get("age_hours")
    if not b or age is None or age > BACKUP_DOWN_HOURS:
        return "down"
    level = "up" if age <= BACKUP_UP_HOURS else "degraded"
    if b.get("off_machine") != "ok":
        level = worst(level, "degraded")
    restore = st.get("restore_test") or {}
    if restore and not restore.get("ok"):
        level = worst(level, "degraded")
    return level


def compute(db, fleet, now=None) -> dict:
    is_open = market_open(db, now)
    components = {
        "api": grade_api(db),
        "feed": grade_feed(feed_age(db, fleet), is_open),
        "backup": grade_backup(db),
    }
    return {"status": worst(*components.values()), "components": components, "market_open": is_open}


class Cached:
    """The last answer, reused for ``ttl`` seconds whoever asks."""

    def __init__(self, ttl: float = CACHE_SEC, clock=time.monotonic):
        self.ttl = ttl
        self.clock = clock
        self._at = float("-inf")
        self._value: dict | None = None
        self._lock = threading.Lock()

    def get(self, make) -> dict:
        with self._lock:
            if self._value is not None and self.clock() - self._at < self.ttl:
                return self._value
        value = make()
        with self._lock:
            self._value, self._at = value, self.clock()
        return value

    def clear(self) -> None:
        with self._lock:
            self._value, self._at = None, float("-inf")


class Limiter:
    """At most ``per_min`` requests a minute per caller; returns seconds to wait when over. Bounded memory."""

    def __init__(self, per_min: int = LIMIT_PER_MIN, max_tracked: int = 5000, clock=time.monotonic):
        self.per_min = per_min
        self.max_tracked = max_tracked
        self.clock = clock
        self._hits: dict[str, deque] = {}
        self._lock = threading.Lock()

    def check(self, key: str) -> float | None:
        now = self.clock()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            while q and now - q[0] >= 60.0:
                q.popleft()
            if len(q) >= self.per_min:
                return max(1.0, 60.0 - (now - q[0]))
            q.append(now)
            if len(self._hits) > self.max_tracked:
                for k in [k for k, v in self._hits.items() if not v or now - v[-1] >= 60.0]:
                    self._hits.pop(k, None)
                while len(self._hits) > self.max_tracked:
                    self._hits.pop(next(iter(self._hits)))
        return None

    def clear(self) -> None:
        with self._lock:
            self._hits.clear()
