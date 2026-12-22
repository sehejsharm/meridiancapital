"""The early signs of trouble in the risk register (docs/RISK_REGISTER.md, section 7), read by the desk itself.

The register ranks what could ruin the account and says what would show first for each cause. Reading those signs
was left to whoever remembered to look. Each one here comes from what the desk already records:

* ``edge``      the trades the program closed itself average a loss, from 60 trades on;
* ``quiet``     India VIX closed at 12 or lower: trades taken after such a close lost money overall;
* ``mismatch``  Angel's record of a position or a fill differed from the desk's;
* ``drawdown``  the account is 20% or more below its highest balance;
* ``watch``     an open trade had lost its login, its price, its stop or its program (app/trade_watch.py);
* ``slippage``  the last fills were worse than Rs 1 a unit on average;
* ``own``       the program's own trades lose money in all, whatever trades closed by hand add to that;
* ``missed``    the program was down in market hours, or a trading day passed without a run.

A sudden jump in the market and a change of rules show nothing the desk can read (``NOT_READ``).

A sign is information. It never stops a program and never changes a size or a limit: what to do about one is the
owner's decision. One that turns on is said once, after the close (app/upkeep.py), and stays on the Reliability page
until it is over.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta

from app import close_check, desk_metrics, ledger, reliability, slippage, trade_watch
from app import metrics_core as core
from engine.clock import now_ist
from shared.db import snapshot_key
from shared.market_calendar import is_trading_day

DAYS = 30
NEW_TRADES = 60
QUIET_VIX = 12.0
DRAWDOWN_PCT = 20.0
WATCH_DAYS = 7
SLIP_RS, SLIP_LAST, SLIP_ENOUGH, SLIP_DAYS = 1.0, 20, 10, 90
OWN_ENOUGH = 10
UPTIME_PCT = 98.0              # what the Reliability page calls good
K_EXPECTATION = "research:expectation"
K_SAID = "early_signs:said"    # {sign: the last day it was on}
QUIET_FOR_DAYS = 7             # on again after less than this is the same news

EDGE, QUIET, MISMATCH = "The average trade", "A quiet market", "Angel's record against the desk's"
DRAWDOWN, WATCH = "The fall from the highest balance", "Open trades left without something they need"
SLIPPAGE, OWN = "Slippage", "The program without the trades closed by hand"
MISSED = "Time the program was not running"
NOT_READ = ["A sudden jump in the market during a trade: it gives no warning, and only a smaller size helps.",
            "A change of SEBI, exchange or broker rules: read their circulars."]
log = logging.getLogger("meridian.early_signs")
_MISMATCH = re.compile(r"(?<!IP )\bMISMATCH\b")      # an "IP MISMATCH" is about the server's address
_DIFFERS = ("open_trade", "status_position", "exit_failed", "position_open", "no_fill", "quantity", "unrecorded_fill")
_WATCHED = tuple(f"{trade_watch.TITLES[k]} · " for k in ("unmanaged", "forgotten", "no_price", "no_stop", "login",
                                                             "api_errors"))


def _rs(v: float) -> str:
    return f"{'−' if v < 0 else '+'}₹{abs(v):,.0f}"


def _n(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _day(d: str) -> str:
    x = date.fromisoformat(d)
    return f"{x.day} {x:%b}"


def _sign(key: str, title: str, state: str, now: str, rule: str, do: str, *, critical: bool = False,
          private: bool = False) -> dict:
    """``state``: on, clear, early (too few to say) or unknown. ``private``: ``now`` tells results or sizes."""
    return {"id": key, "title": title, "state": state, "now": now, "rule": rule, "do": do,
            "level": "critical" if critical else "warn", "private": private}


def _read(key: str, title: str, fn, *args) -> dict:
    """One sign that cannot be read says so; the others still speak."""
    try:
        return fn(*args)
    except Exception as e:
        log.exception("early sign %s could not be read", key)
        return _sign(key, title, "unknown", f"could not be read ({type(e).__name__})", "", "")


def edge(db, own: list[dict]) -> dict:
    exp = db.kv_get(K_EXPECTATION, None) or {}
    since = str(exp.get("since") or "")
    nets = core.nets_of(t for t in own if str(t.get("session_date") or "") >= since)
    n, avg = len(nets), core.mean(nets)
    counted = f" since {_day(since)}" if since else ""
    if avg is None:
        now = f"no real-money trade closed by the program{counted} yet"
    else:
        now = f"{_n(n, 'trade')}{counted}, {_rs(avg)} each on average" + (f": {NEW_TRADES} are needed" if n < NEW_TRADES else "")
    return _sign("edge", EDGE, "early" if n < NEW_TRADES else "on" if avg < 0 else "clear", now,
                 f"on when the program's own trades average a loss, from {NEW_TRADES} trades",
                 "Paper first. Do not add another exit rule tested on the same data.", private=True)


def quiet(fetch=None) -> dict:
    closes = desk_metrics.daily_closes("%5EINDIAVIX", fetch, ttl=desk_metrics.QUOTE_TTL * 30)
    rule, do = (f"on when India VIX closes at {QUIET_VIX:.0f} or lower",
                "Trades taken after such a close lost money overall. Smaller size, or a quiet-market rule once one is tested.")
    if not closes:
        return _sign("quiet", QUIET, "unknown", "India VIX could not be read", rule, do)
    last = max(closes)
    close = round(closes[last], 2)
    return _sign("quiet", QUIET, "on" if close <= QUIET_VIX else "clear", f"India VIX {close:.2f} on {_day(last)}", rule, do)


def mismatch(db, lines: list[dict], today: date) -> dict:
    found: dict[str, str] = {}
    for e in lines:
        if _MISMATCH.search(e.get("message") or ""):
            found[str(e["ts"])[:10]] = "a mismatch was reported during the session"
    for i in range(DAYS):
        day = (today - timedelta(days=i)).isoformat()
        for f in (db.kv_get(close_check.key(day), None) or {}).get("findings") or []:
            if f.get("kind") in _DIFFERS:
                found.setdefault(day, str(f.get("text") or ""))
                break
    last = max(found, default=None)
    return _sign("mismatch", MISMATCH, "on" if found else "clear",
                 f"{_n(len(found), 'day')} in the last {DAYS}, the latest {_day(last)}: {found[last]}" if last
                 else f"no difference in the last {DAYS} days",
                 "on when a position or a fill at Angel differed from the desk's record",
                 "Find out why before the next trade: a trade made by hand, or an order sent twice.", critical=True,
                 private=True)


def drawdown(db, algo: str | None) -> dict:
    snap = db.kv_get(snapshot_key(algo), None) if algo else None
    snap = snap if isinstance(snap, dict) and (snap.get("engine") or {}).get("mode") == "live" else {}
    acct, halt = snap.get("account") or {}, float((snap.get("guards") or {}).get("drawdown_stop") or 0.0)
    now_rs, peak = float(acct.get("equity") or 0.0), float(acct.get("peak_equity") or 0.0)
    rule, do = (f"on from {DRAWDOWN_PCT:.0f}% below the highest balance",
                "Decide now what you will do at 20% and at the halt. The halt locks in the loss: it blocks new trades until "
                "someone resets it.")
    if now_rs <= 0 or peak <= 0:
        return _sign("drawdown", DRAWDOWN, "unknown", "no real-money balance on record", rule, do, critical=True, private=True)
    down = round(max(0.0, 100 * (peak - now_rs) / peak), 1)          # judged as it is shown
    return _sign("drawdown", DRAWDOWN, "on" if down >= DRAWDOWN_PCT else "clear",
                 f"{down:.1f}% below it on {_day(str(snap.get('ts'))[:10])}"
                 + (f"; the program takes no new trade from {100 * halt:.0f}%" if halt else ""), rule, do,
                 critical=True, private=True)


def watch(lines: list[dict], today: date) -> dict:
    first = (today - timedelta(days=WATCH_DAYS - 1)).isoformat()
    said = [e for e in lines if str(e["ts"])[:10] >= first and e.get("source") == "api"
            and str(e.get("message") or "").startswith(_WATCHED)]
    kinds = sorted({str(e["message"]).split(" · ", 1)[0] for e in said})
    return _sign("watch", WATCH, "on" if said else "clear",
                 f"{_n(len(said), 'alert')} in the last {WATCH_DAYS} days: {', '.join(kinds)}" if said
                 else f"no alert in the last {WATCH_DAYS} days",
                 "on when an open trade had lost its login, its price, its stop at the exchange or its program",
                 "Keep the Angel One app at hand while a trade is open. The faults behind this are in the program.")


def slipped(db, algo: str | None, trades: list[dict], today: date) -> dict:
    rows = slippage.report(db, algo, (today - timedelta(days=SLIP_DAYS)).isoformat(), today.isoformat(),
                           trades)["rows"][:SLIP_LAST] if algo else []
    n, avg = len(rows), round(core.mean([r["per_unit"] for r in rows]) or 0.0, 2)
    if not n:
        now = "no fill with a measured slippage yet"
    else:
        how = "the same as" if not avg else f"₹{abs(avg):.2f} a unit {'worse' if avg < 0 else 'better'} than"
        now = f"last {_n(n, 'fill')}: {how} the price acted on, on average" + (f": {SLIP_ENOUGH} are needed" if n < SLIP_ENOUGH else "")
    return _sign("slippage", SLIPPAGE, "early" if n < SLIP_ENOUGH else "on" if avg < -SLIP_RS else "clear", now,
                 f"on when the last {SLIP_LAST} fills are more than ₹{SLIP_RS:.0f} a unit worse on average",
                 "The size may have outgrown the market. Cap the lots.")


def own_result(own: list[dict], by_hand: list[dict]) -> dict:
    mine, hand = core.nets_of(own), core.nets_of(by_hand)
    net = core.money_sum(mine)
    now = f"{_n(len(mine), 'trade')} closed by the program: {_rs(net)}" if mine else "no trade closed by the program yet"
    if hand:
        now += f"; {len(hand)} closed by hand: {_rs(core.money_sum(hand))}"
    return _sign("own", OWN, "early" if len(mine) < OWN_ENOUGH else "on" if net < 0 else "clear", now,
                 f"on when the program's own trades lose money in all, from {OWN_ENOUGH} trades",
                 "Judge the program by the trades it closed itself, not by the account.", private=True)


def missed(db, algo: str | None, now: datetime) -> dict:
    today = now.date()
    first = today - timedelta(days=DAYS - 1)
    # A run started before the period still covers its first day.
    runs = [r for r in reliability.runs_since(db, (first - timedelta(days=3)).isoformat()) if r.get("algo_id") == algo]
    up = reliability.uptime(runs, algo, now) if algo else {"daily": []}
    daily = [d for d in up["daily"] if d["date"] >= first.isoformat()]
    rule, do = (f"on when it was up for less than {UPTIME_PCT:.0f}% of market hours in {DAYS} days, or missed a trading day",
                "Keep the server up on every trading day: a few trades make most of the profit, and they cannot be picked.")
    if not runs:
        return _sign("missed", MISSED, "unknown", f"no run in the last {DAYS} days", rule, do)
    ran = [(str(r["started_ts"])[:10], str(r.get("stopped_ts") or now.isoformat())[:10]) for r in runs]
    holidays = {h["day"] for h in db.holidays()}
    day, idle = max(first, date.fromisoformat(min(a for a, _ in ran))), []
    while day < today:
        if is_trading_day(day, holidays) and not any(a <= day.isoformat() <= b for a, b in ran):
            idle.append(day.isoformat())
        day += timedelta(days=1)
    pct = core.mean([d["pct"] for d in daily])
    now_text = ([f"up {pct:.1f}% of market hours"] if pct is not None else []) + (
        [f"{_n(len(idle), 'trading day')} without a run, the latest {_day(idle[-1])}"] if idle else [])
    return _sign("missed", MISSED, "on" if idle or (pct is not None and pct < UPTIME_PCT) else "clear" if pct is not None else "unknown",
                 "; ".join(now_text) or "no market hours covered yet", rule, do)


def report(db, now: datetime | None = None, fetch=None) -> dict:
    """Every sign, in the register's order."""
    now = (now or now_ist()).replace(tzinfo=None)
    today, algo = now.date(), ledger.live_algo(db)
    names = {a["id"]: a.get("name") or a["id"] for a in db.algos()}
    trades = ledger.reconcile(db, db.trades(limit=5000, algo_id=algo)) if algo else []
    closed = core.closed(trades)
    own = [t for t in closed if core.closed_by_program(t)]
    lines = reliability.journal_since(db, (today - timedelta(days=DAYS - 1)).isoformat(), algo) if algo else []
    by_hand = [t for t in closed if not core.closed_by_program(t)]
    signs = [_read(*x) for x in (
        ("edge", EDGE, edge, db, own), ("quiet", QUIET, quiet, fetch), ("mismatch", MISMATCH, mismatch, db, lines, today),
        ("drawdown", DRAWDOWN, drawdown, db, algo), ("watch", WATCH, watch, lines, today),
        ("slippage", SLIPPAGE, slipped, db, algo, trades, today), ("own", OWN, own_result, own, by_hand),
        ("missed", MISSED, missed, db, algo, now))]
    return {"as_of": now.isoformat(timespec="seconds"), "algo_name": names.get(algo, algo), "signs": signs,
            "on": sum(s["state"] == "on" for s in signs), "not_read": NOT_READ}


def turned_on(db, found: dict) -> list[dict]:
    """The signs that are news today, remembered so that each is said once. One that goes off and on again within a
    week is the same news, and one that could not be read today is not forgotten."""
    today = date.fromisoformat(found["as_of"][:10])
    said = {k: v for k, v in dict(db.kv_get(K_SAID, None) or {}).items()
            if (today - date.fromisoformat(v)).days <= QUIET_FOR_DAYS}
    for s in found["signs"]:
        if s["state"] == "unknown" and s["id"] in said:
            said[s["id"]] = today.isoformat()
    on = [s for s in found["signs"] if s["state"] == "on"]
    new = [s for s in on if s["id"] not in said]
    db.kv_set(K_SAID, {**said, **{s["id"]: today.isoformat() for s in on}})
    return new
