"""Account simulation (Dec 2026): turns per-lot trade results into an account's equity curve, so that drawdowns can be
read as a percentage of the money in the account.

v21's sizing, as docs/PROGRAM_CHANGELOG.md describes it:
  * lot ladder: one lot per Rs 1,00,000 of balance, never fewer than one;
  * rupee risk cap per trade, premium x lots x 65 x stop (30%): Rs 6,000 for each lot of the ladder, never below
    Rs 9,000 - lots are cut until the trade fits, and a trade that does not fit with one lot is skipped;
  * drawdown halt: no new entries once equity is 30% below its peak.
Charges are computed on the real quantity (Angel's Rs 20 an order is per order, not per lot).

`run(trades, res)` uses the ladder; `run(trades, res, fixed=2)` always trades two lots (no ladder, no cap).
The drawdown is measured on closing equity after each trade day, from the running peak, in percent of that peak.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402

PER_LOT, CAP_PER_LOT, CAP_FLOOR, STOP, HALT = 100_000, 6_000, 9_000, 0.30, 0.30


def lots_for(equity: float, premium: float, per_lot=PER_LOT) -> int:
    ladder = max(1, int(equity // per_lot))
    cap = max(CAP_PER_LOT * ladder, CAP_FLOOR)
    return min(ladder, int(cap // (premium * lab.LOT * STOP)))


def run(trades, res, start=200_000.0, fixed=None, per_lot=PER_LOT, halt=HALT, size=None):
    """Equity curve of an account. `size(equity, peak, history) -> multiplier` optionally scales the ladder's lots
    (rounded down, at least one) for drawdown-control overlays; `history` is the list of past trade rupee results."""
    eq = peak = float(start)
    days: dict = {}
    hist: list = []
    worst_trade = 0.0
    taken = 0
    for t, r in sorted(zip(trades, res), key=lambda z: (str(z[0]["d"]), z[0]["ehm"])):
        if halt is not None and eq <= peak * (1 - halt):
            continue
        n = fixed if fixed else lots_for(eq, r["entry"], per_lot)
        if size is not None and n > 0:
            n = max(1, int(n * size(eq, peak, hist)))
        if n < 1:
            continue
        q = lab.LOT * n
        pnl = (r["exit"] - r["entry"]) * q - lab.charges(r["entry"], r["exit"], q)
        worst_trade = min(worst_trade, pnl / eq)
        eq += pnl
        hist.append(pnl)
        taken += 1
        days[str(t["d"])[:10]] = eq
        peak = max(peak, eq)
    pk, dd, dd_rs, at = float(start), 0.0, 0.0, (None, None)
    top = None
    for d, e in sorted(days.items()):
        if e > pk:
            pk, top = e, d
        if (e - pk) / pk < dd:
            dd, dd_rs, at = (e - pk) / pk, e - pk, (top, d)
    return dict(start=start, end=eq, maxdd_pct=dd, maxdd_rs=dd_rs, dd_from=at[0], dd_to=at[1], worst_trade_pct=worst_trade,
                taken=taken, years=_years(days, start))


def _years(days, start):
    out, prev = {}, float(start)
    for y in sorted({d[:4] for d in days}):
        last = [e for d, e in sorted(days.items()) if d[:4] == y][-1]
        out[y] = last / prev - 1
        prev = last
    return out
