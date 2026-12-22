"""Early signs that the strategy is going wrong, and who closed each trade.

The halts stop new trades once the money is gone. These say so earlier, and only say it: nothing
here starts, stops or changes a program. Once a day after the close each is looked at again, and one
that has just appeared is sent to the alert channel once.

* **Average trade** — the last 60 real-money trades average a loss.
* **Drawdown** — the account is 20% or more below its highest, by the program's own figure.
* **Quiet market** — India VIX closed at 12 or lower. Such days lost money overall in the backtest.
* **Slippage** — the last 20 real fills cost more than Rs 1 a unit on average.

A trade the operator closed says nothing about the program's exits, so the two kinds are counted apart.
"""

from __future__ import annotations

from app import desk_metrics, ledger, slippage
from app import metrics_core as core
from shared.db import snapshot_key

TRADES = 60
DRAWDOWN_PCT = 20.0
QUIET_VIX = 12.0
FILLS, MIN_FILLS = 20, 5
SLIP_PER_UNIT = 1.0
# Exit reasons a person is behind: Stop pressed, Sell now on the desk, closed in Angel's own app.
BY_HAND = frozenset({"STOPPED", "MANUAL", "OUTSIDE"})


def closed_by_hand(trade: dict) -> bool:
    return str(trade.get("reason") or "").strip().upper() in BY_HAND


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


def build(db, fetch=None) -> dict:
    algo = ledger.live_algo(db)
    trades = ledger.reconcile(db, db.trades(limit=5000, algo_id=algo)) if algo else []
    trades.sort(key=lambda t: str(t.get("entry_ts") or ""))
    snap = db.kv_get(snapshot_key(algo), None) if algo else None
    dd = ((snap or {}).get("account") or {}).get("drawdown_pct")
    days = sorted(str(t["session_date"]) for t in trades if t.get("session_date"))
    fills = slippage.report(db, algo, days[max(0, len(days) - 3 * FILLS)], days[-1])["rows"] if days else []
    vix = desk_metrics.daily_closes("%5EINDIAVIX", fetch, ttl=desk_metrics.QUOTE_TTL * 30)
    return {"signs": signs(trades, dd, vix[max(vix)] if vix else None, fills), "closers": closers(trades)}
