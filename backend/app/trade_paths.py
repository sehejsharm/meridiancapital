"""Every trade's price path, stored once it closes.

For each closed trade (the program's included) the desk keeps:

* ``option`` — the contract's prices from entry to exit, as finely as they were recorded:
  the program's own readings every few seconds when it held the trade, else one price a
  minute (Angel's after-close candles, or the option chain the program published);
* ``spot`` — NIFTY's minute closes over the same window;
* ``minutes`` — the contract's one-minute prices from the entry minute on, running past the
  exit to 15:09 when the source has them, for replaying exit rules on the trade.

Where each piece came from is stored beside it (``*_source``) with how much of the window it
covers, so a screen can say "the program's own readings, 100% of minutes" or "no prices kept".

Sources are asked through app/marketdata (ProgramFeed → RecordedBars → ...): nothing here asks
Angel for anything. Paths are captured by the upkeep clock within seconds of a trade being
recorded, past trades are backfilled the same way from whatever was kept, and a recent trade's
path is rebuilt when better data arrives (the after-close candles). Display and research only.
"""

from __future__ import annotations

import json
import threading
from datetime import date, timedelta

from app import marketdata
from app.marketdata.base import Contract, coverage, hms
from engine.clock import now_ist

LAST_BAR = "15:09"           # the research harness's last minute (app/research.py)
SESSION_END = "15:30:00"
PENDING_BATCH = 40           # trades captured per upkeep tick (a backfill of 3,000 takes ~25 minutes)
REFRESH_DAYS = 3             # recent trades are rebuilt when better data arrives
REFRESH_EVERY_SEC = 300.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS trade_paths (
    trade_id          INTEGER PRIMARY KEY,
    algo_id           TEXT,
    session_date      TEXT NOT NULL,
    entry_ts          TEXT,
    exit_ts           TEXT,
    option_source     TEXT,
    option_resolution TEXT,
    option_coverage   REAL,
    option_points     INTEGER NOT NULL DEFAULT 0,
    spot_source       TEXT,
    spot_coverage     REAL,
    minutes_source    TEXT,
    minutes_complete  INTEGER NOT NULL DEFAULT 0,
    inputs            TEXT,
    path              TEXT NOT NULL,
    minutes           TEXT NOT NULL DEFAULT '[]',
    captured_ts       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trade_paths_day ON trade_paths(session_date);
"""

_ready: set[str] = set()
_lock = threading.Lock()
_minutes_cache: dict[tuple[str, int], dict | None] = {}
MINUTES_CACHE = 4000


def _key(db) -> str:
    return str(getattr(db, "path", id(db)))


def ensure(db) -> None:
    k = _key(db)
    if k in _ready:
        return
    with db.conn() as c:
        c.executescript(_SCHEMA)
    with _lock:
        _ready.add(k)


# ── building one path ────────────────────────────────────────────────────────

def _window(trade: dict) -> tuple[str, str, str] | None:
    day = str(trade.get("session_date") or str(trade.get("entry_ts") or "")[:10])
    entry, exit_ = hms(trade.get("entry_ts")), hms(trade.get("exit_ts"))
    if not day or not entry or not exit_:
        return None
    if str(trade.get("exit_ts") or "")[:10] not in ("", day):
        exit_ = SESSION_END           # sold on a later day: the entry day's path runs to its close
    return day, entry, max(entry, exit_)


def build(db, trade: dict) -> dict | None:
    """The trade's path from what was recorded; None for an open trade."""
    w = _window(trade)
    if w is None:
        return None
    day, entry, exit_ = w
    contract = Contract.of(trade)
    option = marketdata.option_series(db, contract, day, entry, exit_)
    opt_pts = [[t, round(p, 2)] for t, p in (option.points if option else []) if entry[:5] <= t[:5] <= exit_[:5]]
    minutes = marketdata.option_series(db, contract, day, entry[:5] + ":00", LAST_BAR + ":59")
    by_min: dict[str, float] = {}
    for t, p in (minutes.points if minutes else []):
        by_min[t[:5]] = round(p, 2)          # the last price of each minute is its close
    min_pts = sorted(by_min.items())
    spot = marketdata.index_minutes(db, day, entry[:5], exit_[:5])
    spot_pts = [[t[:5], round(v, 2)] for t, v in (spot.points if spot else [])]
    return {
        "trade_id": trade.get("id"),
        "algo_id": trade.get("algo_id"),
        "session_date": day,
        "entry": entry, "exit": exit_,
        "option": opt_pts,
        "option_source": option.label if option and opt_pts else None,
        "option_provider": option.provider if option and opt_pts else None,
        "option_resolution": option.resolution if option and opt_pts else None,
        "option_coverage": coverage([(t, p) for t, p in opt_pts], entry, exit_),
        "spot": spot_pts,
        "spot_source": spot.label if spot and spot_pts else None,
        "spot_coverage": coverage([(t, v) for t, v in spot_pts], entry, exit_),
        "minutes": [list(x) for x in min_pts],
        "minutes_source": minutes.label if minutes and min_pts else None,
        "minutes_complete": bool(min_pts) and min_pts[-1][0] >= LAST_BAR and min_pts[-1][0] > exit_[:5],
    }


def _inputs(built: dict) -> str:
    return "|".join(str(x) for x in (built["option_source"], len(built["option"]), built["minutes_source"],
                                     len(built["minutes"]), built["spot_source"], len(built["spot"])))


def store(db, trade: dict, built: dict) -> None:
    ensure(db)
    path = {"option": built["option"], "spot": built["spot"], "entry": built["entry"], "exit": built["exit"],
            "option_provider": built["option_provider"]}
    with db.conn() as c:
        c.execute(
            """INSERT INTO trade_paths(trade_id, algo_id, session_date, entry_ts, exit_ts, option_source,
                   option_resolution, option_coverage, option_points, spot_source, spot_coverage, minutes_source,
                   minutes_complete, inputs, path, minutes, captured_ts)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(trade_id) DO UPDATE SET algo_id=excluded.algo_id, session_date=excluded.session_date,
                   entry_ts=excluded.entry_ts, exit_ts=excluded.exit_ts, option_source=excluded.option_source,
                   option_resolution=excluded.option_resolution, option_coverage=excluded.option_coverage,
                   option_points=excluded.option_points, spot_source=excluded.spot_source,
                   spot_coverage=excluded.spot_coverage, minutes_source=excluded.minutes_source,
                   minutes_complete=excluded.minutes_complete, inputs=excluded.inputs, path=excluded.path,
                   minutes=excluded.minutes, captured_ts=excluded.captured_ts""",
            (int(trade["id"]), trade.get("algo_id"), built["session_date"], trade.get("entry_ts"),
             trade.get("exit_ts"), built["option_source"], built["option_resolution"], built["option_coverage"],
             len(built["option"]), built["spot_source"], built["spot_coverage"], built["minutes_source"],
             1 if built["minutes_complete"] else 0, _inputs(built), json.dumps(path, separators=(",", ":")),
             json.dumps(built["minutes"], separators=(",", ":")), now_ist().isoformat(timespec="seconds")))
    with _lock:
        _minutes_cache.pop((_key(db), int(trade["id"])), None)


def capture(db, trade: dict) -> dict | None:
    """Build and store one closed trade's path. Returns the stored view, or None for an open trade."""
    built = build(db, trade)
    if built is None or trade.get("id") is None:
        return None
    store(db, trade, built)
    return get(db, int(trade["id"]))


# ── reading ──────────────────────────────────────────────────────────────────

def _row_view(r) -> dict:
    path = json.loads(r["path"] or "{}")
    return {
        "trade_id": r["trade_id"], "algo_id": r["algo_id"], "session_date": r["session_date"],
        "entry_ts": r["entry_ts"], "exit_ts": r["exit_ts"],
        "entry": path.get("entry"), "exit": path.get("exit"),
        "option": path.get("option") or [], "spot": path.get("spot") or [],
        "option_source": r["option_source"], "option_provider": path.get("option_provider"),
        "option_resolution": r["option_resolution"], "option_coverage": r["option_coverage"],
        "spot_source": r["spot_source"], "spot_coverage": r["spot_coverage"],
        "minutes": json.loads(r["minutes"] or "[]"), "minutes_source": r["minutes_source"],
        "minutes_complete": bool(r["minutes_complete"]), "captured_ts": r["captured_ts"],
    }


def get(db, trade_id: int) -> dict | None:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM trade_paths WHERE trade_id = ?", (int(trade_id),)).fetchone()
    return _row_view(r) if r else None


def for_trades(db, trade_ids: list[int]) -> dict[int, dict]:
    ensure(db)
    ids = [int(i) for i in trade_ids if i is not None]
    out: dict[int, dict] = {}
    with db.conn() as c:
        for i in range(0, len(ids), 500):
            chunk = ids[i:i + 500]
            for r in c.execute(f"SELECT * FROM trade_paths WHERE trade_id IN ({','.join('?' * len(chunk))})", chunk):
                out[int(r["trade_id"])] = _row_view(r)
    return out


def minutes_for(db, trade: dict) -> dict | None:
    """The stored one-minute prices of a trade (for the exit-rule replay), or None. Kept in memory: a
    report over a year of trades asks for every one of them on each visit."""
    tid = trade.get("id")
    if tid is None:
        return None
    k = (_key(db), int(tid))
    with _lock:
        if k in _minutes_cache:
            return _minutes_cache[k]
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT minutes, minutes_source, minutes_complete FROM trade_paths WHERE trade_id = ?",
                      (int(tid),)).fetchone()
    got = None
    if r and r["minutes_source"]:
        got = {"source": r["minutes_source"], "complete": bool(r["minutes_complete"]),
               "bars": [(m, float(p)) for m, p in json.loads(r["minutes"] or "[]")]}
    with _lock:
        if len(_minutes_cache) >= MINUTES_CACHE:
            _minutes_cache.clear()
        _minutes_cache[k] = got
    return got


def path_or_capture(db, trade: dict) -> dict | None:
    """The stored path; captured now if the trade closed and none is stored yet."""
    if trade.get("id") is None:
        return None
    got = get(db, int(trade["id"]))
    if got is None and trade.get("exit_ts"):
        got = capture(db, trade)
    return got


# ── the clock: capture on close, backfill, refresh ──────────────────────────

def capture_pending(db, limit: int = PENDING_BATCH) -> int:
    """Store the path of closed trades that have none yet, newest first. Returns how many were stored."""
    ensure(db)
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(
            """SELECT t.* FROM trades t LEFT JOIN trade_paths p ON p.trade_id = t.id
               WHERE t.exit_ts IS NOT NULL AND t.exit_ts != '' AND p.trade_id IS NULL
               ORDER BY t.id DESC LIMIT ?""", (limit,))]
    done = 0
    for t in rows:
        try:
            built = build(db, t)
            if built is not None:
                store(db, t, built)
                done += 1
        except Exception:      # one unreadable trade must not stop the rest
            continue
    return done


def refresh_recent(db, days: int = REFRESH_DAYS, today: date | None = None) -> int:
    """Rebuild the last few sessions' paths whose sources have grown (the after-close candles arrive
    after the trade is captured; a chain minute may land after the trade was recorded)."""
    ensure(db)
    since = ((today or now_ist().date()) - timedelta(days=days)).isoformat()
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(
            """SELECT t.*, p.inputs AS _inputs FROM trades t JOIN trade_paths p ON p.trade_id = t.id
               WHERE t.session_date >= ? AND t.exit_ts IS NOT NULL""", (since,))]
    changed = 0
    for t in rows:
        before = t.pop("_inputs", None)
        try:
            built = build(db, t)
        except Exception:
            continue
        if built is not None and _inputs(built) != before:
            store(db, t, built)
            changed += 1
    return changed


class Keeper:
    """Runs on the upkeep clock: new closes and the backfill every tick, refreshes every few minutes."""

    def __init__(self, db):
        self.db = db
        self._refreshed = 0.0

    def tick(self, now_ts: float) -> dict:
        stored = capture_pending(self.db)
        refreshed = 0
        if now_ts - self._refreshed >= REFRESH_EVERY_SEC:
            self._refreshed = now_ts
            refreshed = refresh_recent(self.db)
        return {"stored": stored, "refreshed": refreshed}


# ── how much is on record ────────────────────────────────────────────────────

def coverage_summary(db) -> dict:
    ensure(db)
    with db.conn() as c:
        closed = c.execute("SELECT COUNT(*) FROM trades WHERE exit_ts IS NOT NULL AND exit_ts != ''").fetchone()[0]
        rows = [dict(r) for r in c.execute(
            """SELECT option_source, option_resolution, option_coverage, spot_source, minutes_complete,
                      session_date FROM trade_paths""")]
    with_option = [r for r in rows if r["option_source"]]
    by_source: dict[str, int] = {}
    for r in with_option:
        by_source[r["option_source"]] = by_source.get(r["option_source"], 0) + 1
    return {
        "closed_trades": int(closed),
        "captured": len(rows),
        "pending": max(0, int(closed) - len(rows)),
        "with_option_prices": len(with_option),
        "full_window": sum(1 for r in with_option if (r["option_coverage"] or 0) >= marketdata.GOOD_COVERAGE),
        "tick_resolution": sum(1 for r in with_option if r["option_resolution"] == "tick"),
        "with_spot": sum(1 for r in rows if r["spot_source"]),
        "whole_day_minutes": sum(1 for r in rows if r["minutes_complete"]),
        "without_prices": len(rows) - len(with_option),
        "by_source": [{"source": k, "trades": v} for k, v in sorted(by_source.items(), key=lambda kv: -kv[1])],
        "first_day": min((r["session_date"] for r in with_option), default=None),
        "last_day": max((r["session_date"] for r in with_option), default=None),
    }
