"""What a standalone program is actually running, beside what the desk shows.

The Strategy page renders the built-in engine's parameters (engine/config.py,
Config #5 v3: take-profit 90 index points, break-even at +25%, trail from +35%)
and tells the operator every value there was fixed by the backtest. The program
placing the real-money trades is an uploaded file that carries its own
constants and never reads that form. On 6 Nov 2026 it logged, at startup,
break-even at +20%, a trail riding 20% behind the peak and no take-profit — the
page disagreed with the live program on three numbers and said nothing about it.

This reads the two things that describe a program's configuration:

* **running** — the parameter block the program prints at every startup
  ("PROFIT LADDER (per trade): ..."), read back out of the journal. That is what
  the process in memory is actually using.
* **code** — the same constants read out of the algorithm's active uploaded
  version (parsed, never imported or executed).

and compares them. They disagree when the process was started from an older
upload, or a value was changed in the code since — the live process and the
desk's idea of it have drifted, which the deck flags loudly.
"""

from __future__ import annotations

import ast
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from app import program_version
from engine import tuning

# Keys a program's configuration is described by, with how to show each. v18's two trail settings sit
# right after TRAIL_FRAC so the page reads the trail as one block.
KINDS: dict[str, str] = {}
for _p in tuning.PARAMS:
    KINDS[_p.key] = _p.kind
    if _p.key == "TRAIL_FRAC":
        KINDS.update({"TRAIL_START": "pct", "TRAIL_NARROW_MIN": "int"})
    if _p.key == "PER_TRADE_RISK_RS":  # v21: the cap grows with the lot ladder; both sit beside it
        KINDS.update({"PER_LOT_RISK_RS": "money", "RS_PER_LOT": "money", "PLAN_LOTS": "int", "FIRST_PART": "int"})
    if _p.key == "BE_TRIGGER":         # v25: the other lots of the trade, bought when it goes its way
        KINDS.update({"ADD_AT": "pct", "ADD_CUTOFF": "time", "ADD_STOP_SHARE": "pct"})
KINDS.update({"LATE_TP_AFTER_MIN": "int", "LATE_TP_FRAC": "pct", "RUNNER_AT": "pct", "RUNNER_FRAC": "pct",
              "FAILED_BRK_K": "float", "PDAY_K": "float", "PDAY_MIN_HELD": "int"})
LABELS: dict[str, str] = {p.key: p.label for p in tuning.PARAMS}
LABELS.update({"LATE_TP_AFTER_MIN": "Late take-profit after (min)", "LATE_TP_FRAC": "Late take-profit level",
               "RUNNER_AT": "Runner lock from", "RUNNER_FRAC": "Runner lock trail",
               # In the programs TRAIL_FRAC is the gain at which the trail switches on AND its distance behind
               # the best price (from v18: the distance it narrows to). "Trail start" read as v18's 27.5%.
               "TRAIL_FRAC": "Trail switches on at · final distance",
               "TRAIL_START": "Trail distance at entry (v18)",
               "TRAIL_NARROW_MIN": "Trail narrows to final by (min)",
               # v19: sell a loser when NIFTY closes back past the channel's far edge, or this many IV-sigmas
               # x sqrt(minutes held) against the breakout level
               "FAILED_BRK_K": "Failed-breakout exit, σ multiple (v19)",
               # v20: sell a loser when NIFTY closes back within this multiple of the 60-minute expected move of
               # the previous session's high (call) / low (put) it broke past, from this many minutes held
               "PDAY_K": "Previous-day level exit, buffer × 60-min move (v20)",
               "PDAY_MIN_HELD": "Previous-day level exit from (min held, v20)",
               # v21: one lot per RS_PER_LOT of balance; the per-trade rupee risk cap is PER_LOT_RISK_RS for each
               # lot of that ladder, never below PER_TRADE_RISK_RS
               "PER_LOT_RISK_RS": "Risk cap per ladder lot (v21; never below the per-trade cap)",
               "RS_PER_LOT": "Balance per lot (lot ladder)",
               # v25, "1 then 4": PLAN_LOTS lots per RS_PER_LOT in all, one in FIRST_PART of them bought first and the
               # others at +ADD_AT, at the next minute's open and not after ADD_CUTOFF. The stop for all of them then
               # never goes under this share of the way from the first price to the added one.
               "PLAN_LOTS": "Lots per step of the ladder, both buys (1 then 4)",
               "FIRST_PART": "First buy: one in this many of them (1 then 4)",
               "ADD_AT": "Other lots are bought at (1 then 4)",
               "ADD_CUTOFF": "Other lots: not after (1 then 4)",
               "ADD_STOP_SHARE": "Stop for all lots: share of the way to the added price (1 then 4)"})
_TIMES = ("ENTRY_START", "ENTRY_CUTOFF", "FORCE_CLOSE", "ADD_CUTOFF")

_PREFIX = re.compile(r"^\[\d{2}:\d{2}(?::\d{2})?\]\s*")
BLOCK_START = "PROFIT LADDER"
MAX_BLOCK_LINES = 30


def _rs(s: str) -> float:
    return float(s.replace(",", ""))


_LOG_RULES: list[tuple[re.Pattern, Any]] = [
    (re.compile(r"take-profit:\s*FIXED \+(\d+)"), lambda m: {"TARGET_PTS": int(m.group(1))}),
    (re.compile(r"take-profit:\s*(none|no all-day target)"), lambda m: {"TARGET_PTS": None}),
    (re.compile(r"break-even\s*:\s*at \+(\d+(?:\.\d+)?)%"), lambda m: {"BE_TRIGGER": float(m.group(1)) / 100}),
    (re.compile(r"trail\s*:\s*past \+(\d+(?:\.\d+)?)% gain"), lambda m: {"TRAIL_FRAC": float(m.group(1)) / 100}),
    # v18, same line: "...; v18: 27.5% at entry, narrowing to 20% by 180 min held"
    (re.compile(r"(\d+(?:\.\d+)?)% at entry, narrowing to \d+(?:\.\d+)?% by (\d+) min held"),
     lambda m: {"TRAIL_START": float(m.group(1)) / 100, "TRAIL_NARROW_MIN": int(m.group(2))}),
    (re.compile(r"late TP\s*:\s*from (\d+) min after entry, sell at \+(\d+(?:\.\d+)?)%"),
     lambda m: {"LATE_TP_AFTER_MIN": int(m.group(1)), "LATE_TP_FRAC": float(m.group(2)) / 100}),
    # v10: "runner lock: past +90% gain, stop rides 10% behind peak"
    (re.compile(r"runner lock\s*:\s*past \+(\d+(?:\.\d+)?)% gain, stop rides (\d+(?:\.\d+)?)%"),
     lambda m: {"RUNNER_AT": float(m.group(1)) / 100, "RUNNER_FRAC": float(m.group(2)) / 100}),
    (re.compile(r"hard stop\s*:\s*-(\d+(?:\.\d+)?)%"), lambda m: {"STOP_FRAC": float(m.group(1)) / 100}),
    # v19: "failed brk : v19: sell when NIFTY closes back past the channel's far edge, or 1 x IV-sigma x ..."
    (re.compile(r"failed brk\s*:\s*v19:.*?or (\d+(?:\.\d+)?) x IV-sigma"), lambda m: {"FAILED_BRK_K": float(m.group(1))}),
    (re.compile(r"failed brk\s*:\s*off"), lambda m: {"FAILED_BRK_K": None}),
    # v20: "prev day   : v20: sell when NIFTY closes back within 0.2 x the 60-min expected move ... from 5 min held"
    (re.compile(r"prev day\s*:\s*v20:.*?within (\d+(?:\.\d+)?) x the 60-min expected move.*?from (\d+) min held"),
     lambda m: {"PDAY_K": float(m.group(1)), "PDAY_MIN_HELD": int(m.group(2))}),
    (re.compile(r"prev day\s*:\s*off"), lambda m: {"PDAY_K": None, "PDAY_MIN_HELD": None}),
    (re.compile(r"rupee cap\s*:.*?Rs ([\d,]+(?:\.\d+)?)"), lambda m: {"PER_TRADE_RISK_RS": _rs(m.group(1))}),
    # v21, same line, read after the rule above so its floor wins: "rupee cap  : v21: Rs 6,000 per ladder lot,
    # never below Rs 9,000 (premium x lots x stop)"
    (re.compile(r"rupee cap\s*:\s*v21:\s*Rs ([\d,]+(?:\.\d+)?) per ladder lot, never below Rs ([\d,]+(?:\.\d+)?)"),
     lambda m: {"PER_LOT_RISK_RS": _rs(m.group(1)), "PER_TRADE_RISK_RS": _rs(m.group(2))}),
    (re.compile(r"lot ladder\s*:\s*1 lot per Rs ([\d,]+(?:\.\d+)?)"), lambda m: {"RS_PER_LOT": _rs(m.group(1))}),
    # v25: "lot ladder : v25: 2 lots per Rs 100,000 of balance in all (at least 2), 1 in 4 of them first | strike ..."
    (re.compile(r"lot ladder\s*:\s*v25:\s*(\d+) lots per Rs ([\d,]+(?:\.\d+)?) of balance in all.*?, 1 in (\d+) of them first"),
     lambda m: {"PLAN_LOTS": int(m.group(1)), "RS_PER_LOT": _rs(m.group(2)), "FIRST_PART": int(m.group(3))}),
    # v25: "added lots : v25: at +18% before 14:00 the other lots are bought at the next minute; the stop for all is
    # then at least 37.5% of the way from the first price to the added one"
    (re.compile(r"added lots\s*:\s*v25: at \+(\d+(?:\.\d+)?)% before (\d{2}:\d{2}) .*?at least (\d+(?:\.\d+)?)% of the way"),
     lambda m: {"ADD_AT": float(m.group(1)) / 100, "ADD_CUTOFF": m.group(2), "ADD_STOP_SHARE": float(m.group(3)) / 100}),
    (re.compile(r"daily kill\s*:.*?Rs ([\d,]+(?:\.\d+)?)"), lambda m: {"DAILY_LOSS_LIMIT_RS": _rs(m.group(1))}),
    (re.compile(r"weekly kill\s*:.*?Rs ([\d,]+(?:\.\d+)?)"), lambda m: {"WEEKLY_LOSS_LIMIT_RS": _rs(m.group(1))}),
    (re.compile(r"streak halt\s*:.*?after (\d+)"), lambda m: {"CONSEC_LOSS_HALT": int(m.group(1))}),
    (re.compile(r"profit lock\s*:.*?Rs ([\d,]+(?:\.\d+)?)"), lambda m: {"DAILY_PROFIT_LOCK_RS": _rs(m.group(1))}),
    (re.compile(r"trades/day\s*:\s*fixed (\d+)"), lambda m: {"MAX_TRADES_DAY": int(m.group(1))}),
    (re.compile(r"drawdown halt -(\d+(?:\.\d+)?)% from peak \| deploy (\d+(?:\.\d+)?)%/trade \| "
                r"position cap (\d+(?:\.\d+)?)% \| max (\d+) lots"),
     lambda m: {"MAX_DRAWDOWN_STOP": float(m.group(1)) / 100, "DEPLOY_FRACTION": float(m.group(2)) / 100,
                "PER_TRADE_EQUITY_CAP": float(m.group(3)) / 100, "MAX_LOTS": int(m.group(4))}),
    (re.compile(r"entries (\d{2}:\d{2})\s*[–-]\s*(\d{2}:\d{2}), flat by (\d{2}:\d{2})"),
     lambda m: {"ENTRY_START": m.group(1), "ENTRY_CUTOFF": m.group(2), "FORCE_CLOSE": m.group(3)}),
    (re.compile(r"expiry\s*:\s*weekly contract (\d+)\s*-\s*(\d+) days"),
     lambda m: {"MIN_DTE": int(m.group(1)), "MAX_DTE": int(m.group(2))}),
]


def parse_startup_block(lines: list[str]) -> dict[str, Any]:
    """The parameters in a program's startup block (lines after its first header)."""
    out: dict[str, Any] = {}
    for raw in lines[:MAX_BLOCK_LINES]:
        line = _PREFIX.sub("", (raw or "").strip())
        for rx, fn in _LOG_RULES:
            m = rx.search(line)
            if m:
                out.update(fn(m))
        if line.startswith("entries "):
            break
    return {k: round(v, 6) if isinstance(v, float) else v for k, v in out.items()}


def _literal(node) -> Any:
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError, TypeError):
        return _MISSING


_MISSING = object()


def _norm(key: str, v: Any) -> Any:
    if key in _TIMES:
        if isinstance(v, (tuple, list)) and len(v) == 2:
            return f"{int(v[0]):02d}:{int(v[1]):02d}"
        return _MISSING
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return _MISSING
    return round(float(v), 6) if KINDS.get(key) in ("pct", "money", "float") else int(v)


def parse_source_constants(source: str) -> dict[str, Any]:
    """The program's module-level constants, read from its text. Never executed."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    out: dict[str, Any] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if isinstance(target, ast.Name) and target.id in KINDS:
            pairs = [(target.id, node.value)]
        elif isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple) \
                and len(target.elts) == len(node.value.elts):
            pairs = [(t.id, v) for t, v in zip(target.elts, node.value.elts)
                     if isinstance(t, ast.Name) and t.id in KINDS]
        else:
            continue
        for key, value in pairs:
            v = _norm(key, _literal(value))
            if v is not _MISSING:
                out[key] = v
    return out


# Names that are never settings worth showing (and could sit near credentials); strings are skipped anyway.
_NOT_SETTINGS = re.compile(r"ANGEL|KEY|SECRET|TOKEN|PASS|PIN|TOTP|CLIENT|_IP$|^IP_|MAC|URL|PATH|FILE|DIR")


def parse_source_numbers(source: str) -> dict[str, Any]:
    """Every module-level UPPERCASE constant set to a plain number, True/False or None. Never a string, so no
    credential or address is ever read. Parsed, never run."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    out: dict[str, Any] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        t = node.targets[0]
        pairs = [(t, node.value)] if isinstance(t, ast.Name) else (
            list(zip(t.elts, node.value.elts)) if isinstance(t, ast.Tuple) and isinstance(node.value, ast.Tuple)
            and len(t.elts) == len(node.value.elts) else [])
        for name, value in pairs:
            if not isinstance(name, ast.Name) or not name.id.isupper() or _NOT_SETTINGS.search(name.id):
                continue
            v = _literal(value)
            if v is None or isinstance(v, (bool, int, float)):
                out[name.id] = v
    return out


def unlisted_changes(db, algo: dict) -> list[dict]:
    """Settings new or changed in the active upload, against the upload before it, that the table has no row
    for. 25 Nov 2026: v18's TRAIL_START (27.5%) existed only in its code; the page showed nothing of it."""
    from app.programs import cached_fact

    try:
        vid = algo.get("active_version")
        cur = db.version_meta(int(vid)) if vid else None
        if not cur:
            return []
        prev = next((v for v in db.versions(algo["id"]) if (v.get("version") or 0) < (cur.get("version") or 0)), None)
        if not prev:
            return []
        now = cached_fact(db, cur, "numbers", parse_source_numbers) or {}
        was = cached_fact(db, prev, "numbers", parse_source_numbers) or {}
    except Exception:
        return []
    out = []
    for k, v in now.items():
        if k in KINDS:
            continue
        if k not in was:
            out.append({"key": k, "value": v, "was": None, "change": "new"})
        elif was[k] != v:
            out.append({"key": k, "value": v, "was": was[k], "change": "changed"})
    return out


def _same(key: str, a: Any, b: Any) -> bool:
    if a is None or b is None:
        return a is b
    if isinstance(a, float) or isinstance(b, float):
        return abs(float(a) - float(b)) < 1e-6
    return a == b


_IST = timezone(timedelta(hours=5, minutes=30))


def run_started(fleet, algo_id: str) -> str | None:
    """When the running process started, in the events' own form (naive IST ISO), a few seconds early; None
    when it is not running or the time is unknown. An adopted process keeps its original start (pid file)."""
    try:
        sup = fleet.get(algo_id) if fleet is not None else None
        st = sup.state if sup is not None else None
        if st is None or not st.running or not st.started_ts:
            return None
        return datetime.fromtimestamp(float(st.started_ts) - 5.0, _IST).replace(tzinfo=None).isoformat(timespec="seconds")
    except Exception:
        return None


def running_config(db, algo_id: str, since: str | None = None) -> dict | None:
    """What the program printed at its latest startup, or None if it never has.

    ``since``: the current run's start (``run_started``). A startup block older than that belongs to an earlier
    run: in the seconds after a start, before the process prints its own, the last run's numbers would be read
    as this run's and set against newer code (a false "does not match")."""
    header = db.newest_event_containing(algo_id, BLOCK_START)
    if header is None:
        return None
    if since and str(header.get("ts") or "") < since:
        return None
    following = db.events_following(algo_id, header["id"], limit=MAX_BLOCK_LINES)
    values = parse_startup_block([e.get("message") or "" for e in following])
    if not values:
        return None
    return {"logged_ts": header.get("ts"), "event_id": header.get("id"), "values": values}


def code_config(db, algo: dict) -> dict | None:
    """The constants in the algorithm's active uploaded version."""
    from app.programs import cached_fact

    vid = algo.get("active_version")
    ver = db.version_meta(int(vid)) if vid else None
    if not ver:
        return None
    # Parsed once per distinct source (see programs.cached_fact): this is asked every minute.
    values = cached_fact(db, ver, "constants", parse_source_constants)
    if not values:
        return None
    return {"version": ver.get("version"), **program_version.of(db, ver), "sha256": (ver.get("sha256") or "")[:12], "values": values}


def config_report(db, algo: dict, running_now: bool | None = None, since: str | None = None) -> dict:
    """Running vs code for one uploaded program, with every disagreement named.

    ``running_now`` False: the process is stopped. Its last startup block is still shown (what it ran last),
    but nothing is flagged as drift: a newer upload waiting for the next start is not a mismatch (26 Nov 2026:
    the deck called v19, uploaded after the close, "not what is running" against that morning's v18 log)."""
    running = running_config(db, algo["id"], since=since)
    code = code_config(db, algo)
    builtin = tuning.defaults()
    rows = []
    keys = [k for k in KINDS if (running and k in running["values"]) or (code and k in code["values"])]
    drift = []
    # A process started from older code prints no line for a later version's setting: it runs without it
    # (v18's narrowing trail, v19's failed-breakout exit), so against newer code that is a disagreement to
    # flag, not a value it never logged.
    rv = running["values"] if running else {}
    absent = set()
    if "TRAIL_FRAC" in rv and "TRAIL_START" not in rv:
        absent |= {"TRAIL_START", "TRAIL_NARROW_MIN"}
    if "STOP_FRAC" in rv and "FAILED_BRK_K" not in rv:
        absent.add("FAILED_BRK_K")
    if "STOP_FRAC" in rv and "PDAY_K" not in rv:
        absent |= {"PDAY_K", "PDAY_MIN_HELD"}
    if "PER_TRADE_RISK_RS" in rv and "PER_LOT_RISK_RS" not in rv:
        absent.add("PER_LOT_RISK_RS")
    if "RS_PER_LOT" in rv and "PLAN_LOTS" not in rv:
        absent |= {"PLAN_LOTS", "FIRST_PART", "ADD_AT", "ADD_CUTOFF", "ADD_STOP_SHARE"}
    for k in keys:
        r = running["values"].get(k, _MISSING) if running else _MISSING
        if r is _MISSING and k in absent:
            r = None
        c = code["values"].get(k, _MISSING) if code else _MISSING
        row = {
            "key": k, "label": LABELS.get(k, k), "kind": KINDS.get(k, "float"),
            "running": None if r is _MISSING else r, "running_known": r is not _MISSING,
            "code": None if c is _MISSING else c, "code_known": c is not _MISSING,
            "builtin": builtin.get(k), "builtin_known": k in builtin,
        }
        row["drift"] = running_now is not False and row["running_known"] and row["code_known"] and not _same(k, r, c)
        effective = r if r is not _MISSING else c
        row["differs_from_builtin"] = row["builtin_known"] and effective is not _MISSING \
            and not _same(k, effective, builtin[k])
        if row["drift"]:
            drift.append(k)
        rows.append(row)
    return {
        "algo_id": algo["id"],
        "name": algo.get("name") or algo["id"],
        "mode": algo.get("mode"),
        "running": running and {k: v for k, v in running.items() if k != "values"},
        "running_now": running_now,
        "code": code and {k: v for k, v in code.items() if k != "values"},
        "rows": rows,
        "drift": drift,
        "differs_from_builtin": [r["key"] for r in rows if r["differs_from_builtin"]],
        "unlisted": unlisted_changes(db, algo),
    }


def all_reports(db, fleet=None) -> list[dict]:
    """Every uploaded program's report; with ``fleet``, drift is only flagged for a program that is running."""
    out = []
    for a in db.algos():
        if a.get("kind") == "builtin":
            continue
        try:
            now = fleet.is_running(a["id"]) if fleet is not None else None
        except Exception:
            now = None
        out.append(config_report(db, a, running_now=now, since=run_started(fleet, a["id"]) if now else None))
    return out
