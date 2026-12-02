"""The owner's backtests, imported as trades, to put beside live trading day by day.

A backtest arrives as CSV or JSON: one row per trade with its date, entry and exit
times, prices, quantity, P&L and exit reason. Every import is checked first (a dry
run returns what would be stored, every error by row, and the day-by-day totals)
and stored only when it has no errors, with a name and a note of where it came from.

The desk never makes a backtest up: what is stored is exactly the rows the owner
gave, and nothing here changes a trading setting or reaches a program.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import threading
from datetime import date

from engine.clock import now_ist

MAX_BYTES = 1_800_000       # the dashboard relay takes request bodies up to 2 MB
MAX_ROWS = 20_000
MAX_LISTED = 100          # errors and warnings returned per import
SESSION_FROM, SESSION_TO = "09:00", "15:35"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS backtests (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    source_note  TEXT NOT NULL DEFAULT '',
    created_ts   TEXT NOT NULL,
    created_by   TEXT,
    format       TEXT,
    sha256       TEXT NOT NULL,
    trades_count INTEGER NOT NULL,
    first_day    TEXT,
    last_day     TEXT,
    net          REAL,
    trades       TEXT NOT NULL
);
"""

ALIASES = {
    "date": ("date", "day", "session_date", "trade_date"),
    "entry_time": ("entry_time", "entry", "entry_ts", "time_in", "in_time", "buy_time", "entry_datetime"),
    "exit_time": ("exit_time", "exit", "exit_ts", "time_out", "out_time", "sell_time", "exit_datetime"),
    "entry_price": ("entry_price", "entry_prem", "entry_premium", "buy_price", "price_in"),
    "exit_price": ("exit_price", "exit_prem", "exit_premium", "sell_price", "price_out"),
    "qty": ("qty", "quantity"),
    "pnl": ("pnl", "p&l", "p_l", "net", "net_pnl", "profit", "pl"),
    "reason": ("reason", "exit_reason"),
    "side": ("side", "right", "option_type"),
    "strike": ("strike",),
    "lots": ("lots",),
}
REQUIRED = ("date", "entry_time", "exit_time", "entry_price", "exit_price", "qty", "pnl")

_ready: set[str] = set()
_lock = threading.Lock()


class ImportRefused(ValueError):
    """The file as a whole cannot be read (too big, not CSV/JSON, no rows)."""


def ensure(db) -> None:
    k = str(getattr(db, "path", id(db)))
    if k in _ready:
        return
    with db.conn() as c:
        c.executescript(_SCHEMA)
    with _lock:
        _ready.add(k)


# ── reading the file ─────────────────────────────────────────────────────────

def _norm(h: str) -> str:
    return re.sub(r"[\s\-/]+", "_", str(h or "").strip().lower())


def _canon(row: dict) -> dict:
    by = {_norm(k): v for k, v in row.items() if k is not None}
    out = {}
    for field, names in ALIASES.items():
        for n in names:
            if n in by and by[n] not in (None, ""):
                out[field] = by[n]
                break
    return out


def detect_format(content: str) -> str:
    head = content.lstrip()[:1]
    return "json" if head in ("[", "{") else "csv"


def raw_rows(content: str, fmt: str = "auto") -> tuple[str, list[dict]]:
    if len(content.encode("utf-8", "ignore")) > MAX_BYTES:
        raise ImportRefused(f"the file is over {MAX_BYTES / 1_000_000:.1f} MB: split it into two imports")
    fmt = detect_format(content) if fmt == "auto" else fmt
    if fmt == "json":
        try:
            data = json.loads(content)
        except ValueError as e:
            raise ImportRefused(f"not valid JSON: {e.msg} (line {e.lineno})") from None
        if isinstance(data, dict):
            data = data.get("trades")
        if not isinstance(data, list) or not all(isinstance(r, dict) for r in data):
            raise ImportRefused("JSON must be a list of trades, or {\"trades\": [...]}, each an object")
        rows = data
    elif fmt == "csv":
        try:
            reader = csv.DictReader(io.StringIO(content.lstrip("﻿")))
            rows = list(reader)
        except csv.Error as e:
            raise ImportRefused(f"not readable as CSV: {e}") from None
        if not reader.fieldnames:
            raise ImportRefused("the CSV has no header row")
    else:
        raise ImportRefused("format must be csv, json or auto")
    if not rows:
        raise ImportRefused("no trades in the file")
    if len(rows) > MAX_ROWS:
        raise ImportRefused(f"{len(rows):,} trades: at most {MAX_ROWS:,} per import")
    return fmt, rows


def _num(v) -> float | None:
    if isinstance(v, bool):
        return None
    try:
        x = float(str(v).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def _split_time(v) -> tuple[str | None, str | None]:
    """'10:05' / '10:05:30' / '2026-06-01 10:05' / '2026-06-01T10:05:30' -> (date or None, 'HH:MM[:SS]' or None)."""
    s = str(v or "").strip().replace("T", " ")
    m = re.fullmatch(r"(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}):(\d{2})(?::(\d{2}))?", s)
    if not m:
        return None, None
    hh, mm, ss = int(m.group(2)), int(m.group(3)), m.group(4)
    if hh > 23 or mm > 59 or (ss is not None and int(ss) > 59):
        return m.group(1), None
    return m.group(1), f"{hh:02d}:{mm:02d}" + (f":{ss}" if ss else "")


def validate(rows: list[dict], today: date | None = None) -> tuple[list[dict], list[dict], list[dict]]:
    """(trades, errors, warnings). Row numbers count trades from 1 (a CSV's header is not a row)."""
    today = today or now_ist().date()
    trades, errors, warnings = [], [], []
    seen: dict[tuple, int] = {}

    def err(i, field, msg):
        errors.append({"row": i, "field": field, "message": msg})

    for i, raw in enumerate(rows, start=1):
        r = _canon(raw)
        bad = len(errors)
        for f in REQUIRED:
            if f not in r:
                err(i, f, f"{f.replace('_', ' ')} is missing")
        if len(errors) > bad:
            continue
        d_entry, t_in = _split_time(r["entry_time"])
        d_exit, t_out = _split_time(r["exit_time"])
        day_s = str(r["date"]).strip()[:10] or d_entry
        try:
            day = date.fromisoformat(day_s)
        except ValueError:
            err(i, "date", f"'{r['date']}' is not a date (YYYY-MM-DD)")
            continue
        if day > today:
            err(i, "date", f"{day} is in the future")
        if t_in is None:
            err(i, "entry_time", f"'{r['entry_time']}' is not a time (HH:MM)")
        if t_out is None:
            err(i, "exit_time", f"'{r['exit_time']}' is not a time (HH:MM)")
        if t_in and not (SESSION_FROM <= t_in[:5] <= SESSION_TO):
            err(i, "entry_time", f"{t_in} is outside market hours")
        if t_out and not (SESSION_FROM <= t_out[:5] <= SESSION_TO):
            err(i, "exit_time", f"{t_out} is outside market hours")
        if d_entry and d_entry != day.isoformat():
            err(i, "entry_time", f"entry date {d_entry} is not the trade's date {day}")
        if d_exit and d_exit != day.isoformat():
            warnings.append({"row": i, "message": f"sold on {d_exit}, a different day: counted on {day}"})
        elif t_in and t_out and t_out < t_in:
            err(i, "exit_time", f"exit {t_out} is before entry {t_in}")
        entry, exit_, pnl = _num(r["entry_price"]), _num(r["exit_price"]), _num(r["pnl"])
        qty = _num(r["qty"])
        if entry is None or entry <= 0:
            err(i, "entry_price", f"'{r['entry_price']}' is not a price above zero")
        if exit_ is None or exit_ < 0:
            err(i, "exit_price", f"'{r['exit_price']}' is not a price")
        if qty is None or qty <= 0 or qty != int(qty):
            err(i, "qty", f"'{r['qty']}' is not a whole quantity above zero")
        if pnl is None:
            err(i, "pnl", f"'{r['pnl']}' is not a number")
        if len(errors) > bad:
            continue
        qty_i = int(qty)
        gross = (exit_ - entry) * qty_i
        if abs(pnl - gross) > max(500.0, 0.10 * abs(gross)):
            warnings.append({"row": i, "message": f"P&L {pnl:,.2f} is far from (exit - entry) x qty = {gross:,.2f}: "
                                                  "check the quantity, or that it is the trade's own P&L"})
        if day.weekday() >= 5:
            warnings.append({"row": i, "message": f"{day} is a {day.strftime('%A')}"})
        if "reason" not in r:
            warnings.append({"row": i, "message": "no exit reason"})
        side = str(r.get("side") or "").strip().upper() or None
        t = {"date": day.isoformat(), "entry_time": t_in, "exit_time": t_out, "entry_price": round(entry, 2),
             "exit_price": round(exit_, 2), "qty": qty_i, "pnl": round(pnl, 2),
             "reason": str(r.get("reason") or "").strip()[:60] or None,
             "side": side if side in ("CE", "PE", "C", "P", "CALL", "PUT") else None,
             "strike": int(_num(r["strike"])) if _num(r.get("strike")) else None}
        key = (t["date"], t_in, t_out, t["entry_price"], t["exit_price"], qty_i)
        if key in seen:
            warnings.append({"row": i, "message": f"the same trade as row {seen[key]}"})
        else:
            seen[key] = i
        trades.append(t)
    return trades, errors, warnings


def daily(trades: list[dict]) -> list[dict]:
    by: dict[str, dict] = {}
    for t in trades:
        d = by.setdefault(t["date"], {"day": t["date"], "trades": 0, "net": 0.0})
        d["trades"] += 1
        d["net"] += t["pnl"]
    return [{**d, "net": round(d["net"], 2)} for d in sorted(by.values(), key=lambda d: d["day"])]


def summary(trades: list[dict]) -> dict:
    days = daily(trades)
    wins = sum(1 for t in trades if t["pnl"] > 0)
    net = round(sum(t["pnl"] for t in trades), 2)
    return {"trades": len(trades), "days": len(days), "first_day": days[0]["day"] if days else None,
            "last_day": days[-1]["day"] if days else None, "net": net, "wins": wins,
            "losses": sum(1 for t in trades if t["pnl"] < 0),
            "win_rate": round(wins / len(trades), 4) if trades else None,
            "average": round(net / len(trades), 2) if trades else None}


def preview(content: str, fmt: str = "auto", today: date | None = None) -> dict:
    """Everything an import would store, and why it cannot be stored if it cannot."""
    fmt, rows = raw_rows(content, fmt)
    trades, errors, warnings = validate(rows, today)
    return {
        "format": fmt, "rows": len(rows), "valid": len(trades), "ok": not errors and bool(trades),
        "errors": errors[:MAX_LISTED], "error_count": len(errors),
        "warnings": warnings[:MAX_LISTED], "warning_count": len(warnings),
        "sample": trades[:10], "summary": summary(trades), "daily": daily(trades),
        "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "_trades": trades,
    }


# ── stored backtests ─────────────────────────────────────────────────────────

def save(db, name: str, source_note: str, fmt: str, sha: str, trades: list[dict], by: str) -> int:
    ensure(db)
    s = summary(trades)
    with db.conn() as c:
        cur = c.execute(
            """INSERT INTO backtests(name, source_note, created_ts, created_by, format, sha256, trades_count,
                   first_day, last_day, net, trades) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (name, source_note, now_ist().isoformat(timespec="seconds"), by, fmt, sha, len(trades),
             s["first_day"], s["last_day"], s["net"], json.dumps(trades, separators=(",", ":"))))
    return int(cur.lastrowid)


def find_sha(db, sha: str) -> dict | None:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT id, name FROM backtests WHERE sha256 = ?", (sha,)).fetchone()
    return dict(r) if r else None


_META = "id, name, source_note, created_ts, created_by, format, trades_count, first_day, last_day, net"


def listing(db) -> list[dict]:
    ensure(db)
    with db.conn() as c:
        return [dict(r) for r in c.execute(f"SELECT {_META} FROM backtests ORDER BY id DESC")]


def get(db, backtest_id: int) -> dict | None:
    ensure(db)
    with db.conn() as c:
        r = c.execute(f"SELECT {_META}, trades FROM backtests WHERE id = ?", (int(backtest_id),)).fetchone()
    if not r:
        return None
    out = dict(r)
    out["trades"] = json.loads(out["trades"])
    out["summary"] = summary(out["trades"])
    out["daily"] = daily(out["trades"])
    return out


def delete(db, backtest_id: int) -> bool:
    ensure(db)
    with db.conn() as c:
        return (c.execute("DELETE FROM backtests WHERE id = ?", (int(backtest_id),)).rowcount or 0) > 0


def live_daily(db, algo_id: str | None = None) -> list[dict]:
    """Real-money trades' net per day, Angel's figures where reconciled (as the blotter shows them)."""
    from app import ledger

    sql = "SELECT * FROM trades WHERE mode = 'live' AND exit_ts IS NOT NULL"
    args: list = []
    if algo_id:
        sql += " AND algo_id = ?"
        args.append(algo_id)
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(sql + " ORDER BY entry_ts", args)]
    by: dict[str, dict] = {}
    for t in ledger.reconcile(db, rows):
        net = t.get("net_angel") if t.get("net_angel") is not None else t.get("net")
        if net is None:
            continue
        d = by.setdefault(str(t["session_date"]), {"day": str(t["session_date"]), "trades": 0, "net": 0.0})
        d["trades"] += 1
        d["net"] += float(net)
    return [{**d, "net": round(d["net"], 2)} for d in sorted(by.values(), key=lambda d: d["day"])]


def compare(db, backtest_id: int, algo_id: str | None = None) -> dict | None:
    """Live against the backtest, day by day, over the days both cover."""
    bt = get(db, backtest_id)
    if bt is None:
        return None
    live = live_daily(db, algo_id)
    meta = {k: bt[k] for k in ("id", "name", "source_note", "created_ts", "trades_count", "first_day", "last_day", "net")}
    if not live or not bt["daily"]:
        return {"backtest": meta, "days": [], "overlap": None, "totals": None,
                "note": "No real-money trades yet to compare." if not live else "The backtest has no trades."}
    start = max(live[0]["day"], bt["daily"][0]["day"])
    end = min(live[-1]["day"], bt["daily"][-1]["day"])
    if start > end:
        return {"backtest": meta, "days": [], "overlap": None, "totals": None,
                "note": f"The backtest runs {bt['daily'][0]['day']} to {bt['daily'][-1]['day']} and live trading "
                        f"{live[0]['day']} to {live[-1]['day']}: no day in common."}
    lv = {d["day"]: d for d in live if start <= d["day"] <= end}
    bv = {d["day"]: d for d in bt["daily"] if start <= d["day"] <= end}
    days, cum_l, cum_b = [], 0.0, 0.0
    for day in sorted(set(lv) | set(bv)):
        lt, b = lv.get(day), bv.get(day)
        cum_l += lt["net"] if lt else 0.0
        cum_b += b["net"] if b else 0.0
        days.append({"day": day, "live": lt["net"] if lt else None, "live_trades": lt["trades"] if lt else 0,
                     "backtest": b["net"] if b else None, "backtest_trades": b["trades"] if b else 0,
                     "difference": round((lt["net"] if lt else 0.0) - (b["net"] if b else 0.0), 2),
                     "live_cumulative": round(cum_l, 2), "backtest_cumulative": round(cum_b, 2)})
    both = [d for d in days if d["live"] is not None and d["backtest"] is not None]
    same_sign = sum(1 for d in both if (d["live"] > 0) == (d["backtest"] > 0))
    return {
        "backtest": meta, "days": days, "overlap": {"from": start, "to": end},
        "totals": {"live": round(cum_l, 2), "backtest": round(cum_b, 2), "difference": round(cum_l - cum_b, 2),
                   "days_both": len(both), "days_live_only": sum(1 for d in days if d["backtest"] is None),
                   "days_backtest_only": sum(1 for d in days if d["live"] is None),
                   "same_direction_days": same_sign},
        "note": None,
    }

