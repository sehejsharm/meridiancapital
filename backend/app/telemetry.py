"""The API's own measurements: one structured log line per request, and the figures the SLO section shows.

**Access log.** Every HTTP request writes one JSON line to the service log
(``journalctl -u meridian-api``, logger ``meridian.access``)::

    {"ts": "...", "level": "info", "event": "request", "request_id": "…", "method": "GET",
     "route": "/api/reliability/alerts", "group": "reliability", "status": 200,
     "duration_ms": 12.4, "db_ms": 3.1, "db_statements": 4, "principal": "owner"}

``route`` is the route *template* (``/api/algos/{algo_id}``), never the raw path or the query,
so no id, token or search text reaches the log; no header, body or address is written either.
Every string is passed through ``shared/redact.py`` all the same. ``principal`` is the kind of
caller (``owner``, ``operator``, ``investor`` or ``none``), never who. ``request_id`` is the answer's
``X-Request-ID``, made by the dashboard's relay: the browser, the relay's log and this line share it,
and so does a slow statement's line (``shared/db_watch.py``; ``db_ms`` is all of them together).

**SLO figures** (``slo``): availability (share of requests not answered 5xx), latency p50/p95/p99 per
route group over the last hour, the reads that had to queue for a slot, and feed freshness (share of
market-hours samples whose newest market data was fresh, sampled by the housekeeping loop). In memory
only: they restart with the API, which is what "the API's own metrics" can honestly say.
"""

from __future__ import annotations

import json
import logging
import re
import secrets
import threading
import time
from collections import deque

from shared.redact import redact

WINDOW_SEC = 3600.0
MAX_SAMPLES = 20_000          # requests kept across all groups (bounded memory)
FEED_SAMPLES = 2_000          # ~11 hours of 20-second samples
REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")
# Targets shown beside the measurements. Not owner-approved SLOs (D8 covers RPO/RTO only):
# a reference line so a bad hour is visible, changed here if the owner picks others.
TARGETS = {"availability_pct": 99.5, "p95_ms": 800.0, "feed_fresh_pct": 99.0}

access_log = logging.getLogger("meridian.access")

# FastAPI's own OpenTelemetry spans, metrics and logs, all off (app/main.py, app/feed_main.py). With nothing
# connected it still ran them for every request, taking OpenTelemetry's placeholder for a log receiver; and
# connected, it would send out full paths and queries, which app/tracing.py never does.
FRAMEWORK_OFF = {"tracing": False, "metrics": False, "logs": False}


def request_id(given: str | None) -> str:
    """The caller's X-Request-ID when it is a plain token, else a new one."""
    if given and REQUEST_ID.match(given):
        return given
    return secrets.token_hex(8)


def group_of(route: str) -> str:
    """The route group a template belongs to: the segment after /api (``/api/algos/{id}`` → ``algos``)."""
    parts = [p for p in route.split("/") if p]
    if not parts:
        return "root"
    if parts[0] == "api":
        return parts[1] if len(parts) > 1 and not parts[1].startswith("{") else "api"
    return parts[0] if not parts[0].startswith("{") else "other"


def log_line(**fields) -> str:
    """One JSON log line, every string redacted. Returns the line (written to ``meridian.access``)."""
    clean = {k: (redact(v) if isinstance(v, str) else v) for k, v in fields.items()}
    line = json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **clean},
                      separators=(",", ":"), default=str)
    return line


def _pct(sorted_values: list[float], q: float) -> float | None:
    if not sorted_values:
        return None
    k = min(len(sorted_values) - 1, max(0, int(round(q * (len(sorted_values) - 1)))))
    return round(sorted_values[k], 1)


class Metrics:
    """Requests and feed samples, in memory, for the last hour (requests) and the day (feed)."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self._requests: deque = deque(maxlen=MAX_SAMPLES)    # (ts, group, status, duration_ms)
        self._feed: deque = deque(maxlen=FEED_SAMPLES)       # (ts, fresh)
        self._queued: deque = deque(maxlen=MAX_SAMPLES)      # (ts, ms waited, turned away)
        self._lock = threading.Lock()
        self.started = clock()

    def record(self, group: str, status: int, duration_ms: float) -> None:
        with self._lock:
            self._requests.append((self.clock(), group, int(status), float(duration_ms)))

    def record_feed(self, fresh: bool) -> None:
        with self._lock:
            self._feed.append((self.clock(), bool(fresh)))

    def record_queued(self, waited_ms: float, turned_away: bool) -> None:
        """A read found every slot taken (app/main.py, RequestPath): how long it waited, and whether for nothing."""
        with self._lock:
            self._queued.append((self.clock(), float(waited_ms), bool(turned_away)))

    def slo(self, window_sec: float = WINDOW_SEC) -> dict:
        now = self.clock()
        with self._lock:
            reqs = [r for r in self._requests if now - r[0] <= window_sec]
            queued = [q for q in self._queued if now - q[0] <= window_sec]
            feed = [f for f in self._feed if now - f[0] <= 24 * 3600]
        groups: dict[str, list] = {}
        for _ts, g, status, ms in reqs:
            groups.setdefault(g, []).append((status, ms))
        rows = []
        for g, items in sorted(groups.items()):
            durations = sorted(ms for _s, ms in items)
            errors = sum(1 for s, _ in items if s >= 500)
            rows.append({"group": g, "requests": len(items), "errors": errors,
                         "availability_pct": round(100.0 * (len(items) - errors) / len(items), 2),
                         "p50_ms": _pct(durations, 0.50), "p95_ms": _pct(durations, 0.95),
                         "p99_ms": _pct(durations, 0.99)})
        total = len(reqs)
        failed = sum(1 for r in reqs if r[2] >= 500)
        all_ms = sorted(r[3] for r in reqs)
        fresh = sum(1 for _t, ok in feed if ok)
        return {
            "window_sec": int(window_sec),
            "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(max(self.started, now - window_sec))),
            "availability_pct": round(100.0 * (total - failed) / total, 2) if total else None,
            "requests": total, "errors": failed,
            "p50_ms": _pct(all_ms, 0.50), "p95_ms": _pct(all_ms, 0.95), "p99_ms": _pct(all_ms, 0.99),
            "groups": rows,
            "read_queue": {"waited": len(queued), "turned_away": sum(1 for q in queued if q[2]),
                           "longest_ms": round(max(q[1] for q in queued), 1) if queued else None},
            "feed": {"samples": len(feed), "fresh_pct": round(100.0 * fresh / len(feed), 2) if feed else None,
                     "last_fresh": feed[-1][1] if feed else None},
            "targets": dict(TARGETS),
        }

    def clear(self) -> None:
        with self._lock:
            self._requests.clear()
            self._feed.clear()
            self._queued.clear()


metrics = Metrics()


def sample_feed(db, fleet, now=None) -> bool | None:
    """One feed-freshness sample, in market hours only (None outside them). Called by the housekeeping loop."""
    from app import public_status

    if not public_status.market_open(db, now):
        return None
    age = public_status.feed_age(db, fleet)
    fresh = age is not None and age <= public_status.FEED_UP_SEC
    metrics.record_feed(fresh)
    return fresh
