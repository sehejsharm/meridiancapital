"""Greeks for every trade, worked out from what each trade recorded.

A trade keeps its premium and the NIFTY level at entry and at exit (or the
desk finds the NIFTY level from the program's own status samples near those
moments). From those, Black-Scholes gives the implied volatility and the
Greeks the contract had at each end, and a first-order split of the trade's
result:

* **NIFTY's move** — the average of the two deltas times the points NIFTY
  moved, times the quantity;
* **time decay** — the average theta times the days held, times the quantity;
* **volatility** — the average vega times the change in implied volatility;
* **the rest** — gamma and everything a first-order split leaves out.

Display only: nothing here reaches a program.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import lru_cache

from engine import greeks as G
from engine.clock import now_ist

SPOT_WINDOW_MIN = 5      # a status sample this close to entry or exit stands in for a missing NIFTY level
# The levels already found, by (database, algorithm, moment): what a program reported around a past moment does not
# change, and the Blotter asks for every trade's entry and exit again every 30 seconds.
_SPOTS: dict[tuple, float] = {}
_SPOTS_KEPT = 8192


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f else None


def _ts(v) -> datetime | None:
    try:
        return datetime.fromisoformat(str(v).replace(" ", "T")[:19])
    except (TypeError, ValueError):
        return None


def at(premium, spot, strike, expiry, side, when: datetime | None, qty) -> dict | None:
    """IV and Greeks of one contract at one moment; None when they cannot be solved."""
    try:
        g = _at(premium, spot, strike, expiry, side, when, qty)
    except TypeError:            # an unhashable argument: worked out without the memo
        g = _at.__wrapped__(premium, spot, strike, expiry, side, when, qty)
    return dict(g) if g is not None else None


# A pure function of its arguments, and the blotter asks it twice per trade on every visit (a
# few hundred implied-volatility solves, most of /api/trades' time). Results are copied out.
@lru_cache(maxsize=4096)
def _at(premium, spot, strike, expiry, side, when: datetime | None, qty) -> dict | None:
    premium, spot, strike = _num(premium), _num(spot), _num(strike)
    if not (premium and spot and strike and when) or side not in ("CE", "PE"):
        return None
    try:
        exp = date.fromisoformat(str(expiry)[:10])
    except ValueError:
        return None
    g = G.greeks(premium, spot, strike, G.years_to_expiry(when, exp), side)
    if g is None:
        return None
    q = int(qty or 0)
    return {"iv": round(g.iv * 100, 2), "delta": round(g.delta, 3), "gamma": round(g.gamma, 5),
            "theta": round(g.theta, 2), "vega": round(g.vega, 2), "spot": round(spot, 2),
            "delta_position": round(g.delta * q, 1) if q else None,
            "theta_position": round(g.theta * q, 0) if q else None,
            "dte": (exp - when.date()).days}


def spot_near(db, algo_id: str | None, when: datetime | None) -> float | None:
    """The NIFTY level a program reported closest to ``when`` (within a few minutes)."""
    if when is None or not algo_id:
        return None
    key = (str(getattr(db, "path", id(db))), algo_id, when)
    known = _SPOTS.get(key)
    if known is not None:
        return known
    lo = (when - timedelta(minutes=SPOT_WINDOW_MIN)).isoformat(timespec="seconds")
    hi = (when + timedelta(minutes=SPOT_WINDOW_MIN)).isoformat(timespec="seconds")
    try:
        # The two + keep SQLite on the index by time, which holds a few minutes' samples. Given the choice it takes
        # the one by algorithm and day and walks that whole day for each lookup: 40 ms against 6 ms for the 1,000
        # lookups of 500 trades (a year of samples).
        with db.conn() as c:
            rows = c.execute("SELECT ts, spot FROM equity_samples WHERE ts BETWEEN ? AND ? AND +algo_id = ? "
                             "AND +session_date = ? AND spot IS NOT NULL ORDER BY id",
                             (lo, hi, algo_id, when.date().isoformat())).fetchall()
    except Exception:
        return None
    best = min(rows, key=lambda r: abs((_ts(r["ts"]) or when) - when), default=None)
    if best is None:
        return None
    spot = float(best["spot"])
    if when < now_ist() - timedelta(minutes=2 * SPOT_WINDOW_MIN):   # every sample near it is in
        if len(_SPOTS) >= _SPOTS_KEPT:
            _SPOTS.clear()
        _SPOTS[key] = spot
    return spot


def for_trade(db, t: dict) -> dict:
    """Greeks at entry and exit, and the split of the result. Missing pieces are None, never guessed.

    Lots added later at another price (v25): the entry is the first lots' price, and there is no split, because the
    added ones did not go through the whole move."""
    from app.research import first_price

    entry_ts, exit_ts = _ts(t.get("entry_ts")), _ts(t.get("exit_ts"))
    spot_in = _num(t.get("spot_entry")) or spot_near(db, t.get("algo_id"), entry_ts)
    spot_out = _num(t.get("spot_exit")) or (spot_near(db, t.get("algo_id"), exit_ts) if exit_ts else None)
    qty = t.get("qty") or ((t.get("lots") or 0) * 65)
    side = t.get("side")
    first = first_price(db, t)
    g_in = at(first or t.get("entry_prem"), spot_in, t.get("strike"), t.get("expiry"), side, entry_ts,
              None if first else qty)
    g_out = at(t.get("exit_prem"), spot_out, t.get("strike"), t.get("expiry"), side, exit_ts, qty) if exit_ts else None
    split = None
    if g_in and g_out and qty and not first:
        avg = lambda k: (g_in[k] + g_out[k]) / 2  # noqa: E731
        held_days = max(0.0, (exit_ts - entry_ts).total_seconds() / 86400)
        move = round(avg("delta") * qty * (spot_out - spot_in), 2)
        decay = round(avg("theta") * qty * held_days, 2)
        vol = round(avg("vega") * qty * (g_out["iv"] - g_in["iv"]), 2)
        gross = _num(t.get("gross"))
        if gross is None and _num(t.get("exit_prem")) is not None:
            gross = (float(t["exit_prem"]) - float(t["entry_prem"])) * qty
        split = {"nifty_move": move, "time_decay": decay, "volatility": vol,
                 "rest": round(gross - move - decay - vol, 2) if gross is not None else None,
                 "gross": round(gross, 2) if gross is not None else None,
                 "nifty_points": round(spot_out - spot_in, 2), "iv_change": round(g_out["iv"] - g_in["iv"], 2)}
    return {"entry": g_in, "exit": g_out, "split": split}


def brief(db, t: dict) -> dict:
    """The few figures a blotter row shows: delta and IV at entry, delta at exit."""
    g = for_trade(db, t)
    return {"delta_in": (g["entry"] or {}).get("delta"), "iv_in": (g["entry"] or {}).get("iv"),
            "delta_out": (g["exit"] or {}).get("delta")}
