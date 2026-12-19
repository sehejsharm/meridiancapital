"""v26 sizing options (Dec 2026, asked for by the owner): the same v22 prospect final trades (exits as the program runs
them, late take-profit as a resting limit) on an account from Rs 2,00,000, under different lot rules. Charges on the
real quantity; drawdowns on closing equity after each trade day, in percent of the running peak. Research only:
sizing is the owner's decision. Results are printed, not stored in the repository.

  ladder L      one lot per Rs L of balance (v21: L = 1,00,000), v21's rupee risk cap (Rs 6,000 a ladder lot, at least
                Rs 9,000, at the 30% stop) and the 30% drawdown halt
  fixed n       always n lots
  risk r%       lots = r% of equity / (premium x 65 x 30%): every trade risks about r% of the account at the stop
                (fewer lots on dear options), at least one lot, the halt kept
  ladder + cut  the ladder, lots halved (at least one) while equity is more than X% below its peak
Bootstrap: month blocks of the trade sequence resampled (2,000 draws): the 95th percentile drawdown and the chance of
a drawdown deeper than 25% / 35%.

    MERIDIAN_LAB_DATA=... python -I v26_sizing.py
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import lab  # noqa: E402
import v23  # noqa: E402
import v24_engine as E  # noqa: E402

START, YEARS = 200_000.0, None


def lots(rule, eq, peak, prem):
    kind = rule[0]
    if kind == "fixed":
        return rule[1]
    if kind == "risk":
        return max(1, int(rule[1] * eq // (prem * lab.LOT * 0.30)))
    per = rule[1]
    ladder = max(1, int(eq // per))
    cap = max(6000 * ladder, 9000)
    n = min(ladder, int(cap // (prem * lab.LOT * 0.30)))
    if kind == "cut" and eq < peak * (1 - rule[2]):
        n = max(1, n // 2) if n > 0 else 0
    return n


def sim(seq, rule, slip=0.0, halt=0.30):
    eq = peak = START
    dd = 0.0
    nl, taken, worst = [], 0, 0.0
    for e, x in seq:
        if halt is not None and rule[0] != "fixed" and eq <= peak * (1 - halt):
            continue
        n = lots(rule, eq, peak, e)
        if n < 1:
            continue
        q = lab.LOT * n
        ee, xx = e + slip, x - slip
        pnl = (xx - ee) * q - lab.charges(ee, xx, q)
        worst = min(worst, pnl / eq)
        eq += pnl
        peak = max(peak, eq)
        dd = min(dd, (eq - peak) / peak)
        nl.append(n)
        taken += 1
    return eq, dd, float(np.mean(nl)) if nl else 0.0, taken, worst


def main():
    trades = v23.trades()
    D = E.pack(trades)
    res = E.results(D, E.default(LTP_MODE=1.0))
    seq = [(r["entry"], r["exit"]) for r in res]
    d0, d1 = trades[0]["d"], trades[-1]["d"]
    years = (np.datetime64(d1) - np.datetime64(d0)).astype(int) / 365.25
    months = [t["d"][:7] for t in trades]
    blocks = {}
    for i, m in enumerate(months):
        blocks.setdefault(m, []).append(i)
    keys = list(blocks)
    rng = np.random.default_rng(7)
    draws = []
    for _ in range(2000):
        pick = rng.choice(len(keys), len(keys), replace=True)
        draws.append([seq[i] for p in pick for i in blocks[keys[p]]])
    rules = [("ladder 1L (now)", ("ladder", 100_000)), ("ladder 1.5L", ("ladder", 150_000)),
             ("ladder 2L", ("ladder", 200_000)), ("fixed 2 lots", ("fixed", 2)), ("fixed 1 lot", ("fixed", 1)),
             ("risk 2%", ("risk", 0.02)), ("risk 3%", ("risk", 0.03)), ("risk 4%", ("risk", 0.04)),
             ("ladder 1L, half below -10%", ("cut", 100_000, 0.10)), ("ladder 1L, half below -15%", ("cut", 100_000, 0.15))]
    print(f"{len(trades)} trades {d0} .. {d1} ({years:.2f} years), start Rs {START:,.0f}")
    print(f"{'rule':28s} {'end':>12s} {'CAGR':>7s} {'CAGR s1':>8s} {'maxDD':>7s} {'MAR':>5s} {'p95 DD':>7s} "
          f"{'P>25%':>6s} {'P>35%':>6s} {'lots':>5s} {'worst tr':>8s} {'taken':>5s}")
    for name, rule in rules:
        end, dd, nl, taken, worst = sim(seq, rule)
        end1, dd1, _, taken1, _ = sim(seq, rule, slip=1.0)
        bd1 = np.array([sim(x, rule, slip=1.0)[1] for x in draws[:500]])
        cagr = (end / START) ** (1 / years) - 1
        cagr1 = (max(end1, 1.0) / START) ** (1 / years) - 1
        bd = np.array([sim(s, rule)[1] for s in draws])
        print(f"{name:28s} {end:>12,.0f} {cagr:>7.1%} {cagr1:>8.1%} {dd:>7.1%} {cagr / -dd if dd < 0 else math.inf:>5.2f} "
              f"{np.quantile(bd, 0.05):>7.1%} {np.mean(bd < -0.25):>6.0%} {np.mean(bd < -0.35):>6.0%} {nl:>5.1f} "
              f"{worst:>8.1%} {taken:>5d} | Rs1 slip: DD {dd1:.1%} MAR {cagr1 / -dd1 if dd1 < 0 else math.inf:.2f} "
              f"p95 {np.quantile(bd1, 0.05):.1%} taken {taken1}", flush=True)
    # Kelly (information): per trade, return on the rupees at risk at the stop
    R = np.array([((x - e) * lab.LOT - lab.charges(e, x)) / (e * lab.LOT * 0.30) for e, x in seq])
    f = R.mean() / (R ** 2).mean()
    print(f"Kelly (information): risk per trade at the stop, full Kelly {f:.1%} of equity, half Kelly {f / 2:.1%} "
          f"(mean return on risk {R.mean():.3f}, from all 5 years)")


if __name__ == "__main__":
    main()
