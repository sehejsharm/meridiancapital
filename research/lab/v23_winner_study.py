"""Runner for the v23 winners study (`v23_winner.py`). Grids are registered below and scored on 2021-24 ONLY
(`v23.p1`); 2024-26 was looked at only for the shortlist (`FINAL`, then `FINAL_LAG1` after the lag-0 look-ahead was
found). 220 variants on 2021-24 (s1 140, s2 55, s3 4, s4 21), 7 looked at on 2024-26.

    MERIDIAN_LAB_DATA=<data> python -I v23_winner_study.py <out dir> s1|s2|s3|s4|final|final1|conv|placebo
"""
from __future__ import annotations

import itertools
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v23  # noqa: E402
import v23_winner as W  # noqa: E402

# ---- stage 1: pre-registered grids (140 variants) ------------------------------------------------------------------
S1 = []
for arm, kref, h, act in itertools.product((0.20, 0.30), (0.0, 0.1, 0.25), (4, 6, 8, 10, 12), ("sell", 0.10)):
    S1.append(("cusum", f"W.CusumExit(arm={arm}, kref={kref}, h={h}, action={act!r})"))
for lam, c, arm, act in itertools.product((30, 60, 120), (0.1, 0.2, 0.3), (0.20, 0.30), ("sell", 0.10)):
    S1.append(("bocpd", f"W.BocpdExit(lam={lam}, c={c}, arm={arm}, action={act!r})"))
for zq, N, mode in itertools.product((1.5, 2.0, 2.5, 3.0), (30, 60, None), ("tighten", "replace")):
    S1.append(("touch", f"W.TouchTrail(zq={zq}, N={N}, mode={mode!r})"))
for q, meas, act in itertools.product((0.75, 0.9), ("range", "move"), ("sell", 0.10, 0.15)):
    S1.append(("range", f"W.RangeExit(q={q}, measure={meas!r}, action={act!r})"))
for c, lam in itertools.product((-0.1, 0.0, 0.1, 0.2), (60, 120)):
    S1.append(("latehold", f"W.LateHold(c={c}, lam={lam})"))

# ---- stage 2 (registered after stage 1, still P1 only): LateHold plateau and the pure removal of LATE_TP as the
# reference its BOCPD condition must beat; TouchTrail's neighbours (its stage-1 pass was isolated); one combination.
S2 = []
for c, lam in itertools.product((-1e9, -0.2, -0.1, -0.05, 0.0, 0.05, 0.1, 0.15, 0.2, 0.3), (30, 60, 120, 240)):
    S2.append(("latehold", f"W.LateHold(c={c}, lam={lam})"))
for s0, c in itertools.product((0.2, 0.5), (0.0, 0.1)):
    S2.append(("latehold", f"W.LateHold(c={c}, lam=60, s0={s0})"))
for zq, N in itertools.product((1.25, 1.5, 1.75), (90, 120, None)):
    S2.append(("touch", f"W.TouchTrail(zq={zq}, N={N}, mode='tighten')"))
for c in (0.0, 0.1):
    S2.append(("combo", f"W.LateHoldTouch(c={c}, lam=60, zq=1.5, N=None)"))

# ---- stage 3 (P1): LateHold at lam 30 with the touch trail
S3 = [("combo", f"W.LateHoldTouch(c={c}, lam=30, zq={zq}, N=None)") for c in (0.05, 0.1) for zq in (1.5, 1.75)]

# ---- the shortlist, fixed on P1 before 2024-26 was looked at (at most 5)
FINAL = ["W.LateHold(c=0.05, lam=30)", "W.LateHold(c=0.1, lam=30)", "W.TouchTrail(zq=1.5, N=None, mode='tighten')",
         "W.LateHoldTouch(c=0.05, lam=30, zq=1.5, N=None)", "W.LateHold(c=-1e9, lam=30)"]

# ---- stage 4 (P1): LateHold decided on the drift known when the minute began (lag=1, live-implementable). Found
# after the shortlist: lag=0 declines a +40% sale using the very minute that reached it (see LateHold).
S4 = [("latehold1", f"W.LateHold(c={c}, lam={lam}, lag=1)") for c in (-1e9, 0.0, 0.05, 0.1, 0.15, 0.2, 0.3)
      for lam in (30, 60, 120)]

FINAL_LAG1 = ["W.LateHold(c=0.1, lam=30, lag=1)", "W.LateHold(c=0.05, lam=30, lag=1)"]


def p1_trades():
    return [t for t in v23.trades() if str(t["d"]) < v23.P1_END]


def score_p1(expr):
    rule = eval(expr, {"W": W})
    res = v23.run(rule, which=p1_trades())
    base = [b for t, b in zip(v23.trades(), v23.base()) if str(t["d"]) < v23.P1_END]
    p = v23.p1(rule, res)
    ch = v23.changed(res, base)
    p.update(changed=ch[0], better=ch[1], worse=ch[2])
    return p


def run_stage(variants, out):
    rows = []
    t0 = time.time()
    for fam, expr in variants:
        p = score_p1(expr)
        p.update(fam=fam, expr=expr)
        rows.append(p)
        ok = p["dnet"] > 0 and p["dpf"] > 0 and p["dsharpe"] > 0 and p["ddd"] >= -1e-6
        print(f"{'*' if ok else ' '} {fam:8s} {expr:60s} dnet {p['dnet']:+9.0f} dpf {p['dpf']:+.3f} "
              f"dsh {p['dsharpe']:+.3f} ddd {p['ddd']:+7.0f} ch {p['changed']} ({p['better']}/{p['worse']})",
              flush=True)
    with open(out, "w") as fh:
        json.dump(rows, fh, indent=1)
    print(f"{len(rows)} variants, {time.time() - t0:.0f}s")
    return rows


def _mkt(d):
    return "LATE_TP" if (d is not None and isinstance(d, tuple) and d[0] == "LATE_TP") else d


class BaseMkt(v23.Base):
    """The base with LATE_TP sold at the next open after a close at or above +40% (instead of booked at +40%)."""

    def on_close(self, s):
        return _mkt(super().on_close(s))


class HoldMkt(W.LateHold):
    def on_close(self, s):
        return _mkt(super().on_close(s))


def conv():
    """LateHold against the base under the SAME late take-profit execution: the lab's (a close >= +40% books +40%),
    a market sale at the next open, and a resting +40% limit (LateTick)."""
    def cmp(name, b, c):
        rb, rc = v23.run(b), v23.run(c)
        sb, sc = v23.stats(rb), v23.stats(rc)
        d1 = v23.stats(rc, "P1")["net"] - v23.stats(rb, "P1")["net"]
        d2 = v23.stats(rc, "P2")["net"] - v23.stats(rb, "P2")["net"]
        print(f"{name:40s} dnet {100 * (sc['net'] / sb['net'] - 1):+.1f}% (P1 {d1:+.0f}, P2 {d2:+.0f}) "
              f"dpf {sc['pf'] - sb['pf']:+.3f} dsh {sc['sharpe'] - sb['sharpe']:+.3f} ddd {sc['maxdd'] - sb['maxdd']:+.0f}")
    for c in (0.05, 0.1, 0.15):
        cmp(f"lab: LateHold c{c} lag1", v23.Base(), W.LateHold(c=c, lam=30, lag=1))
        cmp(f"market: LateHold c{c} lag0", BaseMkt(), HoldMkt(c=c, lam=30, lag=0))
        cmp(f"market: LateHold c{c} lag1", BaseMkt(), HoldMkt(c=c, lam=30, lag=1))
        cmp(f"limit: LateTick c{c}", W.LateTick(None), W.LateTick(c=c, lam=30))


def placebo(c, lam, n=1000, seed=5):
    """(a) LateHold driven by the BOCPD drift of a random OTHER day at the same clock minute; (b) K random base
    LATE_TP trades held with no release rule. p-values (share of draws >= the rule), whole period and halves."""
    import bisect
    import random

    import lab
    T, B = v23.trades(), v23.base()
    idx = [i for i, b in enumerate(B) if b["why"] == "LATE_TP"]

    class Donor(W.LateHold):
        def __init__(self, donor):
            super().__init__(c=c, lam=lam, lag=1)
            self.donor = donor

        def drift(self, s, k):
            hm = s.t["hm"][k] if k >= 0 else s.t["pre_hm"][-1]
            hms, out = W.bocpd_full(self.donor[s.t["d"]], lam)
            return out[max(0, bisect.bisect_right(hms, hm) - 1)]

    def total(rs, which):
        return sum(r["net"] - B[i]["net"] for i, r in zip(idx, rs)
                   if which == "all" or (str(T[i]["d"]) < v23.P1_END) == (which == "P1"))
    sub = [T[i] for i in idx]
    act = lab.run(sub, W.LateHold(c=c, lam=lam, lag=1))
    got = {w: total(act, w) for w in ("all", "P1", "P2")}
    rng = random.Random(seed)
    dist = {w: [] for w in got}
    for _ in range(n):
        donor = {}
        for i in idx:
            j = i
            while j == i:
                j = rng.randrange(len(T))
            donor[T[i]["d"]] = T[j]
        r = lab.run(sub, Donor(donor))
        for w in dist:
            dist[w].append(total(r, w))
    pa = {w: (1 + sum(x >= got[w] for x in dist[w])) / (n + 1) for w in got}
    hold = lab.run(sub, W.LateHold(c=-1e9, lam=lam, lag=1))
    gain = [h["net"] - B[i]["net"] for i, h in zip(idx, hold)]
    K = sum((a["why"], a["xhm"], round(a["exit"], 2)) != (B[i]["why"], B[i]["xhm"], round(B[i]["exit"], 2))
            for i, a in zip(idx, act))
    db = [sum(rng.sample(gain, K)) for _ in range(20000)]
    pb = (1 + sum(x >= got["all"] for x in db)) / (len(db) + 1)
    print(f"LateHold c{c} l{lam} lag1: (a) other-day signal p {pa}; (b) {K} random holds of {len(idx)} p {pb:.4f}")


if __name__ == "__main__":
    outdir, stage = sys.argv[1], sys.argv[2]
    os.makedirs(outdir, exist_ok=True)
    if stage == "s1":
        run_stage(S1, os.path.join(outdir, "s1.json"))
    if stage == "s2":
        run_stage(S2, os.path.join(outdir, "s2.json"))
    if stage == "s3":
        run_stage(S3, os.path.join(outdir, "s3.json"))
    if stage == "s4":
        run_stage(S4, os.path.join(outdir, "s4.json"))
    if stage == "final1":
        for expr in FINAL_LAG1:
            v23.report(eval(expr, {"W": W}))
            print(flush=True)
    if stage == "conv":
        conv()
    if stage == "placebo":
        for c in (0.05, 0.1):
            placebo(c, 30)
    if stage == "final":
        out = []
        for expr in FINAL:
            rule = eval(expr, {"W": W})
            r = v23.report(rule)
            out.append(dict(expr=expr, ok=r["ok"], why=r["why"], rows=r["rows"], p1=r["p1"], changed=r["changed"]))
            print(flush=True)
        with open(os.path.join(outdir, "final.json"), "w") as fh:
            json.dump(out, fh, indent=1)
