"""v28 limit-entry study (Dec 2026, asked for by the owner: slippage). The program buys with a MARKET order; the only
way to guarantee no slippage is a BUY LIMIT at the signal price, which fills only if the option trades back to it.
On the real 1-minute data: for v22 prospect final's trades (late take-profit as the program runs it, two lots), a limit
at the signal minute's close (+0 to +0.50) left resting for 1, 2 or 5 minutes - which trades never fill (the minute
lows never reach the limit), and what those trades earned.

Result: a limit at the signal price misses 3.7-8.7% of trades and the misses carry 14.4-15.6% of the net profit
(61-89% of them winners: the trades that run away at once are the breakouts that work). Even +0.50 above the signal
misses 1.9-3.7% of trades carrying 9.2-13.8% of the net. Live entry slippage measured from the program's own log
(fill against the LTP it read before ordering) is a small fraction of that, so market entries stay.

    MERIDIAN_LAB_DATA=... python -I v28_limit_entry.py
"""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lab  # noqa: E402
import v24_engine as E  # noqa: E402


def main():
    T = lab.load()
    D = E.pack(T)
    ent = np.array([float(t["entry"]) for t in T])
    px, _why, _k = E.sim_all(D, E.default(LTP_MODE=1.0))
    net = np.array([(float(x) - e) * 130 - lab.charges(e, float(x), 130) for x, e in zip(px, ent)])
    tot = net.sum()
    top = np.argsort(-net)[: len(net) // 10]
    print(f"v22 two lots: {len(T)} trades")
    for off in (0.0, 0.05, 0.10, 0.25, 0.50):
        for N in (1, 2, 5):
            miss = np.array([not np.any(np.asarray(t["l"][:N], float) <= e + off + 1e-9) for t, e in zip(T, ent)])
            m = net[miss]
            print(f"limit signal+{off:.2f}, {N} min: misses {100 * miss.mean():4.1f}% of trades, "
                  f"{100 * m.sum() / tot:5.1f}% of net, winners {100 * (m > 0).mean() if len(m) else 0:3.0f}%, "
                  f"top-10% trades missed {np.isin(top, np.where(miss)[0]).sum()}")
    g = np.array([float(t["o"][0]) - e for t, e in zip(T, ent)])
    print("next minute's open minus the signal close: mean %.2f, median %.2f" % (g.mean(), np.median(g)))


if __name__ == "__main__":
    main()
