"""Can a green trade's future be told at the moment it first reaches +X? (v22 study, Dec 2026)

    MERIDIAN_LAB_DATA=<data> python -I v22_predict.py <lab dir> [X ...]

For every trade whose best price reaches +X while v21 still holds it, at the close of that first minute:
  features (all known then): minutes held, time of day, side, days to expiry, entry premium, entry IV and its change
  since entry, minutes taken to reach +X, NIFTY's move since entry in one-minute ATRs, NIFTY past the breakout level
  in channel heights, channel height / spot, NIFTY's range from 09:15 to entry, option volume in the last 5 minutes
  vs its median since entry, open-interest change since entry, the option's pull-back from its best so far, NIFTY's
  distance from the session's extreme;
  targets: `runner` (the best price later reaches +50%) and `sell_vs_hold` (selling at the next open minus v21's own
  exit, rupees per lot).
Reported: each feature's rank correlation with sell_vs_hold in P1 and P2 apart (a usable signal has the same sign and
weight in both), and a logistic model for `runner` fitted on P1 and scored on P2 (AUC 0.5 = no information).
"""
from __future__ import annotations

import math
import os
import statistics as st
import sys

HERE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v22g  # noqa: E402

FEATS = ("held", "tod", "pe", "dte", "prem", "iv0", "div", "speed", "spot_atr", "past_chan", "chan", "mrange",
         "vol5", "doi", "pullback", "from_ext")


def rows_at(trades, base, X):
    out = []
    for t, r in zip(trades, base):
        e = float(t["entry"])
        ce = t["right"] == "CE"
        es = t["entry_spot"]
        hi, lo = t["channel_high"], t["channel_low"]
        pre = [float(x) for x in t["pre_sc"]]
        ext = (max(pre) if ce else min(pre)) if pre else es
        d = [abs(b - a) for a, b in zip(pre[-31:], pre[-30:])]
        atr = (sum(d) / len(d) * 1.3) if d else 5.0
        best = e
        vols = []
        for j in range(0, max(0, r["k"])):
            if j + 1 >= len(t["hm"]) or t["hm"][j] >= "15:09":
                break
            sp = float(t["sc"][j])
            ext = max(ext, float(t["sh"][j])) if ce else min(ext, float(t["sl"][j]))
            tr = float(t["sh"][j]) - float(t["sl"][j])
            atr += (tr - atr) / 14.0
            vols.append(0.0 if t["filled"][j] else float(t["vol"][j]))
            h = float(t["h"][j])
            best = max(best, h)
            if best >= e * (1 + X):
                c = float(t["c"][j])
                med = st.median(vols) if vols else 0.0
                later = max(float(x) for x in t["h"][j + 1:max(j + 2, r["k"] + 1)])
                iv = float(t["iv"][j])
                iv0 = t["entry_iv"] if t["entry_iv"] == t["entry_iv"] else float("nan")
                oi0 = float(t["oi"][0])
                f = dict(held=lab.mins(t["hm"][j]) - lab.mins(t["ehm"]), tod=lab.mins(t["hm"][j]),
                         pe=0.0 if ce else 1.0, dte=float(t["dte"]), prem=e, iv0=iv0,
                         div=(iv - iv0) if iv == iv and iv0 == iv0 else float("nan"),
                         speed=float(j + 1), spot_atr=((sp - es) if ce else (es - sp)) / atr,
                         past_chan=((sp - hi) if ce else (lo - sp)) / max(1e-9, hi - lo), chan=(hi - lo) / es,
                         mrange=((max(pre) - min(pre)) / es) if pre else 0.0,
                         vol5=(st.mean(vols[-5:]) / med) if med > 0 else float("nan"),
                         doi=(float(t["oi"][j]) / oi0 - 1) if oi0 > 0 else float("nan"),
                         pullback=1 - c / best, from_ext=((ext - sp) if ce else (sp - ext)) / atr)
                out.append(dict(d=str(t["d"]), f=f, runner=later >= e * 1.5,
                                sell_vs_hold=(float(t["o"][j + 1]) - r["exit"]) * lab.LOT))
                break
    return out


def spearman(x, y):
    pairs = [(a, b) for a, b in zip(x, y) if a == a and b == b]
    if len(pairs) < 10:
        return float("nan")

    def rank(v):
        o = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0] * len(v)
        for k, i in enumerate(o):
            r[i] = k
        return r
    a, b = rank([p[0] for p in pairs]), rank([p[1] for p in pairs])
    ma, mb = st.mean(a), st.mean(b)
    num = sum((p - ma) * (q - mb) for p, q in zip(a, b))
    den = math.sqrt(sum((p - ma) ** 2 for p in a) * sum((q - mb) ** 2 for q in b))
    return num / den if den else float("nan")


def main():
    T = lab.load()
    base = lab.run(T, v22g.Green())
    for X in [float(x) for x in sys.argv[2:]] or [0.2, 0.3]:
        R = rows_at(T, base, X)
        p1 = [r for r in R if r["d"] < v22g.P1_END]
        p2 = [r for r in R if r["d"] >= v22g.P1_END]
        print(f"\n=== first reach of +{X:.0%}: {len(R)} trades (P1 {len(p1)}, P2 {len(p2)}); runners (later +50%) "
              f"{sum(r['runner'] for r in R)}; selling at that moment vs v21: mean Rs {st.mean(r['sell_vs_hold'] for r in R):+,.0f}/trade")
        print(f"  {'feature':10} {'rho P1':>7} {'rho P2':>7}   (rank correlation with sell-vs-hold; |rho| > {2 / math.sqrt(len(p2)):.2f} is ~2 s.e. in P2)")
        for k in FEATS:
            a = spearman([r["f"][k] for r in p1], [r["sell_vs_hold"] for r in p1])
            b = spearman([r["f"][k] for r in p2], [r["sell_vs_hold"] for r in p2])
            flag = "  <- same sign, both > 2 s.e." if (a * b > 0 and abs(a) > 2 / math.sqrt(len(p1)) and abs(b) > 2 / math.sqrt(len(p2))) else ""
            print(f"  {k:10} {a:+7.2f} {b:+7.2f}{flag}")
        try:
            import numpy as np
            from sklearn.linear_model import LogisticRegression
            from sklearn.metrics import roc_auc_score
            from sklearn.pipeline import make_pipeline
            from sklearn.preprocessing import StandardScaler
            from sklearn.impute import SimpleImputer

            def XY(rows):
                return np.array([[r["f"][k] for k in FEATS] for r in rows], float), np.array([r["runner"] for r in rows])
            x1, y1 = XY(p1)
            x2, y2 = XY(p2)
            if len(set(y1)) > 1 and len(set(y2)) > 1:
                m = make_pipeline(SimpleImputer(), StandardScaler(), LogisticRegression(C=0.3, max_iter=2000)).fit(x1, y1)
                print(f"  logistic (all features) for 'runner': AUC in-sample P1 {roc_auc_score(y1, m.predict_proba(x1)[:, 1]):.3f}, "
                      f"out-of-sample P2 {roc_auc_score(y2, m.predict_proba(x2)[:, 1]):.3f}")
        except ImportError:
            print("  (scikit-learn not installed: no logistic model)")


if __name__ == "__main__":
    main()
