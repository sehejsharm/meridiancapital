"""Early signs that the strategy is going wrong, and who closed each trade.

The halts stop new trades once the money is gone. These say so earlier, and only say it: nothing
here starts, stops or changes a program. Once a day after the close each is looked at again, and one
that has just appeared is sent to the alert channel once.

* **Average trade** — the last 60 real-money trades average a loss.
* **Drawdown** — the account is 20% or more below its highest, by the program's own figure.
* **Quiet market** — India VIX closed at 12 or lower. Such days lost money overall in the backtest.
* **Slippage** — the last 20 real fills cost more than Rs 1 a unit on average.
* **The program's own trades** — they lose money in all, whatever trades closed by hand add to that.
* **Position** — what Angel holds or filled differed from the desk's record in the last 30 days.
* **Open trade** — one was without its price, its login, its stop or its program in the last 7 days.
* **Time not running** — the program was down in market hours, or a trading day passed without a run.

A trade the operator closed says nothing about the program's exits, so the two kinds are counted apart.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from app import close_check, desk_metrics, ledger, notify, reliability, slippage, trade_watch
from app import metrics_core as core
from engine.clock import now_ist
from shared.db import snapshot_key
from shared.market_calendar import is_trading_day

TRADES = 60
DRAWDOWN_PCT = 20.0
QUIET_VIX = 12.0
FILLS, MIN_FILLS = 20, 5
SLIP_PER_UNIT = 1.0
OWN_ENOUGH = 10
DAYS, WATCH_DAYS = 30, 7
UPTIME_PCT = 98.0                # what the Reliability page calls good
# Said at the moment they happened (app/notify.py, app/trade_watch.py): on the card, not sent again after the close.
ALREADY_SAID = frozenset({"position", "open_trade"})
_DIFFERS = ("open_trade", "status_position", "exit_failed", "position_open", "no_fill", "quantity", "unrecorded_fill")
_LEFT_ALONE = tuple(f"{trade_watch.TITLES[k]} · " for k in ("unmanaged", "forgotten", "no_price", "no_stop", "login",
                                                                "api_errors"))
_LEFT_ALONE_LINES = frozenset({"no_price", "login_lost", "unprotected", "cut_off"})


def closed_by_hand(trade: dict) -> bool:
    return not core.closed_by_program(trade)


def per_lot(trades: list[dict]) -> list[float]:
    nets = [(core.trade_net(t), t.get("lots") or 1) for t in trades]
    return [n / lots for n, lots in nets if n is not None]


def _group(trades: list[dict]) -> dict:
    m = core.trade_metrics(core.nets_of(trades))
    lots = per_lot(trades)
    return {"trades": m["trades"], "net": m["net"], "win_rate": m["win_rate"], "profit_factor": m["profit_factor"],
            "average_per_lot": round(sum(lots) / len(lots), 2) if lots else None}


def closers(trades: list[dict]) -> dict:
    """The real-money trades the program closed, and the ones a person did."""
    rows = core.closed(trades)
    return {"program": _group([t for t in rows if not closed_by_hand(t)]),
            "hand": _group([t for t in rows if closed_by_hand(t)])}


def _sign(key: str, label: str, value: float | None, bad: bool, text: str, waiting: str) -> dict:
    return {"key": key, "label": label, "value": value,
            "state": "waiting" if value is None else ("watch" if bad else "ok"),
            "text": waiting if value is None else text}


def signs(trades: list[dict], drawdown_pct: float | None, vix: float | None, fills: list[dict]) -> list[dict]:
    """``fills``: slippage rows, newest first, negative per unit = worse (``slippage.rows_from``)."""
    lots = per_lot(core.closed(trades))
    avg = sum(lots[-TRADES:]) / TRADES if len(lots) >= TRADES else None
    recent = [f["per_unit"] for f in fills[:FILLS]]
    slip = sum(recent) / len(recent) if len(recent) >= MIN_FILLS else None
    dd = abs(drawdown_pct) if drawdown_pct is not None else None
    return [
        _sign("average", "Average trade", avg, avg is not None and avg < 0,
              f"The last {TRADES} real-money trades average Rs {avg or 0:,.0f} a lot.",
              f"{len(lots)} of the {TRADES} real-money trades it needs."),
        _sign("drawdown", "Drawdown", dd, dd is not None and dd >= DRAWDOWN_PCT,
              f"The account is {dd or 0:.1f}% below its highest. The sign is {DRAWDOWN_PCT:.0f}%.",
              "The program has not reported it yet."),
        _sign("quiet", "Quiet market", vix, vix is not None and vix <= QUIET_VIX,
              f"India VIX closed at {vix or 0:.1f}. At {QUIET_VIX:.0f} or lower the backtest's trades lost money overall.",
              "India VIX could not be read."),
        _sign("slippage", "Slippage", slip, slip is not None and slip <= -SLIP_PER_UNIT,
              f"The last {len(recent)} real fills were Rs {abs(slip or 0):.2f} a unit "
              f"{'worse' if (slip or 0) < 0 else 'better'} than the price acted on. The sign is Rs {SLIP_PER_UNIT:.0f} worse.",
              f"{len(recent)} of the {MIN_FILLS} measured fills it needs."),
    ]


def _days(n: int) -> str:
    return f"{n} day{'' if n == 1 else 's'}"


def _read(key: str, label: str, make) -> dict:
    """One that cannot be read must not hide the others, and is never called clear."""
    try:
        return make()
    except Exception as e:
        return _sign(key, label, None, False, "", f"It could not be read ({type(e).__name__}).")


def own_sign(program: dict) -> dict:
    n, net = program["trades"], program["net"]
    return _sign("own", "The program's own trades", net if n >= OWN_ENOUGH else None, net < 0,
                 f"The {n} real-money trades the program closed itself come to Rs {net:,.0f} in all.",
                 f"{n} of the {OWN_ENOUGH} trades closed by the program it needs.")


def position_sign(db, lines: list[dict], today: date) -> dict:
    """A trade made twice, sold twice or never sold shows here first."""
    found = {str(e["ts"])[:10] for e in lines if (notify.classify(e) or ("",))[0] == "holding"}
    for i in range(DAYS):
        day = (today - timedelta(days=i)).isoformat()
        findings = (db.kv_get(close_check.key(day), None) or {}).get("findings") or []
        if any(f.get("kind") in _DIFFERS for f in findings):
            found.add(day)
    return _sign("position", "Position against Angel", len(found), bool(found),
                 f"Angel's record of a position or a fill differed from the desk's on {_days(len(found))} of the last {DAYS}, "
                 f"last on {max(found)}. Find out why before the next trade." if found
                 else f"No difference from Angel's record in the last {DAYS} days.", "")


def open_trade_sign(lines: list[dict], today: date) -> dict:
    first = (today - timedelta(days=WATCH_DAYS - 1)).isoformat()
    n = sum(str(e["ts"])[:10] >= first and (str(e.get("message") or "").startswith(_LEFT_ALONE) and e.get("source") == "api"
                                             or (notify.classify(e) or ("",))[0] in _LEFT_ALONE_LINES) for e in lines)
    return _sign("open_trade", "Open trades left alone", n, n > 0,
                 f"{n} alert{'' if n == 1 else 's'} in the last {WATCH_DAYS} days about an open trade without its price, its login, "
                 f"its stop or its program. Keep the Angel One app at hand while a trade is open." if n
                 else f"No alert about an open trade in the last {WATCH_DAYS} days.", "")


def running_sign(db, algo: str | None, now: datetime) -> dict:
    """A few trades make most of the profit and nobody can pick them: every day missed may be one."""
    today, first = now.date(), now.date() - timedelta(days=DAYS - 1)
    # A run started before the period still covers its first day.
    runs = [r for r in reliability.runs_since(db, (first - timedelta(days=3)).isoformat()) if algo and r.get("algo_id") == algo]
    daily = [d["pct"] for d in reliability.uptime(runs, algo, now)["daily"] if d["date"] >= first.isoformat()] if runs else []
    ran = [(str(r["started_ts"])[:10], str(r.get("stopped_ts") or now.isoformat())[:10]) for r in runs]
    holidays = {h["day"] for h in db.holidays()}
    day, idle = max(first, date.fromisoformat(min((a for a, _ in ran), default=today.isoformat()))), 0
    while day < today:
        idle += is_trading_day(day, holidays) and not any(a <= day.isoformat() <= b for a, b in ran)
        day += timedelta(days=1)
    pct = core.mean(daily)
    return _sign("running", "Time not running", pct, idle > 0 or (pct is not None and pct < UPTIME_PCT),
                 f"The program was up for {pct or 0:.1f}% of market hours in the last {DAYS} days"
                 + (f", and {_days(idle)} of trading passed without a run." if idle else "."),
                 f"It has not run in market hours in the last {DAYS} days.")


def build(db, fetch=None, now: datetime | None = None, wait: float | None = None) -> dict:
    """``wait``: how long to wait for India VIX (desk_metrics.daily_closes)."""
    now = (now or now_ist()).replace(tzinfo=None)
    algo = ledger.live_algo(db)
    trades = ledger.reconcile(db, db.trades(limit=5000, algo_id=algo)) if algo else []
    trades.sort(key=lambda t: str(t.get("entry_ts") or ""))
    snap = db.kv_get(snapshot_key(algo), None) if algo else None
    # On paper now, its fall from the best point is the paper account's.
    on_paper = ((snap or {}).get("engine") or {}).get("mode") == "paper"
    dd = None if on_paper else ((snap or {}).get("account") or {}).get("drawdown_pct")
    days = sorted(str(t["session_date"]) for t in trades if t.get("session_date"))
    fills = slippage.report(db, algo, days[max(0, len(days) - 3 * FILLS)], days[-1])["rows"] if days else []
    vix = desk_metrics.vix_closes(fetch, wait)
    lines = reliability.journal_since(db, (now.date() - timedelta(days=DAYS - 1)).isoformat(), algo) if algo else []
    who = closers(trades)
    return {"signs": signs(trades, dd, vix[max(vix)] if vix else None, fills)
            + [own_sign(who["program"]),
               _read("position", "Position against Angel", lambda: position_sign(db, lines, now.date())),
               _read("open_trade", "Open trades left alone", lambda: open_trade_sign(lines, now.date())),
               _read("running", "Time not running", lambda: running_sign(db, algo, now))],
            "closers": who}
