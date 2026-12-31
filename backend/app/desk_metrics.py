"""The Deck's metrics panel: performance, the strategy against NIFTY, and the market.

* **Performance** — over every real-money trade, from Angel's figures: win rate,
  profit factor, expectancy, Sharpe and Sortino per trade, the deepest fall and
  where the account is against its best point, the current streak.
* **Against NIFTY** — each trading day's result as a share of that morning's
  balance, against NIFTY's change that day. Beta is how much the results move
  with NIFTY; alpha is what is left once that is taken out (Jensen's alpha,
  annualised over 252 days). Under 20 days it is shown as too few to mean much.
* **Market** — NIFTY's change today and India VIX (Yahoo's public feed, the
  same one the chart falls back to), and the chain's PCR, ATM IV and max pain.

Display only: it decides nothing about a trade.
"""

from __future__ import annotations

import json
import math
import threading
import time
import urllib.request

from app import ledger
from app import metrics_core as core

DAILY_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=1d&range=2y"
DAILY_TTL = 6 * 3600.0
QUOTE_TTL = 60.0
RETRY_SEC = 300.0          # after a failed fetch, try again this soon (keeping the last good figures)
PAGE_WAIT_SEC = 1.0        # how long a page waits for Yahoo's new figures before it shows the last ones
MIN_DAYS = 20
MAX_BYTES = 5_000_000      # of one answer; two years of days are about 60 KB
_cache: dict[str, dict] = {}
_lock = threading.Lock()


def _fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (meridian dashboard)"})
    with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - fixed https host
        return r.read(MAX_BYTES)


def daily_closes(sym: str = "%5ENSEI", fetch=None, ttl: float = DAILY_TTL, wait: float | None = None) -> dict[str, float]:
    """{YYYY-MM-DD: close} from Yahoo's daily chart, cached. Empty when unreachable.

    ``wait``: how long to wait for new figures; after that the last ones are given, and the new ones are there for
    whoever asks next. None waits as long as it takes: for a job that acts on them (the daily look for early signs).
    A page used to wait like that too, for NIFTY and then for VIX: 16 s with a Yahoo that does not answer."""
    with _lock:
        kept = _cache.setdefault(sym, {"at": 0.0, "v": {}})
        if time.time() - kept["at"] < ttl:
            return kept["v"]
        asking = kept.get("asking")
        if asking is None or not asking.is_alive():       # once for everyone who is waiting
            asking = threading.Thread(target=_ask, args=(kept, sym, fetch or _fetch, ttl), name="yahoo-closes", daemon=True)
            asking.start()
            kept["asking"] = asking
    asking.join(wait if kept["v"] or not wait else 3 * wait)      # with nothing to show yet, a little longer
    return kept["v"]


def _ask(kept: dict, sym: str, fetch, ttl: float) -> None:
    try:
        res = json.loads(fetch(DAILY_URL.format(sym=sym)))["chart"]["result"][0]
        out = {time.strftime("%Y-%m-%d", time.gmtime(int(ts) + 19_800)): float(c)
               for ts, c in zip(res["timestamp"], res["indicators"]["quote"][0]["close"]) if c is not None}
        kept.update(at=time.time(), v=out)
    except Exception:
        # Unreachable: keep showing the last good figures, and try again in a few minutes rather
        # than after the full six hours (a single failed fetch used to blank the market for that long).
        kept["at"] = time.time() - ttl + min(RETRY_SEC, ttl)


def vix_closes(fetch=None, wait: float | None = None) -> dict[str, float]:
    return daily_closes("%5EINDIAVIX", fetch, ttl=QUOTE_TTL * 30, wait=wait)


def _f(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def performance(trades: list[dict], openings: dict | None = None, rf: float = core.DEFAULT_RF) -> dict:
    """Every real-money trade since inception, from Angel's net where known
    (app.metrics_core's definitions: the same figures Reports and the tear sheet give).

    ``openings`` ({session_date: opening balance}) adds the drawdown in %, the
    return on opening capital and the annualised, daily-return figures."""
    s = core.summarise(trades, openings, rf=rf, mode="live")
    if not s["trades"]:
        return {"trades": 0}
    return {
        "trades": s["trades"], "net": s["net"], "wins": s["wins"], "losses": s["losses"],
        "win_rate": s["win_rate"], "profit_factor": s["profit_factor"], "expectancy": s["expectancy"],
        "avg_win": s["avg_win"], "avg_loss": s["avg_loss"], "payoff": s["payoff"],
        "sharpe_per_trade": s["sharpe_per_trade"], "sortino_per_trade": s["sortino_per_trade"],
        # Rupees below the running best, as a negative number (the panel's convention).
        "max_drawdown": -s["max_drawdown_rs"] + 0.0, "from_best": -s["current_drawdown_rs"] + 0.0,
        "max_drawdown_pct": s["max_drawdown_pct"], "max_drawdown_duration_days": s["max_drawdown_duration_days"],
        "return_pct": s["return_pct"], "opening_capital": s["opening_capital"],
        "opening_capital_date": s["opening_capital_date"],
        "streak": s["streak"],
        "annualised": s["daily"],
        "rolling_30d": s["rolling_30d"][-1] if s["rolling_30d"] else None,
    }


def against_market(trades: list[dict], openings: dict, closes: dict[str, float]) -> dict:
    """Daily results against NIFTY: beta, Jensen's alpha (annualised), correlation, period returns."""
    live = [t for t in trades if t.get("mode") == "live" and t.get("exit_ts")]
    if not live or len(closes) < 2:
        return {"available": False, "reason": "needs real-money trades and NIFTY's daily closes"}
    first = min(str(t["session_date"]) for t in live)
    pnl: dict[str, float] = {}
    for t in live:
        n = _f(t.get("net_angel")) if t.get("net_angel") is not None else _f(t.get("net"))
        if n is not None:
            pnl[str(t["session_date"])] = pnl.get(str(t["session_date"]), 0.0) + n
    days = sorted(d for d in closes if d >= first)
    prev_days = sorted(closes)
    rs, rm, bal = [], [], None
    for d in days:
        i = prev_days.index(d)
        if i == 0:
            continue
        m = closes[d] / closes[prev_days[i - 1]] - 1
        if openings.get(d) is not None:
            bal = float(openings[d])
        if not bal:
            continue
        rs.append(pnl.get(d, 0.0) / bal)
        rm.append(m)
    n = len(rs)
    if n < 2:
        return {"available": False, "reason": "too few trading days yet"}
    ms, mm = sum(rs) / n, sum(rm) / n
    cov = sum((a - ms) * (b - mm) for a, b in zip(rs, rm)) / (n - 1)
    var_m = sum((b - mm) ** 2 for b in rm) / (n - 1)
    var_s = sum((a - ms) ** 2 for a in rs) / (n - 1)
    beta = cov / var_m if var_m else None
    alpha_d = ms - (beta or 0.0) * mm
    corr = cov / math.sqrt(var_m * var_s) if var_m and var_s else None
    strat = math.prod(1 + r for r in rs) - 1
    mkt = math.prod(1 + r for r in rm) - 1
    return {
        "available": True, "days": n, "since": first, "enough": n >= MIN_DAYS,
        "alpha_annual": round(alpha_d * 252, 4), "alpha_daily": round(alpha_d, 6),
        "beta": round(beta, 3) if beta is not None else None, "correlation": round(corr, 3) if corr is not None else None,
        "strategy_return": round(strat, 4), "nifty_return": round(mkt, 4), "excess": round(strat - mkt, 4),
    }


def market(db, chain: dict | None, fetch=None, wait: float | None = None) -> dict:
    until = time.monotonic() + (wait or 0)
    vix_closes(fetch, wait=0)                  # asked for now, while NIFTY's are waited for
    nifty = daily_closes("%5ENSEI", fetch, wait=wait)
    vix = vix_closes(fetch, wait and max(0.0, until - time.monotonic()))
    days = sorted(nifty)
    a = (chain or {}).get("analytics") or {}
    out = {
        "nifty_close": nifty[days[-1]] if days else None,
        "nifty_change_pct": round((nifty[days[-1]] / nifty[days[-2]] - 1) * 100, 2) if len(days) >= 2 else None,
        "nifty_as_of": days[-1] if days else None,
        "vix": vix[sorted(vix)[-1]] if vix else None,
        "pcr_oi": a.get("pcr_oi"), "atm_iv": a.get("atm_iv"), "max_pain": a.get("max_pain"),
        "call_wall": a.get("max_call_oi"), "put_wall": a.get("max_put_oi"),
    }
    return out


def build(db, fetch=None, wait: float | None = None) -> dict:
    from app import market as mk

    algo = ledger.live_algo(db)
    rows = ledger.reconcile(db, db.trades(limit=5000, algo_id=algo)) if algo else []
    opens = ledger.openings(db, algo) if algo else {}
    chain = mk.option_chain(db)
    of_market = market(db, chain if chain.get("available") else None, fetch, wait)
    return {"performance": performance(rows, opens),
            "vs_nifty": against_market(rows, opens, daily_closes("%5ENSEI", fetch, wait=0)), "market": of_market}
