"""v22 study runner: scores profit-side exit candidates against v21 on the 737 real trades.

    MERIDIAN_LAB_DATA=<data> python -I v22_study.py <lab dir> <out dir> <stage>

Protocol (fixed before any result was seen):
  * Every candidate keeps v21's entries, sizing, -30% stop and loser exits; it only adds a floor >= entry once the
    trade is up IN_PROFIT (+11.1%) or more, never more than 10% below the peak (hard ceiling, by construction).
  * Settings are chosen on P1 only (trades before 2024-03-22). P2 (2024-03-22 .. 2026-05-27) is the holdout.
  * A candidate is accepted only if it passes w7_metrics.pass_test against v21 (up in P1, not down in P2, the same
    with Rs 1 slippage, worst losing run no deeper in either half, better or equal in >= 4 of 6 years) AND is not
    worse than v21 in total under the optimistic minute-close fill model.
Results (rupee figures) are written to <out dir>, outside the repository.
"""
from __future__ import annotations

import itertools
import json
import os
import sys
from multiprocessing import Pool

LAB = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LAB)
import lab  # noqa: E402
import v22  # noqa: E402
import w7_metrics as M  # noqa: E402

_T = None


def _init():
    global _T
    _T = lab.load()


def score(kw):
    rule = v22.PeakLock(**kw) if kw is not None else v22.V21()
    r0 = lab.run(_T, rule)
    r1 = lab.run(_T, rule, slip=1.0)
    rc = lab.run(_T, rule, realistic=False)
    s0, s1, sc = M.stats(r0), M.stats(r1), M.stats(rc)
    gb = v22.giveback_summary(v22.audit(_T, r0))
    gbc = v22.giveback_summary(v22.audit(_T, rc))
    keep = ("n", "net", "p1", "p2", "win", "aw", "al", "pf", "sharpe", "sortino", "maxdd", "worst_run", "years")
    return dict(kw=kw, name=rule.name, s0={k: s0[k] for k in keep}, s1={k: s1[k] for k in keep},
                sc={k: sc[k] for k in keep}, gb=gb, gbc=gbc,
                why=sorted({x["why"] for x in r0}), res0=[(x["d"], x["net"], x["why"]) for x in r0],
                res1=[(x["d"], x["net"]) for x in r1])


def grid(stage):
    G = []
    if stage == "A":     # plain peak lock: ceiling x arm point x keep/drop v21's late take-profit
        for g, arm, ltp in itertools.product((0.10, 0.09, 0.08, 0.07, 0.06, 0.05),
                                             (None, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50), (True, False)):
            if arm is not None and arm < 1 / (1 - g) - 1:
                continue
            G.append(dict(g_hi=g, arm=arm, late_tp=ltp))
    elif stage == "B":   # ratchet: g_hi at arm -> g_lo at +ramp
        for g, lo, ramp, arm, ltp in itertools.product((0.10, 0.09, 0.08), (0.07, 0.05, 0.04, 0.03),
                                                       (0.4, 0.6, 1.0, 1.5), (None, 0.20, 0.30), (True, False)):
            if lo < g:
                G.append(dict(g_hi=g, g_lo=lo, ramp=ramp, arm=arm, late_tp=ltp))
    elif stage == "C":   # one modifier at a time on the plain 10% lock (arm at +11.1% and at +20/30%)
        for arm in (None, 0.20, 0.30):
            for ltp in (True, False):
                base = dict(g_hi=0.10, arm=arm, late_tp=ltp)
                for n, sg in itertools.product((5, 10, 15, 20, 30, 45), (0.03, 0.05, 0.07)):
                    G.append(dict(base, stall_n=n, stall_g=sg))
                for n, x, tg in itertools.product((3, 5, 10), (0.10, 0.15, 0.25), (0.03, 0.05, 0.07)):
                    G.append(dict(base, thrust_n=n, thrust_x=x, thrust_g=tg))
                for tk in (0.01, 0.02, 0.03, 0.05):
                    G.append(dict(base, time_k=tk, g_floor=0.03))
                for ak, an in itertools.product((1.5, 2, 3, 4, 6), (5, 10, 20)):
                    G.append(dict(base, atr_k=ak, atr_n=an, g_floor=0.03))
                for w, vx, eg in itertools.product((0.2, 0.33), (None, 2.0, 3.0), (0.03, 0.05)):
                    G.append(dict(base, wick=w, vol_x=vx, exh_g=eg))
    elif stage == "D":   # take-profit into strength + the floor below it
        for tp, g, arm, ltp in itertools.product((0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 0.6, 0.75, 1.0, 1.5),
                                                 (0.10, 0.07, 0.05), (None, 0.20, 0.30), (True, False)):
            if arm is None or arm < tp:
                G.append(dict(g_hi=g, arm=arm, tp=tp, late_tp=ltp))
    elif stage == "T":   # tick-level floor (sensitivity: the floor crossed inside a minute books at the floor)
        for g, arm, ltp in itertools.product((0.10, 0.08, 0.05), (None, 0.15, 0.20, 0.30, 0.50), (True, False)):
            G.append(dict(g_hi=g, arm=arm, late_tp=ltp, tick=True))
    elif stage == "F":   # the price of the ceiling: the same lock with ceilings above 10% (research only)
        for g, arm, ltp in itertools.product((0.10, 0.12, 0.15, 0.18, 0.20, 0.25, 0.30), (None, 0.20, 0.30, 0.50),
                                             (True, False)):
            G.append(dict(g_hi=g, arm=arm, late_tp=ltp, ceil=max(0.10, g)))
    elif stage == "E":   # clock tightening only (afternoon), on top of v21's own trail
        for hm, cg, arm in itertools.product(("13:30", "14:00", "14:30", "14:45", "15:00"), (0.03, 0.05, 0.07, 0.10),
                                             (None, 0.20, 0.30)):
            G.append(dict(g_hi=0.30, arm=arm if arm is not None else 0.111, clock=hm, clock_g=cg, ceil=0.30))
    elif stage == "V21":
        G.append(None)
    return G


def main():
    out, stage = sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    G = grid(stage)
    if stage != "V21":
        G = [None] + G
    with Pool(int(os.environ.get("NPROC", os.cpu_count() or 2)), initializer=_init) as pool:
        rows = pool.map(score, G, chunksize=1)
    with open(os.path.join(out, f"stage_{stage}.json"), "w") as fh:
        json.dump(rows, fh, default=str)
    print(stage, len(rows), "candidates ->", out)


if __name__ == "__main__":
    main()
