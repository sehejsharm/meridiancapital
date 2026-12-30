"""Performance analytics for the firm, a fund or one algorithm, from the daily books.

Returns are time-weighted: each calendar day's P&L over the value at its start
(the previous close plus that day's flows), so deposits and withdrawals are never
read as performance. Calendar days without a session are folded into the next
session (for the gross basis they are zero; on the net basis they carry the daily
management fee), so the statistics run over trading days and annualise by 252.

* CAGR: total growth ^ (365 / calendar days) - 1.
* Volatility: sample standard deviation of daily returns x sqrt(252).
* Sharpe: (mean daily return - rf / 252) / stdev x sqrt(252); rf annual, default 0.
* Sortino: as Sharpe over the downside deviation sqrt(mean(min(0, r - rf/252)^2)).
* Max drawdown: worst fall of the compounded index from a running peak; its
  duration in trading days from the peak to the recovery (or to the end).
* Calmar: CAGR / |max drawdown|.
* Win rate, profit factor, expectancy: over trading days with a non-zero P&L.
* Rolling 30-day: compounded return and annualised volatility over the last 30 trading days.

Statistics are floats (they are not money); amounts are rounded to the paisa.
"""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

from app import metrics_core as core
from app.fund import accounting, models, nav
from app.fund.models import ZERO

TRADING_DAYS = core.TRADING_DAYS
# A CAGR, and the Calmar ratio built on it, needs at least a year of calendar history.
MIN_CAGR_DAYS = 365
ROLLING = core.ROLLING_DAYS


def _f(v) -> float | None:
    if v is None:
        return None
    return round(float(v), 2)


def _r(v, n: int = 6) -> float | None:
    if v is None or (isinstance(v, float) and (math.isnan(v) or math.isinf(v))):
        return None
    return round(float(v), n)


# ── series ───────────────────────────────────────────────────────────────────
def daily_series(days: list[str], value: dict[str, Decimal], pnl: dict[str, Decimal],
                 flows: dict[str, Decimal]) -> list[dict]:
    """Calendar days: {date, value, pnl, return} with return = pnl / (previous value + flows)."""
    out, prev = [], ZERO
    for d in days:
        base = prev + flows.get(d, ZERO)
        p = pnl.get(d, ZERO)
        out.append({"date": d, "value": value.get(d, ZERO), "pnl": p,
                    "return": float(p / base) if base > 0 else 0.0})
        prev = value.get(d, ZERO)
    return out


def trading_days(series: list[dict], sessions: set[str]) -> list[dict]:
    """Calendar days folded into the session that ends them (a trailing remainder is kept if it moved)."""
    out, g, p = [], 1.0, ZERO
    for row in series:
        g *= 1.0 + row["return"]
        p += row["pnl"]
        if row["date"] in sessions:
            out.append({"date": row["date"], "value": row["value"], "pnl": p, "return": g - 1.0})
            g, p = 1.0, ZERO
    if series and (abs(g - 1.0) > 1e-12 or p) and series[-1]["date"] not in sessions:
        out.append({"date": series[-1]["date"], "value": series[-1]["value"], "pnl": p, "return": g - 1.0})
    return out


# ── statistics ───────────────────────────────────────────────────────────────
# The formulas are app.metrics_core's (one definition for the whole desk); this
# module only shapes the fund's NAV-based series for them.
def _mean(xs: list[float]) -> float:
    return core.mean(xs) or 0.0


def drawdown(rets: list[float], dates: list[str]) -> dict:
    """The worst fall of the compounded index from a running peak, and the longest time under
    water: trading days from a peak to the day the index first regains it (or to the end)."""
    index, w = [], 1.0
    for r in rets:
        w *= 1.0 + r
        index.append(w)
    dd = core.drawdown(index, dates, start=1.0)
    return {"max_drawdown": dd["pct"] or 0.0, "peak": dd["pct_peak"], "trough": dd["pct_trough"],
            "duration_days": dd["duration"], "duration_from": dd["duration_from"],
            "duration_to": dd["duration_to"], "duration_recovered": dd["recovered"]}


def metrics(series: list[dict], tdays: list[dict], rf: float = 0.0) -> dict:
    rets = [t["return"] for t in tdays]
    dates = [t["date"] for t in tdays]
    pnls = [t["pnl"] for t in tdays]
    growth = 1.0
    for r in series:
        growth *= 1.0 + r["return"]
    cal_days = (date.fromisoformat(series[-1]["date"]) - date.fromisoformat(series[0]["date"])).days + 1 \
        if series else 0
    # Not annualised under a year (the GIPS rule): two days of +2% raised to the 182nd power read
    # as a CAGR of 10^23 %. Calmar, built on it, goes blank with it.
    cagr = (growth ** (365.0 / cal_days) - 1.0) if cal_days >= MIN_CAGR_DAYS and growth > 0 else None
    rf_d = rf / TRADING_DAYS
    vol = core.volatility(rets, TRADING_DAYS)
    sharpe = core.sharpe(rets, rf_d, TRADING_DAYS)
    sortino = core.sortino(rets, rf_d, TRADING_DAYS)
    dd = drawdown(rets, dates)
    calmar = (cagr / abs(dd["max_drawdown"])) if cagr is not None and dd["max_drawdown"] < 0 else None
    # Per trading day with a non-zero P&L (a day without a trade is neither a win nor a loss).
    traded = [p for p in pnls if p]
    active = len(traded)
    best = max(tdays, key=lambda t: t["return"]) if tdays else None
    worst = min(tdays, key=lambda t: t["return"]) if tdays else None
    return {
        "days": len(tdays), "calendar_days": cal_days,
        "total_return": _r(growth - 1.0), "pnl": _f(sum(pnls, ZERO)),
        "cagr": _r(cagr), "volatility": _r(vol), "sharpe": _r(sharpe, 4), "sortino": _r(sortino, 4),
        "calmar": _r(calmar, 4), "risk_free": rf,
        "max_drawdown": _r(dd["max_drawdown"]), "max_drawdown_peak": dd["peak"], "max_drawdown_trough": dd["trough"],
        "max_drawdown_duration_days": dd["duration_days"], "max_drawdown_duration_from": dd["duration_from"],
        "max_drawdown_duration_to": dd["duration_to"], "max_drawdown_recovered": dd["duration_recovered"],
        "win_rate": _r(core.win_rate(traded)) if active else None,
        "profit_factor": _r(core.profit_factor(traded), 4),
        "expectancy": _f(sum(traded, ZERO) / active) if active else None,
        "expectancy_return": _r(_mean([t["return"] for t in tdays if t["pnl"]])) if active else None,
        "best_day": {"date": best["date"], "return": _r(best["return"]), "pnl": _f(best["pnl"])} if best else None,
        "worst_day": {"date": worst["date"], "return": _r(worst["return"]), "pnl": _f(worst["pnl"])} if worst else None,
    }


def monthly(series: list[dict]) -> list[dict]:
    out: dict[str, dict] = {}
    for r in series:
        m = out.setdefault(r["date"][:7], {"month": r["date"][:7], "growth": 1.0, "pnl": ZERO})
        m["growth"] *= 1.0 + r["return"]
        m["pnl"] += r["pnl"]
    return [{"month": m["month"], "return": _r(m["growth"] - 1.0), "pnl": _f(m["pnl"])} for m in out.values()]


def rolling(tdays: list[dict], window: int = ROLLING) -> list[dict]:
    out = []
    rets = [t["return"] for t in tdays]
    for row in core.rolling(rets, [t["date"] for t in tdays], window):
        out.append({"date": row["date"], "return": row["return"], "volatility": row["volatility"],
                    "sharpe": row["sharpe"], "sortino": row["sortino"]})
    return out


def correlation(by_algo: dict[str, dict[str, float]]) -> dict:
    """Pearson correlation of the algorithms' trading-day returns over the days both traded."""
    ids = sorted(by_algo)
    matrix = []
    for a in ids:
        row = []
        for b in ids:
            common = sorted(set(by_algo[a]) & set(by_algo[b]))
            if a == b:
                row.append(1.0 if len(common) >= 2 else None)
                continue
            xs = [by_algo[a][d] for d in common]
            ys = [by_algo[b][d] for d in common]
            row.append(_r(_pearson(xs, ys), 4))
        matrix.append(row)
    return {"algos": ids, "matrix": matrix}


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    if len(xs) < 3:
        return None
    mx, my = _mean(xs), _mean(ys)
    sx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    sy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if sx == 0 or sy == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


# ── scopes ───────────────────────────────────────────────────────────────────
def _algo_inputs(db, algo_id: str, end: str, paper: bool = False) -> tuple[list[str], dict, dict, dict, set[str]]:
    """An algorithm's own equity: from its fund's books when it is in one, else its samples alone.
    ``paper``: its paper account's (one that has never traded real money), which is in no fund's books."""
    fid = models.fund_of_algo(db, algo_id) if not paper else None
    if fid is not None:
        b = accounting.build(db, fid, end)
        if algo_id in b.algo_equity:
            sessions = {d for d in nav.closing_equity(db, algo_id) if d in set(b.days)}
            return b.days, b.algo_equity[algo_id], b.algo_pnl[algo_id], b.algo_flows.get(algo_id, {}), sessions
    closes = nav.closing_equity(db, algo_id, paper=paper)
    if not closes:
        return [], {}, {}, {}, set()
    span = nav.days(min(closes), max(end, min(closes)))
    equity, sessions = nav.algo_series(closes, span)
    pnl, prev = {}, ZERO
    for d in span:
        pnl[d] = equity[d] - prev if d != span[0] else ZERO
        prev = equity[d]
    return span, equity, pnl, {}, sessions


def _algo_returns(db, algo_id: str, end: str, paper: bool = False) -> tuple[list[dict], list[dict], dict[str, Decimal]]:
    span, equity, pnl, flows, sessions = _algo_inputs(db, algo_id, end, paper)
    series = daily_series(span, equity, pnl, flows)
    return series, trading_days(series, sessions), pnl


def _slice(rows: list[dict], start: str | None, end: str | None) -> list[dict]:
    return [r for r in rows if (not start or r["date"] >= start) and (not end or r["date"] <= end)]


def analyse(db, scope: str, start: str | None = None, end: str | None = None, rf: float = 0.0,
            basis: str = "gross") -> dict:
    """``scope``: "firm", "fund:{id}" or "algo:{id}". ``basis``: "gross" (before fees) or "net"
    (the investors' value after fees; firm and fund scopes)."""
    models.ensure(db)
    today = models.today()
    upto = min(end, today) if end else today
    paper = False           # an algorithm that has never traded real money: its paper account's figures, called that
    algos_in: list[str]
    if scope == "firm" or scope.startswith("fund:"):
        if scope == "firm":
            fund_ids = [f["id"] for f in models.list_funds(db, include_test=False)]
        else:
            try:
                fid = int(scope.split(":", 1)[1])
            except ValueError:
                raise models.FundError("scope must be firm, fund:{id} or algo:{id}")
            models.require_fund(db, fid)
            fund_ids = [fid]
        books = [accounting.build(db, fid, upto) for fid in fund_ids]
        value: dict[str, Decimal] = {}
        pnl: dict[str, Decimal] = {}
        flows: dict[str, Decimal] = {}
        sessions: set[str] = set()
        for b in books:
            sessions |= b.session_days
            prev = ZERO
            for row in b.rows:
                d = row["date"]
                if basis == "net":
                    v, fl = row["investor_value"], row["investor_flows"]
                    p = v - prev - fl
                    prev = v
                else:
                    v, fl, p = row["nav"], row["flows"], row["gross_pnl"]
                value[d] = value.get(d, ZERO) + v
                pnl[d] = pnl.get(d, ZERO) + p
                flows[d] = flows.get(d, ZERO) + fl
        span = sorted(value)
        series = daily_series(span, value, pnl, flows)
        tdays = trading_days(series, sessions)
        # An account with nothing in the books (its algorithm runs on paper, no cash is booked to it) made none of this.
        algos_in = sorted({a for b in books for a, by_day in b.algo_equity.items() if any(by_day.values())})
        algo_pnl = {a: b.algo_pnl[a] for b in books for a in b.algo_pnl}
    elif scope.startswith("algo:"):
        algo_id = scope.split(":", 1)[1]
        if not db.algo(algo_id):
            raise LookupError("no such algorithm")
        paper = nav.on_paper_only(db, algo_id)
        series, tdays, p = _algo_returns(db, algo_id, upto, paper)
        algos_in = [algo_id]
        algo_pnl = {algo_id: p}
        basis = "gross"
    else:
        raise models.FundError("scope must be firm, fund:{id} or algo:{id}")

    series = _slice(series, start, end)
    tdays = _slice(tdays, start, end)
    by_algo: dict[str, dict[str, float]] = {}
    for a in algos_in:
        _, t, _ = _algo_returns(db, a, upto, paper)
        by_algo[a] = {x["date"]: x["return"] for x in _slice(t, start, end)}
    names = {a: (db.algo(a) or {}).get("name", a) for a in algos_in}
    total_pnl = sum((v for a in algos_in for d, v in algo_pnl.get(a, {}).items()
                     if (not start or d >= start) and (not end or d <= end)), ZERO)
    attribution = []
    for a in algos_in:
        p = sum((v for d, v in algo_pnl.get(a, {}).items()
                 if (not start or d >= start) and (not end or d <= end)), ZERO)
        attribution.append({"algo_id": a, "name": names[a], "pnl": _f(p),
                            "share": _r(float(p / total_pnl)) if total_pnl else None})
    return {
        "scope": scope, "basis": basis, "paper": paper, "from": series[0]["date"] if series else start,
        "to": series[-1]["date"] if series else upto,
        "metrics": metrics(series, tdays, rf) if series else None,
        "daily": [{"date": t["date"], "return": _r(t["return"]), "pnl": _f(t["pnl"]), "value": _f(t["value"])}
                  for t in tdays],
        "monthly": monthly(series),
        "rolling_30d": rolling(tdays),
        "correlation": correlation(by_algo),
        "attribution": attribution,
    }
