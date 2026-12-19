"""Runner for the v23 model family (v23_model.py): learned hold-vs-exit probability, strictly walk-forward.

    MERIDIAN_LAB_DATA=<data> python -I v23_model_study.py <out dir> <stage>

Stages:
  rows     record the decision rows (every closed minute the base holds) with features and the hold-vs-sell label
  explore  P1 only: rank correlation of each feature with the label, by phase and by P1 year
  cv       P1 only: the pre-registered grid (4 phases x 4 models x 4 thresholds), leave-one-year-out inside P1
           (2021 / 2022 / 2023-24Q1); each P1 trade is acted on by a model that never saw its year
  p2       the chosen candidates (CANDS) trained on all of P1, acting on P2 (2024-26) only; plus expanding windows
  events   mean hold-minus-sell at fixed events (first touch of -10/-20/-25%, of +10/+15% before break-even, of
           +30/+50%, time marks), P1 and P2 apart: no selection, a description of the continuation value
  override the hold-longer side: at the base's own exits (SIGBRK/REVBRK/PDH, LATE_TP, FLOOR), is switching that
           exit off for the rest of the trade better? Base rates, and logistic / ridge models, leave-one-year-out in P1
  robust   WRidge (the one candidate with a 2024-26 gain): trades it changes, v23.report, threshold plateau,
           placebo (a random 5-minute sale on the same armed trades)
Cross-market: v23_cross.py BANKNIFTY|SENSEX v23_model.py "WRidge()" (the NIFTY 2021-24 coefficients, unchanged).
Results go to <out dir> (outside the repository).

Variants run (Dec 2026): 64 in the P1 grid; 3 of them to P2 (best P1 AUC, best P1 Sharpe change, best P1 net
change); 6 override models in P1, of which 2 (LATE_TP logistic, a P1-only stump on it) to P2; 6 thresholds for the
WRidge plateau. 5 candidates in all were scored on P2.
"""
from __future__ import annotations

import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v23  # noqa: E402
import v23_model as VM  # noqa: E402

PHASES = ("L", "E", "A", "W")
MODELS = ("logit", "ridge", "gbr", "gbc")
THR = {"logit": (0.30, 0.35, 0.40, 0.45), "gbc": (0.30, 0.35, 0.40, 0.45),
       "ridge": (0.0, 0.02, 0.05, 0.10), "gbr": (0.0, 0.02, 0.05, 0.10)}
FOLDS = {"2021": ("2021",), "2022": ("2022",), "2023": ("2023", "2024")}     # inside P1 (2024 = Jan-Mar 2024)


def rows(out):
    import pandas as pd
    T = v23.trades()
    B = v23.base()
    rec = []
    R = lab.run(T, VM.ModelExit(record=rec, act=False))
    assert all((a["why"], a["xhm"], round(a["exit"], 2)) == (b["why"], b["xhm"], round(b["exit"], 2))
               for a, b in zip(R, B)), "the recorder changed an exit"
    idx = {t["d"]: i for i, t in enumerate(T)}
    out_rows = []
    for d, k, f in rec:
        i = idx[d]
        t, b = T[i], B[i]
        e = float(t["entry"])
        o1 = float(t["o"][k + 1])
        sell = (o1 - e) * lab.LOT - lab.charges(e, o1)
        out_rows.append(dict(i=i, d=d, yr=d[:4], k=k, **f, o1=o1, diff=(b["exit"] - o1) / e, drs=b["net"] - sell,
                             bnet=b["net"]))
    df = pd.DataFrame(out_rows)
    df["p1"] = df.d < v23.P1_END
    df.to_pickle(os.path.join(out, "rows.pkl"))
    return df


def load_rows(out):
    import pandas as pd
    df = pd.read_pickle(os.path.join(out, "rows.pkl"))
    df = df[(df.held >= 5) & (df.held % 5 == 0)].copy()
    return df


def phase_mask(df, phase):
    armed = df.pk >= 0.20
    return {"L": ~armed & (df.g < 0), "E": ~armed & (df.held <= 45), "A": ~armed, "W": armed}[phase]


# ---- model fitting and export ----------------------------------------------------------------------------------
def _export_tree(tr, node=0):
    t = tr.tree_
    if t.children_left[node] == -1:
        return float(t.value[node].ravel()[0])
    return (VM.FEATS[t.feature[node]], float(t.threshold[node]), _export_tree(tr, t.children_left[node]),
            _export_tree(tr, t.children_right[node]))


def fit(df, kind, feats=VM.FEATS):
    import numpy as np
    X = df[list(feats)].to_numpy(float)
    y = df["diff"].to_numpy(float)
    if kind in ("logit", "ridge"):
        from sklearn.linear_model import LogisticRegression, Ridge
        mu, sd = X.mean(0), X.std(0) + 1e-12
        Z = (X - mu) / sd
        if kind == "logit":
            m = LogisticRegression(C=0.1, max_iter=2000).fit(Z, y > 0)
            w, b = m.coef_[0], m.intercept_[0]
        else:
            m = Ridge(alpha=10.0).fit(Z, y)
            w, b = m.coef_, m.intercept_
        return {"kind": "logit" if kind == "logit" else "linear", "b": float(b),
                "coef": [(f, float(a), float(s), float(c)) for f, a, s, c in zip(feats, mu, sd, w)]}
    from sklearn.ensemble import GradientBoostingClassifier, GradientBoostingRegressor
    kw = dict(max_depth=2, n_estimators=100, learning_rate=0.05, min_samples_leaf=200, random_state=0)
    if kind == "gbr":
        m = GradientBoostingRegressor(**kw).fit(X, y)
        init = float(m.init_.constant_.ravel()[0]) if hasattr(m.init_, "constant_") else float(y.mean())
        model = {"kind": "trees", "init": init, "lr": 0.05, "trees": [_export_tree(e[0]) for e in m.estimators_]}
        ref = m.predict(X[:200])
    else:
        m = GradientBoostingClassifier(**kw).fit(X, y > 0)
        p = float((y > 0).mean())
        model = {"kind": "trees_logit", "init": float(np.log(p / (1 - p))), "lr": 0.05,
                 "trees": [_export_tree(e[0]) for e in m.estimators_]}
        ref = m.predict_proba(X[:200])[:, 1]
    got = np.array([VM.predict(model, dict(zip(feats, x))) for x in X[:200]])
    assert np.abs(got - ref).max() < 1e-3, ("export mismatch", np.abs(got - ref).max())
    return model


def score_rows(model, df):
    return [VM.predict(model, r) for r in df[list(VM.FEATS)].to_dict("records")]


def auc(y, p):
    from sklearn.metrics import roc_auc_score
    return roc_auc_score(y, p) if len(set(y)) > 1 else float("nan")


# ---- acting on trades ----------------------------------------------------------------------------------------
def act(model, thr, phase, trades, slip=0.0):
    return lab.run(trades, VM.ModelExit(model, thr, phase), slip=slip)


def compose(parts, slip=0.0):
    """A full 737-trade result list: trades in `parts` ({date: result}) replaced, the rest the base's."""
    return [parts.get(b["d"], b) for b in v23.base(slip)]


def cv(out):
    df = load_rows(out)
    T = v23.trades()
    p1 = df[df.p1]
    res = []
    n_var = 0
    for phase in PHASES:
        mph = p1[phase_mask(p1, phase)]
        for kind in MODELS:
            parts = {thr: {} for thr in THR[kind]}
            aucs, cors = [], []
            for fold, yrs in FOLDS.items():
                tr = mph[~mph.yr.isin(yrs)]
                te = mph[mph.yr.isin(yrs)]
                model = fit(tr, kind)
                s = score_rows(model, te)
                if kind in ("logit", "gbc"):
                    aucs.append(auc(te["diff"] > 0, s))
                else:
                    import numpy as np
                    aucs.append(auc(te["diff"] > 0, s))
                    cors.append(float(np.corrcoef(s, te["diff"])[0, 1]))
                tt = [t for t in T if t["d"] < v23.P1_END and t["d"][:4] in yrs]
                for thr in THR[kind]:
                    for r in act(model, thr, phase, tt):
                        parts[thr][r["d"]] = r
            for thr in THR[kind]:
                n_var += 1
                full = compose(parts[thr])
                p = v23.p1(None, full)
                ch = v23.changed(full)
                row = dict(phase=phase, kind=kind, thr=thr, auc=[round(a, 3) for a in aucs],
                           cor=[round(c, 3) for c in cors], dnet=round(p["dnet"]), dpf=round(p["dpf"], 3),
                           dsharpe=round(p["dsharpe"], 3), ddd=round(p["ddd"]), changed=ch[0], better=ch[1],
                           worse=ch[2])
                res.append(row)
                print(json.dumps(row), flush=True)
    json.dump(res, open(os.path.join(out, "cv.json"), "w"), indent=1)
    print("variants", n_var)


def train_p1(df, phase, kind):
    p1 = df[df.p1]
    return fit(p1[phase_mask(p1, phase)], kind)


def p2(out, cands):
    """cands: list of (phase, kind, thr). Trained on P1, acting on P2 trades; plus expanding windows by year."""
    df = load_rows(out)
    T = v23.trades()
    P2 = [t for t in T if t["d"] >= v23.P1_END]
    res = []
    for phase, kind, thr in cands:
        model = train_p1(df, phase, kind)
        p2r = df[~df.p1 & phase_mask(df, phase)]
        a = auc(p2r["diff"] > 0, score_rows(model, p2r))
        full = compose({r["d"]: r for r in act(model, thr, phase, P2)})
        full1 = compose({r["d"]: r for r in act(model, thr, phase, P2, 1.0)}, 1.0)
        b2, c2 = v23.stats(v23.base(), "P2"), v23.stats(full, "P2")
        b21, c21 = v23.stats(v23.base(1.0), "P2"), v23.stats(full1, "P2")
        ch = v23.changed(full)
        # expanding windows: act on year Y with a model trained on all years before Y (2022..2026)
        wf = {}
        for Y in ("2022", "2023", "2024", "2025", "2026"):
            tr = df[(df.yr < Y) & phase_mask(df, phase)]
            m = fit(tr, kind)
            for r in act(m, thr, phase, [t for t in T if t["d"][:4] == Y]):
                wf[r["d"]] = r
        wfull = compose(wf)
        bw, cw = v23.stats(v23.base()), v23.stats(wfull)
        yrs = {y: round(cw["years"][y] - bw["years"][y]) for y in sorted(bw["years"])}
        row = dict(phase=phase, kind=kind, thr=thr, p2_auc=round(a, 3),
                   p2_dnet=round(c2["net"] - b2["net"]), p2_dnet_slip1=round(c21["net"] - b21["net"]),
                   p2_dpf=round(c2["pf"] - b2["pf"], 3), p2_dsharpe=round(c2["sharpe"] - b2["sharpe"], 3),
                   p2_ddd=round(c2["maxdd"] - b2["maxdd"]), p2_changed=ch, wf_dnet=round(cw["net"] - bw["net"]),
                   wf_years=yrs, wf_dsharpe=round(cw["sharpe"] - bw["sharpe"], 3))
        res.append(row)
        print(json.dumps(row), flush=True)
    json.dump(res, open(os.path.join(out, "p2.json"), "w"), indent=1)
    return res


def events(out):
    import numpy as np
    import pandas as pd
    df = pd.read_pickle(os.path.join(out, "rows.pkl")).sort_values(["i", "k"])
    marks = {"g<=-10%": lambda g: g.g <= -0.10, "g<=-20%": lambda g: g.g <= -0.20, "g<=-25%": lambda g: g.g <= -0.25,
             "pk>=+10% pre-BE": lambda g: (g.pk >= 0.10) & (g.pk < 0.2),
             "pk>=+15% pre-BE": lambda g: (g.pk >= 0.15) & (g.pk < 0.2),
             "pk>=+30%": lambda g: g.pk >= 0.30, "pk>=+50%": lambda g: g.pk >= 0.50,
             "30 min, never +5%": lambda g: (g.held >= 30) & (g.pk < 0.05),
             "60 min, never +10%": lambda g: (g.held >= 60) & (g.pk < 0.10),
             "120 min, red": lambda g: (g.held >= 120) & (g.g < 0), "z_brk<=-0.7": lambda g: g.z_brk <= -0.7}
    ev = []
    for i, g in df.groupby("i"):
        for name, f in marks.items():
            hit = np.flatnonzero(f(g).to_numpy())
            if len(hit):
                r = g.iloc[hit[0]]
                ev.append(dict(ev=name, p1=r.p1, diff=r["diff"], drs=r.drs))
    E = pd.DataFrame(ev)
    for (name, p1), x in E.groupby(["ev", "p1"]):
        se = x.drs.std() / np.sqrt(len(x))
        print(f"{name:20s} {'P1' if p1 else 'P2'} n {len(x):4d}  hold-sell mean Rs {x.drs.mean():+7.0f}  "
              f"t {x.drs.mean() / se:+5.2f}  selling wins {100 * (x['diff'] < 0).mean():4.0f}%")


class _Alt(v23.Base):
    """The base with one of its exits switched off for the whole trade (the path is the base's until that exit)."""

    def __init__(self, which):
        super().__init__(name="alt " + which)
        self.which = which
        if which == "loser":
            self.SIG_K, self.RB_R = None, 1e9
        if which == "ltp":
            self.ltp_level = 99.0
        if which == "floor":
            self.fl_T = None

    def pday(self, s):
        return None if self.which == "loser" else super().pday(s)


class _Rec(VM.ModelExit):
    """Records the features on the base's exit minute too."""

    def on_close(self, s):
        d = v23.Base.on_close(self, s)
        m = VM.update(s)
        if d is not None or (s.hm < "15:09" and s.k + 1 < len(s.t["hm"])):
            self.mx_rec.append((s.t["d"], s.k, VM.features(self, s, m)))
        return d


def override(out):
    import pandas as pd
    from sklearn.linear_model import LogisticRegression, Ridge
    T, B = v23.trades(), v23.base()
    rec = []
    lab.run(T, _Rec(record=rec, act=False))
    feat = {(d, k): f for d, k, f in rec}
    alt = {w: lab.run(T, _Alt(w)) for w in ("loser", "ltp", "floor")}
    kinds = {"SIGBRK": "loser", "REVBRK": "loser", "PDH": "loser", "LATE_TP": "ltp", "FLOOR": "floor"}
    rows_ = []
    for i, (t, b) in enumerate(zip(T, B)):
        w = kinds.get(b["why"])
        f = feat.get((t["d"], b["k"] - (w == "floor"))) if w else None
        if f is not None:
            a = alt[w][i]
            rows_.append(dict(d=t["d"], yr=t["d"][:4], ev=w, **f, diff=(a["exit"] - b["exit"]) / float(t["entry"]),
                              drs=a["net"] - b["net"]))
    df = pd.DataFrame(rows_)
    df["p1"] = df.d < v23.P1_END
    fe = list(VM.FEATS)
    for (w, p1), x in df.groupby(["ev", "p1"]):
        print(f"override {w:6s} {'P1' if p1 else 'P2'}: n {len(x):3d}  mean Rs {x.drs.mean():+6.0f}  "
              f"better {100 * (x.drs > 0).mean():3.0f}%")
    for w in ("loser", "ltp", "floor"):
        d = df[(df.ev == w) & df.p1]
        for kind in ("logit", "ridge"):
            tot, n_ov = 0.0, 0
            for yrs in FOLDS.values():
                tr, te = d[~d.yr.isin(yrs)], d[d.yr.isin(yrs)]
                if len(te) < 3 or len(set(tr["diff"] > 0)) < 2:
                    continue
                X, Xt = tr[fe].to_numpy(float), te[fe].to_numpy(float)
                mu, sd = X.mean(0), X.std(0) + 1e-12
                if kind == "logit":
                    ov = LogisticRegression(C=0.1, max_iter=2000).fit((X - mu) / sd, tr["diff"] > 0).predict_proba(
                        (Xt - mu) / sd)[:, 1] > 0.5
                else:
                    ov = Ridge(alpha=10.0).fit((X - mu) / sd, tr["diff"]).predict((Xt - mu) / sd) > 0
                tot += te.drs[ov].sum()
                n_ov += int(ov.sum())
            print(f"P1 leave-one-year-out {w:6s} {kind:5s}: overrides {n_ov} of {len(d)}, change Rs {tot:+,.0f}")
    d = df[df.ev == "ltp"]
    tr, te = d[d.p1], d[~d.p1]
    X, Xt = tr[fe].to_numpy(float), te[fe].to_numpy(float)
    mu, sd = X.mean(0), X.std(0) + 1e-12
    p = LogisticRegression(C=0.1, max_iter=2000).fit((X - mu) / sd, tr["diff"] > 0).predict_proba((Xt - mu) / sd)[:, 1]
    print(f"LATE_TP override, P1-trained logistic on P2: AUC {auc(te['diff'] > 0, p):.3f}, "
          f"override {(p > 0.5).sum()} of {len(te)}, change Rs {te.drs[p > 0.5].sum():+,.0f}")
    ov = te.held > 202.5                                   # the P1-only regression stump (held <= 202.5 / > 202.5)
    print(f"LATE_TP override when held > 202.5 min (P1 stump) on P2: {ov.sum()} of {len(te)}, "
          f"change Rs {te.drs[ov].sum():+,.0f}")


def robust(out):
    import pandas as pd
    T, B = v23.trades(), v23.base()
    R = lab.run(T, VM.WRidge())
    for b, r in zip(B, R):
        if (b["why"], b["xhm"]) != (r["why"], r["xhm"]):
            print(b["d"], b["right"], "base", b["why"], b["xhm"], round(b["net"]), "-> model", r["xhm"],
                  round(r["net"]), "P1" if b["d"] < v23.P1_END else "P2")
    v23.report(VM.WRidge(), res=R)
    for c in (0.04, 0.06, 0.08, 0.10, 0.12, 0.15):
        r = lab.run(T, VM.WRidge(c))
        d1 = v23.stats(r, "P1")["net"] - v23.stats(B, "P1")["net"]
        d2 = v23.stats(r, "P2")["net"] - v23.stats(B, "P2")["net"]
        ok = v23.gate(VM.WRidge(c), r)[0]
        print(f"c={c:.2f}: changed {v23.changed(r)[:3]}  P1 {d1:+,.0f}  P2 {d2:+,.0f}  gate {ok}")
    df = pd.read_pickle(os.path.join(out, "rows.pkl"))
    df = df[(df.held >= 5) & (df.held % 5 == 0) & (df.pk >= 0.20)]
    pool = {i: list(g.bnet - g.drs) for i, g in df.groupby("i")}     # the sale's net at each eligible point
    print(f"placebo p: {v23.placebo_exits(R, lambda i: pool.get(i, [])):.3f}")


if __name__ == "__main__":
    OUT, STAGE = sys.argv[1], sys.argv[2]
    os.makedirs(OUT, exist_ok=True)
    random.seed(0)
    if STAGE == "rows":
        rows(OUT)
    elif STAGE == "cv":
        cv(OUT)
    elif STAGE == "p2":
        p2(OUT, json.loads(sys.argv[3]))
    elif STAGE == "events":
        events(OUT)
    elif STAGE == "override":
        override(OUT)
    elif STAGE == "robust":
        robust(OUT)
