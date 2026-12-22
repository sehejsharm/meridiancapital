"""The one place every performance figure on the desk is defined.

Every page and download that shows one of these numbers (desk metrics, the
Blotter's headline, Reports and its CSV/PDF, the tear sheet, the weekly
message, the quarterly review, the fund analytics) calls the functions here,
so the same trades can never give two different answers. Display only: none
of it decides anything about a trade.

Definitions
-----------
* **Net P&L of a trade**: Angel's figure where the trade is reconciled
  (``net_angel``, from ``ledger.reconcile``), the program's recorded ``net``
  otherwise. Trades with neither are left out.
* **Win / loss / breakeven**: net > 0 / net < 0 / net == 0.
* **Win rate**: wins / all counted trades (a breakeven is not a win).
* **Profit factor**: sum of wins / |sum of losses|; ``None`` with no loss.
* **Expectancy**: mean net per trade (the "average trade").
* **Average win / loss**: mean of the wins / of the losses (losses < 0 only).
* **Payoff**: average win / |average loss|; ``None`` without both.
* **Sharpe**: (mean - rf) / sample standard deviation (n - 1).
* **Sortino**: (mean - rf) / downside deviation, sqrt(mean(min(0, x - rf)^2))
  over *every* observation.
  - per trade: over trade nets in rupees, rf = 0, not annualised;
  - annualised: over daily returns, x sqrt(252), rf annual / 252
    (``DEFAULT_RF`` = 0, configurable).
* **Daily return**: a trading session's net P&L / that session's opening
  capital (Angel's opening ledger balance, carried from the last known one
  when a session has none). Sessions with no trade are 0 % days; deposits and
  withdrawals never count, because P&L is trading P&L alone.
* **Drawdown**: peak-to-trough on an equity (or NAV) series. In rupees, the
  largest fall from a running peak; in %, the largest fall as a share of the
  peak it fell from. For trades the equity is opening capital + cumulative net
  P&L in the order trades closed (so money moved in or out is never a
  drawdown); without opening capital only the rupee figure exists. The two
  maxima can come from different falls.
* **Max drawdown duration**: the longest time under water, in trading
  sessions, from a peak to the first point that regains it (or to the end of
  the series, not recovered).
* **Rolling**: the same daily statistics over the last ``ROLLING_DAYS`` (30)
  trading sessions.
* **Return**: net P&L / opening capital of the period (stated beside it).
* **Closed by the program**: a trade its own rules ended, a resting stop or
  target at the exchange included. ``CLOSED_BY_HAND`` are the reasons that say
  otherwise (docs/PROGRAM_FORMAT.md, section 5). Only the program's own trades
  say what the program is worth: they alone are held against a backtest. The
  account's results (every other figure here) count them all.
"""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Iterable, Sequence

TRADING_DAYS = 252
ROLLING_DAYS = 30
DEFAULT_RF = 0.0          # annual risk-free rate, as a fraction (0.065 = 6.5 %)
MIN_DAYS = 20             # below this many sessions the annualised ratios are flagged as few
# "Sell now" on the desk, the desk's Stop, and a sale made outside the program (in Angel's app, or by Angel).
CLOSED_BY_HAND = frozenset({"MANUAL", "STOPPED", "OUTSIDE"})


# ── inputs ───────────────────────────────────────────────────────────────────
def _num(v) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def trade_net(t: dict) -> float | None:
    """A trade's net P&L: Angel's where reconciled, else the recorded figure."""
    n = _num(t.get("net_angel"))
    return n if n is not None else _num(t.get("net"))


def _ts(t: dict) -> str:
    return str(t.get("exit_ts") or t.get("entry_ts") or "").replace(" ", "T")


def closed(trades: Iterable[dict], mode: str | None = "live") -> list[dict]:
    """Closed trades of one mode (None: any), oldest exit first."""
    return sorted((t for t in trades if t.get("exit_ts") and (mode is None or t.get("mode") == mode)), key=_ts)


def closed_by_program(t: dict) -> bool:
    """Whether the program's own rules ended this trade."""
    return str(t.get("reason") or "").strip().upper() not in CLOSED_BY_HAND


def nets_of(trades: Iterable[dict]) -> list[float]:
    return [n for n in (trade_net(t) for t in trades) if n is not None]


def day_nets(trades: Iterable[dict]) -> dict[str, float]:
    """Net P&L per trading session (the trade's ``session_date``)."""
    out: dict[str, float] = {}
    for t in trades:
        n = trade_net(t)
        day = str(t.get("session_date") or _ts(t)[:10])
        if n is not None and day:
            out[day] = out.get(day, 0.0) + n
    return out


# ── primitives ───────────────────────────────────────────────────────────────
def money_sum(xs: Iterable) -> float:
    """Sum of rupee amounts, exact to the paisa (Decimal, so 0.1 + 0.2 is 0.30)."""
    return float(sum((Decimal(str(x)) for x in xs), Decimal(0)).quantize(Decimal("0.01")))


def mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def stdev(xs: Sequence[float]) -> float | None:
    """Sample standard deviation (n - 1)."""
    if len(xs) < 2:
        return None
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1))


def downside_deviation(xs: Sequence[float], target: float = 0.0) -> float | None:
    if not xs:
        return None
    return math.sqrt(sum(min(0.0, x - target) ** 2 for x in xs) / len(xs))


def win_rate(pnls: Sequence) -> float | None:
    return sum(1 for p in pnls if p > 0) / len(pnls) if pnls else None


def profit_factor(pnls: Sequence) -> float | None:
    """Sum of wins over the size of the sum of losses (Decimal-safe)."""
    gain = sum((Decimal(str(p)) for p in pnls if p > 0), Decimal(0))
    loss = sum((Decimal(str(p)) for p in pnls if p < 0), Decimal(0))
    return float(gain / -loss) if loss else None


def avg_win(pnls: Sequence[float]) -> float | None:
    return mean([p for p in pnls if p > 0])


def avg_loss(pnls: Sequence[float]) -> float | None:
    return mean([p for p in pnls if p < 0])


def payoff(pnls: Sequence[float]) -> float | None:
    w, lo = avg_win(pnls), avg_loss(pnls)
    return w / -lo if w is not None and lo else None


def sharpe(xs: Sequence[float], rf: float = 0.0, periods: int = 1) -> float | None:
    """(mean - rf) / sample sd, x sqrt(periods). ``rf`` is per observation."""
    sd = stdev(xs)
    if not sd:
        return None
    return (sum(xs) / len(xs) - rf) / sd * math.sqrt(periods)


def sortino(xs: Sequence[float], rf: float = 0.0, periods: int = 1) -> float | None:
    """(mean - rf) / downside deviation below rf, x sqrt(periods)."""
    dd = downside_deviation(xs, rf)
    if not dd:
        return None
    return (sum(xs) / len(xs) - rf) / dd * math.sqrt(periods)


def volatility(rets: Sequence[float], periods: int = TRADING_DAYS) -> float | None:
    sd = stdev(rets)
    return sd * math.sqrt(periods) if sd is not None else None


def compound(rets: Iterable[float]) -> float:
    g = 1.0
    for r in rets:
        g *= 1.0 + r
    return g - 1.0


def drawdown(values: Sequence[float], labels: Sequence[str | None] | None = None,
             start: float | None = None) -> dict:
    """Peak-to-trough on an equity or NAV series.

    ``start`` is the value before the first point (opening capital, or 1.0 for
    a growth index); it is the first peak. Returns the deepest fall in the
    series' own units (``amount``, <= 0) and as a fraction of its peak
    (``pct``, <= 0; ``None`` unless every peak is positive), each with its peak
    and trough labels, the current fall from the best point (``current``), and
    the longest spell under water in distinct labels (``duration``), from the
    peak's label to the label that regains it (``recovered``) or the end.
    """
    labels = list(labels) if labels is not None else [str(i) for i in range(len(values))]
    peak = start if start is not None else (values[0] if values else 0.0)
    peak_i = -1 if start is not None else 0
    amount = pct = 0.0
    a_peak = a_trough = p_peak = p_trough = None
    pct_ok = peak > 0
    longest, d_from, d_to, recovered = 0, None, None, True

    def lab(i: int) -> str | None:
        return labels[i] if i >= 0 else None

    def span(a: int, b: int) -> int:          # distinct labels in (a, b]
        return len(dict.fromkeys(labels[a + 1:b + 1]))

    first = 0 if start is not None else 1
    for i in range(first, len(values)):
        v = values[i]
        if v >= peak:
            if i - peak_i > 1:
                d = span(peak_i, i)
                if d > longest:
                    longest, d_from, d_to = d, lab(peak_i), labels[i]
            peak, peak_i = v, i
            pct_ok = pct_ok and peak > 0
            continue
        fall = v - peak
        if fall < amount:
            amount, a_peak, a_trough = fall, lab(peak_i), labels[i]
        if peak > 0:
            f = v / peak - 1.0
            if f < pct:
                pct, p_peak, p_trough = f, lab(peak_i), labels[i]
    if values and peak_i < len(values) - 1:
        d = span(peak_i, len(values) - 1)
        if d > longest:
            longest, d_from, d_to, recovered = d, lab(peak_i), None, False
    current = (values[-1] - peak) if values else 0.0
    return {"amount": amount, "amount_peak": a_peak, "amount_trough": a_trough,
            "pct": pct if pct_ok else None, "pct_peak": p_peak if pct_ok else None,
            "pct_trough": p_trough if pct_ok else None, "current": current,
            "duration": longest, "duration_from": d_from, "duration_to": d_to, "recovered": recovered}


def streak(pnls: Sequence[float]) -> dict:
    """The current run of wins or of non-wins, counted back from the latest trade."""
    count, kind = 0, None
    for n in reversed(pnls):
        k = "win" if n > 0 else "loss"
        if kind in (None, k):
            kind, count = k, count + 1
        else:
            break
    return {"kind": kind, "count": count}


# ── composites ───────────────────────────────────────────────────────────────
def _r(v, n: int) -> float | None:
    return None if v is None else round(float(v), n) + 0.0


def trade_metrics(pnls: Sequence[float]) -> dict:
    """Every per-trade figure over a list of trade nets in the order they closed."""
    pnls = list(pnls)
    wins = [p for p in pnls if p > 0]
    losses = [p for p in pnls if p < 0]
    return {
        "trades": len(pnls), "wins": len(wins), "losses": len(losses),
        "breakeven": len(pnls) - len(wins) - len(losses),
        "net": money_sum(pnls),
        "gross_profit": money_sum(wins), "gross_loss": money_sum(-p for p in losses),
        "win_rate": _r(win_rate(pnls), 4),
        "profit_factor": _r(profit_factor(pnls), 4),
        "expectancy": _r(mean(pnls), 2),
        "avg_win": _r(avg_win(pnls), 2), "avg_loss": _r(avg_loss(pnls), 2),
        "payoff": _r(payoff(pnls), 4),
        "best": _r(max(pnls), 2) if pnls else None, "worst": _r(min(pnls), 2) if pnls else None,
        "largest_win": _r(max(wins), 2) if wins else None, "largest_loss": _r(min(losses), 2) if losses else None,
        "sharpe_per_trade": _r(sharpe(pnls), 4), "sortino_per_trade": _r(sortino(pnls), 4),
        "streak": streak(pnls),
    }


def trade_drawdown(trades: Sequence[dict], opening_capital: float | None = None) -> dict:
    """Drawdown of opening capital + cumulative net P&L, trade by trade, labelled by session.

    ``amount`` in rupees (<= 0), ``pct`` as a fraction of the peak equity
    (``None`` without opening capital)."""
    cap = float(opening_capital) if opening_capital and opening_capital > 0 else None
    values, labels, cum = [], [], 0.0
    for t in trades:
        n = trade_net(t)
        if n is None:
            continue
        cum += n
        values.append((cap or 0.0) + cum)
        labels.append(str(t.get("session_date") or _ts(t)[:10]))
    dd = drawdown(values, labels, start=cap if cap is not None else 0.0)
    if cap is None:
        dd["pct"] = dd["pct_peak"] = dd["pct_trough"] = None
    return dd


def opening_on(openings: dict, day: str) -> float | None:
    """The opening capital of a session: its own opening balance, else the last one before it."""
    v = openings.get(day)
    if v is None:
        prior = [d for d in openings if d < day and openings[d] is not None]
        v = openings[max(prior)] if prior else None
    f = _num(v)
    return f if f is not None and f > 0 else None


def daily_returns(nets_by_day: dict[str, float], openings: dict | None,
                  start: str | None = None, end: str | None = None) -> list[dict]:
    """Each trading session in [start, end]: {date, pnl, capital, return}.

    Sessions are the days with an opening balance on record plus the days with a
    trade; a session with no trade is a 0 % day. A session with no capital known
    (none on record on or before it) is left out."""
    openings = openings or {}
    days = sorted({d for d in openings if openings.get(d) is not None} | set(nets_by_day))
    out = []
    for d in days:
        if (start and d < start) or (end and d > end):
            continue
        cap = opening_on(openings, d)
        if cap is None:
            continue
        p = nets_by_day.get(d, 0.0)
        out.append({"date": d, "pnl": round(p, 2) + 0.0, "capital": cap, "return": p / cap})
    return out


def return_metrics(rets: Sequence[float], dates: Sequence[str], rf: float = DEFAULT_RF) -> dict:
    """Annualised statistics on daily returns (fractions), and their drawdown on the compounded index."""
    rets = list(rets)
    rf_d = rf / TRADING_DAYS
    growth = []
    g = 1.0
    for r in rets:
        g *= 1.0 + r
        growth.append(g)
    dd = drawdown(growth, dates, start=1.0)
    return {
        "days": len(rets), "few_days": len(rets) < MIN_DAYS, "risk_free": rf,
        "total_return": _r(compound(rets), 6) if rets else None,
        "mean_daily_return": _r(mean(rets), 6),
        "volatility": _r(volatility(rets), 6),
        "sharpe": _r(sharpe(rets, rf_d, TRADING_DAYS), 4),
        "sortino": _r(sortino(rets, rf_d, TRADING_DAYS), 4),
        "max_drawdown": _r(dd["pct"], 6) if rets else None,
        "max_drawdown_duration_days": dd["duration"],
    }


def rolling(rets: Sequence[float], dates: Sequence[str], window: int = ROLLING_DAYS,
            rf: float = DEFAULT_RF) -> list[dict]:
    """The daily statistics over each trailing ``window`` of trading sessions."""
    rf_d = rf / TRADING_DAYS
    out = []
    for k in range(window - 1, len(rets)):
        w = list(rets[k - window + 1:k + 1])
        out.append({"date": dates[k], "return": _r(compound(w), 6), "volatility": _r(volatility(w), 6),
                    "sharpe": _r(sharpe(w, rf_d, TRADING_DAYS), 4), "sortino": _r(sortino(w, rf_d, TRADING_DAYS), 4),
                    "win_rate": _r(win_rate([r for r in w if r]), 4) if any(w) else None})
    return out


def summarise(trades: Sequence[dict], openings: dict | None = None, start: str | None = None,
              end: str | None = None, rf: float = DEFAULT_RF, mode: str | None = "live") -> dict:
    """Every figure for one account's trades over [start, end].

    ``openings``: {session_date: Angel opening balance} for that account
    (``ledger.openings``). The period's opening capital is the opening balance
    of its first session (the first one on record on or after ``start``, else
    the first trade's day carried from before)."""
    rows = [t for t in closed(trades, mode)
            if (not start or str(t.get("session_date") or "") >= start)
            and (not end or str(t.get("session_date") or "") <= end)]
    pnls = nets_of(rows)
    tm = trade_metrics(pnls)
    openings = {d: v for d, v in (openings or {}).items() if v is not None}
    in_period = sorted(d for d in openings if (not start or d >= start) and (not end or d <= end))
    first_trade = min((str(t.get("session_date")) for t in rows if t.get("session_date")), default=None)
    cap_day = in_period[0] if in_period else first_trade
    if first_trade and cap_day and first_trade < cap_day:
        cap_day = first_trade
    capital = opening_on(openings, cap_day) if cap_day else None
    dd = trade_drawdown(rows, capital)
    daily = daily_returns(day_nets(rows), openings, start, end)
    rets, dates = [d["return"] for d in daily], [d["date"] for d in daily]
    return {
        **tm,
        "return_pct": _r(100.0 * tm["net"] / capital, 2) if capital else None,
        "opening_capital": _r(capital, 2),
        "opening_capital_date": cap_day if capital else None,
        "return_basis": ("net P&L / Angel opening balance of the period's first session" if capital
                         else "no opening balance on record"),
        "max_drawdown_rs": _r(-dd["amount"], 2),
        "max_drawdown_pct": _r(-100.0 * dd["pct"], 2) if dd["pct"] is not None else None,
        "max_drawdown_peak": dd["pct_peak"] if dd["pct"] is not None else dd["amount_peak"],
        "max_drawdown_trough": dd["pct_trough"] if dd["pct"] is not None else dd["amount_trough"],
        "max_drawdown_duration_days": dd["duration"],
        "max_drawdown_recovered": dd["recovered"],
        "current_drawdown_rs": _r(-dd["current"], 2),
        "first": first_trade,
        "last": max((str(t.get("session_date")) for t in rows if t.get("session_date")), default=None),
        "daily": return_metrics(rets, dates, rf),
        "rolling_30d": rolling(rets, dates, ROLLING_DAYS, rf),
    }
