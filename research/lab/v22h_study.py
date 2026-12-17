"""v22 round 3 runner (trail triggers). Same protocol and output format as v22g_study.py.

    MERIDIAN_LAB_DATA=<data> python -I v22h_study.py <lab dir> <out dir> <stage: A|C|D|E|X>

Protocol, fixed before any result of this round was seen: settings ranked on P1 (2021-05-24 .. 2024-03-21) only;
the top 3 per family go to P2 and the owner's gate (v22g.gate); a finalist must then also (a) not lose on BANKNIFTY
or SENSEX, (b) beat the random-timing placebo on its changed trades, and (c) sit on a plateau (its neighbours on P1
also beat v21). X = combinations of P1-passing settings, from the JSON file named by COMBOS.
"""
from __future__ import annotations

import itertools
import json
import os
import statistics
import sys
from multiprocessing import Pool

LAB = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LAB)
import lab  # noqa: E402
import v22g  # noqa: E402
import v22h  # noqa: E402

KEEP = ("n", "net", "p1", "p2", "win", "aw", "al", "pf", "sharpe", "sortino", "maxdd", "worst_run", "years")
KEEP_P = ("net", "pf", "sharpe", "sortino", "maxdd")
_T = None


def _init():
    global _T
    _T = lab.load()


def p1_median(which):
    t = [x for x in lab.load() if str(x["d"]) < v22g.P1_END]
    return statistics.median(v22h.ctx_feature(x, which) for x in t)


def score(job):
    tag, kw = job
    rule = v22h.Trigger(**kw)
    r0, r1, rc = lab.run(_T, rule), lab.run(_T, rule, slip=1.0), lab.run(_T, rule, realistic=False)
    out = dict(kw=kw, tag=tag)
    out["s0"] = {k: v for k, v in v22g.pstats(r0).items() if k in KEEP}
    out["s1"] = {k: v for k, v in v22g.pstats(r1).items() if k in KEEP}
    out["sc"] = {k: v for k, v in v22g.pstats(rc).items() if k in KEEP}
    for per in ("P1", "P2"):
        out[per] = {k: v for k, v in v22g.pstats(r0, per).items() if k in KEEP_P}
        out[per + "_1"] = {k: v for k, v in v22g.pstats(r1, per).items() if k in KEEP_P}
    out["kept"] = v22g.kept(_T, r0)
    out["nets0"] = [x["net"] for x in r0]
    out["nets1"] = [x["net"] for x in r1]
    out["why"] = sorted({x["why"] for x in r0})
    return out


def grid(stage):
    G = []
    if stage == "A":       # close-confirmed trail, peak from highs or closes, safety floor
        for conf, ref, buf in itertools.product((1, 3, 5), ("high", "close"), (None, 0.05, 0.10, 0.15)):
            G.append(("A-confirm", dict(conf=conf, peak_ref=ref, buffer=buf)))
        G.append(("B-peakclose", dict(peak_ref="close")))
    elif stage == "C":     # NIFTY-confirmed trail
        for k, conf, buf in itertools.product((0.5, 1.0, 1.5, 2.0, 3.0), (1, 3), (None, 0.10)):
            G.append(("C-spotconf", dict(spot_conf=k, conf=conf, buffer=buf)))
    elif stage == "D":     # width from the day's context at entry
        for f, b in itertools.product(("chan", "iv", "mrange"), (-1.0, -0.5, 0.5, 1.0)):
            G.append(("D-context", dict(ctx=f, ctx_beta=b, ctx_med=p1_median(f))))
    elif stage == "E":     # measured move
        for x, w in itertools.product((0.5, 1.0, 1.5, 2.0, 3.0), (0.10, 0.125, 0.15)):
            G.append(("E-measured", dict(mm_x=x, mm_w=w)))
    elif stage == "F":     # open interest build-up against the position
        for n, x, arm in itertools.product((2, 3, 5), (0.02, 0.05, 0.10), (0.2, 0.3, 0.5)):
            G.append(("F-oi", dict(oi_n=n, oi_x=x, oi_arm=arm)))
    elif stage == "G":     # side-specific width, break-even offset
        for side, m in itertools.product(("PE", "CE"), (0.75, 0.85, 1.15, 1.3)):
            G.append(("G-side", dict(side_m={side: m})))
        for off in (0.02, 0.04, 0.06, 0.08):
            G.append(("H-beoff", dict(be_off=off)))
    elif stage == "I":     # IV-driven gain
        for x, d, mode in itertools.product((0.2, 0.25, 0.3, 0.4), (0.01, 0.02, 0.03, 0.04, 0.05), ("first", "any")):
            G.append(("I-ivgain-" + mode, dict(iv_x=x, iv_d=d, iv_mode=mode)))
    elif stage == "X":
        G += [(t, kw) for t, kw in json.load(open(os.environ["COMBOS"]))]
    return G


def main():
    out, stage = sys.argv[2], sys.argv[3]
    os.makedirs(out, exist_ok=True)
    jobs = [("BASE", {})] + grid(stage)
    with Pool(int(os.environ.get("NPROC", os.cpu_count() or 2)), initializer=_init) as pool:
        rows = pool.map(score, jobs, chunksize=1)
    with open(os.path.join(out, f"h_{stage}.json"), "w") as fh:
        json.dump(rows, fh, default=str)
    print(stage, len(rows) - 1, "candidates ->", out)


if __name__ == "__main__":
    main()
