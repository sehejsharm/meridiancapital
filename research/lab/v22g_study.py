"""v22 green-exit study runner (round 2).

    MERIDIAN_LAB_DATA=<data> python -I v22g_study.py <lab dir> <out dir> <axis: U|L|R|S|C>

Protocol, fixed before any result of this round was seen:
  1. Every candidate is scored on all 737 trades, realistic fills, Rs 0 and Rs 1 slippage, and minute-close fills.
  2. P1 screen (2021-05-24 .. 2024-03-21 only): P1 net > v21's, P1 net with Rs 1 slippage > v21's, P1 profit factor,
     Sharpe and Sortino > v21's, P1 max drawdown no deeper than v21's. Ranked by P1 net.
  3. The top 3 of each axis on P1 (and only those) are read on P2 and put to the owner's gate (v22g.gate).
  4. Combinations only of single-axis settings that passed the P1 screen.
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
import v22g  # noqa: E402

_T = None
KEEP = ("n", "net", "p1", "p2", "win", "aw", "al", "pf", "sharpe", "sortino", "maxdd", "worst_run", "years")
KEEP_P = ("net", "pf", "sharpe", "sortino", "maxdd")


def _init():
    global _T
    _T = lab.load()


def summarise(r0, r1, rc, kw, tag):
    out = dict(kw=kw, tag=tag)
    out["s0"] = {k: v for k, v in v22g.pstats(r0).items() if k in KEEP}
    out["s1"] = {k: v for k, v in v22g.pstats(r1).items() if k in KEEP}
    out["sc"] = {k: v for k, v in v22g.pstats(rc).items() if k in KEEP}
    for per in ("P1", "P2"):
        out[per] = {k: v for k, v in v22g.pstats(r0, per).items() if k in KEEP_P}
        out[per + "_1"] = {k: v for k, v in v22g.pstats(r1, per).items() if k in KEEP_P}
    out["kept"] = v22g.kept(_T, r0) if not tag.startswith("S") else None
    out["nets0"] = [x["net"] for x in r0]
    out["nets1"] = [x["net"] for x in r1]
    out["why"] = sorted({x["why"] for x in r0})
    return out


def runs(kw):
    rule = v22g.Green(**kw)
    return lab.run(_T, rule), lab.run(_T, rule, slip=1.0), lab.run(_T, rule, realistic=False)


def score(job):
    tag, kw = job
    if tag.startswith("S"):
        book_kw, ride_kw, share = kw["book"], kw["ride"], kw["share"]
        b, r = runs(book_kw), runs(ride_kw)
        lots = 2 if share == 0.5 else 3
        legs = [v22g.scale_out(b[i], r[i], share, lots) for i in range(3)]
        return summarise(*legs, kw, tag)
    return summarise(*runs(kw), kw, tag)


ARMS = ((0.0, 0.0), (0.1, 0.0), (0.2, 0.0), (0.0, 0.3), (0.2, 0.3))
REPL = ((None, 0.40), (0.3, 0.40), (0.5, 0.40))


def grid(axis):
    G = []
    if axis == "U":
        for (ga, pa), (rf, wd) in itertools.product(ARMS, REPL):
            base = dict(green_arm=ga, peak_arm=pa, replace_from=rf, wide=wd)
            for n in (3, 5, 10, 15, 20, 30):
                G.append(("U-swing", dict(base, spot="swing", spot_n=n)))
            for k in (2, 3, 4, 6, 8):
                G.append(("U-chand", dict(base, spot="chand", spot_k=k)))
            for e in ((5, 13), (9, 21), (13, 34), (21, 55)):
                G.append(("U-ema", dict(base, spot="ema", ema=e)))
            for f, mm in itertools.product((0.3, 0.4, 0.5, 0.6), (0.001, 0.002, 0.003)):
                G.append(("U-retrace", dict(base, spot="retrace", f=f, min_move=mm)))
    elif axis == "L":
        for at, w in itertools.product((0.4, 0.5, 0.6, 0.8, 1.0), (0.10, 0.125, 0.15, 0.175)):
            G.append(("L-trail", dict(late_at=at, late_w=w)))
        for at, wk, vx in itertools.product((0.4, 0.5, 0.6, 0.8), (0.2, 0.33), (None, 2.0, 3.0)):
            G.append(("L-blowoff", dict(late_at=at, late_w=1.0, late_wick=wk, late_vol=vx)))
        for lv, mn in itertools.product((0.3, 0.35, 0.4, 0.5, 0.6), (120, 150, 180, 210, 240)):
            if (lv, mn) != (0.4, 180):
                G.append(("L-latetp", dict(ltp_level=lv, ltp_min=mn)))
    elif axis == "R":
        for ref, beta, (lo, hi) in itertools.product((150, 175, 200, 225), (0.25, 0.5, 1.0), ((0.15, 0.40), (0.10, 0.45))):
            G.append(("R-premium", dict(prem_ref=ref, prem_beta=beta, w_min=lo, w_max=hi)))
        for k, n, (lo, hi) in itertools.product((2, 3, 4, 5, 6, 8), (5, 10, 20), ((0.15, 0.40), (0.10, 0.45))):
            G.append(("R-atr", dict(atr_k=k, atr_n=n, w_min=lo, w_max=hi)))
        for ck, cw in itertools.product(("13:30", "14:00", "14:30", "14:45"), (0.10, 0.125, 0.15, 0.175)):
            G.append(("R-clock", dict(clock=ck, clock_w=cw)))
        for w in (0.15, 0.175, 0.225, 0.25, 0.30):
            G.append(("R-dte2", dict(dte2_w=w)))
    elif axis == "S":
        books = [dict(tp=x) for x in (0.3, 0.4, 0.5, 0.6, 0.8, 1.0)]
        books += [dict(thrust=(n, x), green_arm=0.1) for n, x in itertools.product((5, 10), (0.15, 0.25))]
        rides = [dict(), dict(ltp_level=99.0), dict(replace_from=0.3, wide=0.35), dict(replace_from=0.3, wide=0.45)]
        for bk, rd, sh in itertools.product(books, rides, (0.5, 1 / 3)):
            G.append(("S-scale", dict(book=bk, ride=rd, share=sh)))
    elif axis == "D":
        for k, at in itertools.product((0.5, 1.0, 2.0, 3.0), (0.2, 0.3, 0.4, 0.5)):
            G.append(("U-diverge", dict(div_k=k, div_arm=at)))
    elif axis == "B":   # blow-off: sell, or only tighten (round 2b, after the SENSEX cross-check)
        for at, wk, vx, act in itertools.product((0.4, 0.5, 0.6), (0.2, 0.33), (2.0, 3.0),
                                                 ("exit", 0.05, 0.075, 0.10, 0.125, "low")):
            G.append(("L-blow-" + str(act), dict(late_at=at, late_w=1.0, late_wick=wk, late_vol=vx, blow_act=act)))
    elif axis == "C":
        G += [(t, kw) for t, kw in json.load(open(os.environ["COMBOS"]))]
    return G


def main():
    out, axis = sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    jobs = [("BASE", {})] + grid(axis)
    with Pool(int(os.environ.get("NPROC", os.cpu_count() or 2)), initializer=_init) as pool:
        rows = pool.map(score, jobs, chunksize=2)
    with open(os.path.join(out, f"g_{axis}.json"), "w") as fh:
        json.dump(rows, fh, default=str)
    print(axis, len(rows) - 1, "candidates ->", out)


if __name__ == "__main__":
    main()
