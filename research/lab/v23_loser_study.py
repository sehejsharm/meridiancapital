"""v23 loser-family runner (Dec 2026). Pre-registered grids; every variant is CHOSEN on 2021-24 only (v23.p1). The
2024-26 half is looked at only for the final shortlist (stage F, at most 5 rules).

    MERIDIAN_LAB_DATA=<data> python -I v23_loser_study.py <out dir> <stage>      stages: A B C D E G H I F

Stage A  BayesBrk (replaces FAILED_BRK)
  A1 ref {level, entry} x vol entry252 x z {-0.5, -0.75, -1, -1.25, -1.5} x n0 {0, 10, 30, 60} x a0 {0, 1, 2}  (120)
  A2 ref level x vol {cal, rv} x z {-1.5, -2, -2.5, -3} x n0 {0, 10, 30, 60}, a0 0                              (32)
  A3 ref level, entry252, theta-adjusted x z {-0.75, -1, -1.25} x n0 {0, 30}                                     (6)
Stage B  SPRT
  B1 th1 = m, th0 {-m, 0}, m {0.03, 0.06, 0.1}, alpha = beta {0.1, 0.2, 0.3}, ref {level, entry}, mode {replace, add} (72)
  B2 confirm only (no lower exit; FAILED_BRK off once H1 is accepted): m {0.03, 0.06, 0.1}, th0 {-m, 0},
     alpha = beta {0.05, 0.1, 0.2}, ref {level, entry}                                                             (36)
Stage C  FirstPassage (added to the base): p {0.05, 0.1, 0.15, 0.2, 0.3} x target x {0, +0.2} x drift {zero,
  posterior n0 30, posterior n0 90} x vol {cal, rv}; theta on, from 5 minutes held                                  (60)
Stage E  empirical, fitted on 2021-24 states only (the minutes before the base's exit with the best price < +20%):
  E1 logistic P(the option closes at or above entry later in the trade, before the base's exit) -> Survival,
     p {0.05, 0.1, 0.15, 0.2, 0.25, 0.3}                                                                           (6)
Stage D  NearStop (the base's loser exits not taken within delta of the -30% stop): delta {0.05, 0.075, 0.1, 0.125,
  0.15} x which {all three, REVBRK, PDH, SIGBRK, REVBRK + PDH}                                                     (25)
Stage G  MaxTest (reflection principle on NIFTY's running maximum under H1): k {0.5, 1, 1.5} x alpha {0.01, 0.025,
  0.05, 0.1} x min_held {15, 30}, vol rv                                                                            (24)
Stage H  expected value of holding (BayesBrk z = 0, theta-adjusted, optimistic prior a0 = n0 x th0): n0 {30, 60, 120}
  x th0 {0.05, 0.1, 0.15} x ref {level, entry} x {replace FAILED_BRK, keep it}                                     (36)
Stage I  combinations of the P1 winners (set after stages A-H, on 2021-24 only): NearStop delta {0.1, 0.125, 0.15}
  on REVBRK + PDH, each with the best SPRT (th1 0.06, th0 0, alpha = beta 0.3, ref entry, beside FAILED_BRK)        (3)
Stage F  the shortlist on both halves (v23.report, the gate): NearStopSPRT(0.125), NearStop(0.125, REVBRK + PDH),
  SPRT(0.06, 0, 0.3, entry, add), NearStop(0.1, REVBRK)                                                             (4)
P1 pass = net, profit factor, Sharpe and Sortino all higher than the base on 2021-24 and its worst drawdown not deeper.

Counts: A 158 (2 pass P1), B 108 (10), C 60 (0), D 25 (9), E 6 (1), G 24 (0), H 36 (5), I 3 (3) = 420 variants. (A first
run of stage B, about 100 variants, had an attribute clash with v22h.Trigger's `conf` that switched on its close-confirmed
trail; it was discarded unread for selection and rerun.) Stage F (2024-26 seen for the first time), every candidate
fails the gate on the 2024-26 half: NearStopSPRT(0.125) net +5.8% (P1 +17.2%, P2 -1.8%), PF 1.59 -> 1.65, Sharpe 2.02 ->
2.14, worst drawdown per lot 8% shallower but account drawdown 19.3% -> 19.9%; NearStop(0.125, REVBRK + PDH) +3.9%
(P1 +11.7%, P2 -1.2%); SPRT(0.06, 0, 0.3, entry, add) +1.1% (P1 +3.1%, P2 -0.3%); NearStop(0.1, REVBRK) +3.1% (P1
+8.1%, P2 -0.3%). BANKNIFTY / SENSEX net: -2.1% / -12.8%, -4.6% / -12.8%, +1.6% / +0.0%.
"""
from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v23  # noqa: E402
import v23_loser as L  # noqa: E402


def grid(stage):
    out = []
    if stage == "A":
        for ref in ("level", "entry"):
            for z in (-0.5, -0.75, -1.0, -1.25, -1.5):
                for n0 in (0, 10, 30, 60):
                    for a0 in (0, 1, 2):
                        out.append(("A1", f"L.BayesBrk(z={z}, n0={n0}, a0={a0}, ref='{ref}')"))
        for vol in ("cal", "rv"):
            for z in (-1.5, -2.0, -2.5, -3.0):
                for n0 in (0, 10, 30, 60):
                    out.append(("A2", f"L.BayesBrk(z={z}, n0={n0}, ref='level', vol='{vol}')"))
        for z in (-0.75, -1.0, -1.25):
            for n0 in (0, 30):
                out.append(("A3", f"L.BayesBrk(z={z}, n0={n0}, ref='level', rthet=True)"))
    elif stage == "B":
        for m in (0.03, 0.06, 0.1):
            for th0 in (-m, 0.0):
                for ab in (0.1, 0.2, 0.3):
                    for ref in ("level", "entry"):
                        for mode in ("replace", "add"):
                            out.append(("B1", f"L.SPRT(th1={m}, th0={th0}, alpha={ab}, beta={ab}, ref='{ref}', mode='{mode}')"))
        for m in (0.03, 0.06, 0.1):
            for th0 in (-m, 0.0):
                for ab in (0.05, 0.1, 0.2):
                    for ref in ("level", "entry"):
                        out.append(("B2", f"L.SPRT(th1={m}, th0={th0}, alpha={ab}, beta={ab}, ref='{ref}', mode='add', "
                                          f"confirm=True, lower_exit=False)"))
    elif stage == "C":
        for p in (0.05, 0.1, 0.15, 0.2, 0.3):
            for x in (0.0, 0.2):
                for drift, n0 in (("zero", 30), ("post", 30), ("post", 90)):
                    for vol in ("cal", "rv"):
                        out.append(("C", f"L.FirstPassage(p={p}, x={x}, drift='{drift}', n0={n0}, vol='{vol}')"))
    elif stage == "D":
        for dl in (0.05, 0.075, 0.1, 0.125, 0.15):
            for w in (("REVBRK", "SIGBRK", "PDH"), ("REVBRK",), ("PDH",), ("SIGBRK",), ("REVBRK", "PDH")):
                out.append(("D", f"L.NearStop(delta={dl}, which={w})"))
    elif stage == "G":
        for k in (0.5, 1.0, 1.5):
            for a in (0.01, 0.025, 0.05, 0.1):
                for mh in (15, 30):
                    out.append(("G", f"L.MaxTest(k={k}, alpha={a}, min_held={mh})"))
    elif stage == "H":
        for n0 in (30, 60, 120):
            for th0 in (0.05, 0.1, 0.15):
                for ref in ("level", "entry"):
                    for keep in (False, True):
                        out.append(("H", f"L.BayesBrk(z=0.0, n0={n0}, a0={round(n0 * th0, 2)}, ref='{ref}', rthet=True, keep={keep})"))
    elif stage == "I":
        for dl in (0.1, 0.125, 0.15):
            out.append(("I", f"L.NearStopSPRT(delta={dl})"))
    elif stage == "E":
        w = fit_survival()
        for p in (0.05, 0.1, 0.15, 0.2, 0.25, 0.3):
            out.append(("E1", f"L.Survival({w}, p={p})"))
    return out


def fit_survival():
    """Logistic fit on 2021-24 states only: target = the option closes at or above entry later, before the base exits."""
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    T, B = v23.trades(), v23.base()
    X, Y = [], []
    feat = L.Survival([0] * 7)
    for t, r in zip(T, B):
        if str(t["d"]) >= v23.P1_END:
            continue
        mem: dict = {}
        feat.start(t, mem)
        e = float(t["entry"])
        cs = [float(x) for x in t["c"]]
        peak = e
        kx = r["k"]
        for k in range(min(kx, len(cs))):
            if t["hm"][k] >= "15:09":
                break
            s = lab._view(t, k, e, peak, peak, 0.0, mem, True, True)
            feat._track_lx(s)
            peak = max(peak, s.h)
            if peak >= 1.2 * e or s.c >= e or s.held < 5:
                continue
            X.append(feat.feats(s)[1:])
            Y.append(int(any(c >= e for c in cs[k + 1:kx + 1])))
    m = LogisticRegression(C=1.0, max_iter=2000).fit(np.array(X), np.array(Y))
    w = [float(m.intercept_[0])] + [float(v) for v in m.coef_[0]]
    print("survival fit on P1:", len(Y), "states, base rate", round(sum(Y) / len(Y), 3), "w", [round(v, 4) for v in w])
    return [round(v, 5) for v in w]


SHORTLIST = [
    "L.NearStopSPRT(delta=0.125)",
    "L.NearStop(delta=0.125, which=('REVBRK', 'PDH'))",
    "L.SPRT(th1=0.06, th0=0.0, alpha=0.3, beta=0.3, ref='entry', mode='add')",
    "L.NearStop(delta=0.1, which=('REVBRK',))",
]


def final(out):
    import collections
    with open(os.path.join(out, "stage_F.txt"), "w") as fh:
        for expr in SHORTLIST:
            rule = eval(expr, {"L": L})
            res = v23.run(rule)
            rep = v23.report(rule, res)
            why = collections.Counter(r["why"] for r in res)
            line = f"{expr}\n{rep['text']}\n  exit reasons: {dict(why)}\n"
            print(line, flush=True)
            fh.write(line + "\n")


def p1_pass(q):
    return q["dnet"] > 0 and q["dpf"] > 0 and q["dsharpe"] > 0 and q["dsortino"] > 0 and q["ddd"] >= -1e-6


def main(out, stage):
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"stage_{stage}.jsonl")
    done = set()
    if os.path.exists(path):
        done = {json.loads(x)["expr"] for x in open(path)}
    g = grid(stage)
    print(f"stage {stage}: {len(g)} variants ({len(done)} already done)", flush=True)
    with open(path, "a") as fh:
        for fam, expr in g:
            if expr in done:
                continue
            t0 = time.time()
            rule = eval(expr, {"L": L})
            res = v23.run(rule)
            q = v23.p1(rule, res)
            ch = v23.changed([r for r in res if str(r["d"]) < v23.P1_END],
                             [r for r in v23.base() if str(r["d"]) < v23.P1_END])
            rec = dict(fam=fam, expr=expr, ok=p1_pass(q), changed_p1=ch[0], **{k: round(v, 4) for k, v in q.items()})
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            print(f"{fam} {'PASS' if rec['ok'] else '    '} dnet {q['dnet']:+9.0f} dpf {q['dpf']:+.3f} dsh {q['dsharpe']:+.3f} "
                  f"ddd {q['ddd']:+8.0f} ch {ch[0]:3d} {time.time() - t0:.1f}s  {expr}", flush=True)


if __name__ == "__main__":
    if sys.argv[2] == "F":
        final(sys.argv[1])
    else:
        main(sys.argv[1], sys.argv[2])
