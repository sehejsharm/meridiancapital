"""v26 trade selection (Dec 2026, asked for by the owner after the exit studies): which of the system's entries should
be skipped, using only what is known at the entry minute's close. Exits are v22 prospect final's, with the late
take-profit as the program runs it; a skipped trade is a session with no trade (no P&L, no charges). Research only:
skipping trades is an entry change and the owner decides. Fixed before any result was seen:

  features  (direction-adjusted: positive = in the trade's favour) DTE, call/put, entry time, premium, entry IV,
            |delta|, theta per rupee of premium, channel height and breakout distance (bps), NIFTY's realised
            one-minute volatility over the last hour (annualised) and IV / realised, 30-minute and since-open moves,
            gap from the previous close, position inside the previous day's range, the previous day's range, weekday,
            at-the-money put-minus-call IV skew, synthetic futures basis, put/call open interest near the money,
            BANKNIFTY's 30-minute move and its lead over NIFTY's, entry IV against the median of the last 20 trades'.
  rules     skip the trades in one region of one feature: bottom 20% / bottom third / top third / top 20% (cut points
            from the TRAINING trades), each DTE, each weekday, each side. Chosen on P1 by the house objective (highest
            Sharpe with net, profit factor and worst drawdown per lot no worse than the base); P2 once; yearly
            walk-forward with cut points refitted on the years before.
  models    walk-forward ridge regression of the trade's net (winsorised), logistic regression of a win, and a small
            gradient-boosted tree model; skip the trades predicted in the bottom q (q = 10/20/30% of the training
            predictions). Primary: ridge, q = 20%.
  placebo   random skips of the same number of test trades (2,000 draws): the share that do at least as well.

    MERIDIAN_LAB_DATA=... python -I v26_select.py AUX.pkl OUT.json
"""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import v20  # noqa: E402
import v24_engine as E  # noqa: E402
import v24_fact as F  # noqa: E402
import v24_search as S  # noqa: E402
import v25_study as V  # noqa: E402

NUM = ["dte", "tmin", "prem", "iv", "adelta", "theta_rate", "chan_w", "brk", "rv60", "ivrv", "mom30", "dayret", "gap",
       "pdpos", "prev_range", "skew", "basis", "pcr", "bnf_mom", "bnf_lead", "ivrank",
       # pass 2 (added after pass 1, as its own family): daily regime and the system's own recent results
       "ret5", "ret20", "ma20pos", "rv20", "rvr", "streak", "dd_state", "eq_ma"]
CAT = ["dte", "wday", "ce"]


def features(trades, aux):
    pdl = v20.pd_levels()
    rows, ivs = [], []
    for t in trades:
        a = aux[t["d"]]
        ce = t["right"] == "CE"
        sg = 1.0 if ce else -1.0
        S0, e = float(t["entry_spot"]), float(t["entry"])
        hi, lo = float(t["channel_high"]), float(t["channel_low"])
        pre = np.asarray(t["pre_sc"], float)
        r = np.diff(np.log(pre[-61:]))
        rv = float(np.std(r) * math.sqrt(252 * 375)) if len(r) > 10 else np.nan
        L = pdl.get(t["d"])
        iv0 = float(t["entry_iv"]) if t["entry_iv"] == t["entry_iv"] else np.nan
        f = dict(dte=float(t["dte"]), ce=float(ce), tmin=float(V.lab_mins(t["ehm"])), prem=e, iv=iv0,
                 adelta=abs(float(t["entry_delta"])), theta_rate=float(t["entry_theta"]) / e,
                 chan_w=(hi - lo) / S0 * 1e4, brk=sg * (S0 - (hi if ce else lo)) / S0 * 1e4, rv60=rv,
                 ivrv=iv0 / rv if rv and rv > 0 else np.nan, mom30=sg * (S0 / pre[-31] - 1) * 1e4,
                 dayret=sg * (S0 / pre[0] - 1) * 1e4,
                 wday=float(dt.date.fromisoformat(t["d"]).weekday()))
        if L is not None:
            ph, pl, pc = L
            pos = (S0 - pl) / (ph - pl) if ph > pl else np.nan
            f.update(gap=sg * (pre[0] / pc - 1) * 1e4, pdpos=pos if ce else 1 - pos, prev_range=(ph - pl) / pc * 1e4)
        else:
            f.update(gap=np.nan, pdpos=np.nan, prev_range=np.nan)
        oc, op = a["oi_ce"][0], a["oi_pe"][0]
        bp = a["bnf_pre"]
        f.update(skew=sg * (a["iv_pe"][0] - a["iv_ce"][0]), basis=sg * a["basis"][0] / S0 * 1e4,
                 pcr=sg * math.log(op / oc) if oc > 0 and op > 0 else np.nan,
                 bnf_mom=sg * (a["bnf"][0] / bp[-31] - 1) * 1e4 if len(bp) > 31 and bp[-31] > 0 else np.nan)
        f["bnf_lead"] = f["bnf_mom"] - f["mom30"]
        f.update(daily_regime(t, S0, sg, rv))
        f["ivrank"] = iv0 - float(np.median(ivs[-20:])) if len(ivs) >= 10 and iv0 == iv0 else np.nan
        if iv0 == iv0:
            ivs.append(iv0)
        rows.append(f)
    return rows


_DAILY: dict = {}


def daily_regime(t, S0, sg, rv60):
    """5- and 20-session moves to the entry, position against the 20-session average close, 20-session realised
    volatility (annualised) and intraday / daily volatility - from closes of sessions before the trade day only."""
    if not _DAILY:
        import pandas as pd
        x = pd.read_parquet(v20.IDXF, columns=["timestamp", "close", "trading_day"])
        x["hm"] = x.timestamp.dt.strftime("%H:%M")
        x = x[(x.hm >= "09:15") & (x.hm <= "15:30")].sort_values("timestamp")
        cl = x.groupby("trading_day").close.last()
        _DAILY["days"] = list(cl.index)
        _DAILY["close"] = cl.to_numpy(float)
    days, cl = _DAILY["days"], _DAILY["close"]
    import bisect
    j = bisect.bisect_left(days, t["d"])          # sessions before the trade day: cl[:j]
    if j < 21:
        return dict(ret5=np.nan, ret20=np.nan, ma20pos=np.nan, rv20=np.nan, rvr=np.nan)
    p = cl[:j]
    rv20 = float(np.std(np.diff(np.log(p[-21:]))) * math.sqrt(252))
    return dict(ret5=sg * (S0 / p[-5] - 1) * 1e4, ret20=sg * (S0 / p[-20] - 1) * 1e4,
                ma20pos=sg * (S0 / p[-20:].mean() - 1) * 1e4, rv20=rv20,
                rvr=rv60 / rv20 if rv20 > 0 and rv60 == rv60 else np.nan)


def add_sequence(rows, nets):
    """The system's own results before each trade (one trade a session, so the previous trade is closed): losing
    streak, distance of its per-lot equity below its peak, and equity minus its 20-trade average."""
    eq, pk, hist, streak = 0.0, 0.0, [], 0
    for r, v in zip(rows, nets):
        r["streak"] = float(streak)
        r["dd_state"] = eq - pk
        r["eq_ma"] = eq - float(np.mean(hist[-20:])) if len(hist) >= 5 else np.nan
        eq += v
        pk = max(pk, eq)
        hist.append(eq)
        streak = streak + 1 if v < 0 else 0


class Sel:
    def __init__(self, aux):
        self.st = V.Study(aux)
        self.T = self.st.T
        self.rows = features(self.T, aux)
        add_sequence(self.rows, self.st.bnet)
        self.X = {k: np.array([r[k] for r in self.rows], dtype=float) for k in self.rows[0]}
        self.b = self.st.bnet
        self.d = self.st.dates

    def mask(self, a, b):
        return np.array([(a is None or x >= a) and (b is None or x < b) for x in self.d])

    def rules(self, tr):
        """skip-masks (over all trades) of every one-cut rule, cut points from the training trades `tr`."""
        out = {}
        for k in NUM:
            x = self.X[k]
            xt = x[tr & np.isfinite(x)]
            if len(xt) < 30:
                continue
            for lab_, q, side in (("bottom 20%", 0.20, -1), ("bottom third", 1 / 3, -1), ("top third", 2 / 3, 1),
                                  ("top 20%", 0.80, 1)):
                c = float(np.quantile(xt, q))
                with np.errstate(invalid="ignore"):
                    m = (x <= c) if side < 0 else (x >= c)
                out[f"skip {k} {lab_} ({'<=' if side < 0 else '>='} {c:.4g})"] = m & np.isfinite(x)
        for k in CAT:
            for v in sorted(set(self.X[k][tr])):
                out[f"skip {k} = {v:g}"] = self.X[k] == v
        return out

    def nets(self, skip):
        return np.where(skip, 0.0, self.b)

    def choose(self, cands, tr, s1):
        base = V.stat(self.b[tr], s1)
        best, bs = None, -np.inf
        for name, m in cands.items():
            v = self.nets(m)[tr]
            s = V.stat(v, s1)
            if s["net"] >= base["net"] and s["pf"] >= base["pf"] and s["dd"] >= base["dd"] - 1e-6 and s["sharpe"] > bs:
                best, bs = name, s["sharpe"]
        return best

    def design(self, idx_fit, idx_all):
        cols = [k for k in NUM if k != "dte"] + ["ce"]
        Xa = np.column_stack([self.X[k] for k in cols])
        Xa = np.column_stack([Xa] + [(self.X["dte"] == v).astype(float) for v in (2, 3, 5, 6)])
        med = np.nanmedian(Xa[idx_fit], axis=0)
        Xa = np.where(np.isfinite(Xa), Xa, med)
        mu, sd = Xa[idx_fit].mean(0), Xa[idx_fit].std(0) + 1e-9
        return (Xa - mu) / sd

    def model_skip(self, kind, tr, te, q):
        from sklearn.ensemble import HistGradientBoostingRegressor
        from sklearn.linear_model import LogisticRegression, Ridge
        Z = self.design(tr, None)
        y = self.b.copy()
        lo, hi = np.quantile(y[tr], [0.01, 0.99])
        yw = np.clip(y, lo, hi)
        if kind == "ridge":
            m = Ridge(alpha=50.0).fit(Z[tr], yw[tr])
            p = m.predict(Z)
        elif kind == "logit":
            m = LogisticRegression(C=0.05, max_iter=2000).fit(Z[tr], (y[tr] > 0).astype(int))
            p = m.predict_proba(Z)[:, 1]
        else:
            m = HistGradientBoostingRegressor(max_depth=2, max_iter=100, learning_rate=0.05, min_samples_leaf=30,
                                              random_state=0).fit(Z[tr], yw[tr])
            p = m.predict(Z)
        c = float(np.quantile(p[tr], q))
        return te & (p <= c)

    def placebo(self, skip, te, s2, n=2000, seed=9):
        """Share of random skips (same count, test trades) with net >= and drawdown >= the rule's."""
        rng = np.random.default_rng(seed)
        idx = np.where(te)[0]
        k = int((skip & te).sum())
        mine = V.stat(self.nets(skip)[te], s2)
        if k == 0:
            return 1.0, 1.0
        nn = dd = 0
        for _ in range(n):
            m = np.zeros(len(self.b), bool)
            m[rng.choice(idx, k, replace=False)] = True
            s = V.stat(self.nets(m)[te], s2)
            nn += s["net"] >= mine["net"]
            dd += s["dd"] >= mine["dd"]
        return nn / n, dd / n


def main():
    aux = pickle.load(open(sys.argv[1], "rb"))
    sel = Sel(aux)
    s_all, s1, s2 = E.sessions()
    p1 = sel.mask(None, E.P1_END)
    res = {}
    base1, base2 = V.stat(sel.b[p1], s1), V.stat(sel.b[~p1], s2)
    print(f"base P1 net {base1['net']:,.0f} PF {base1['pf']:.3f} Sh {base1['sharpe']:.3f} DD {base1['dd']:,.0f}")
    print(f"base P2 net {base2['net']:,.0f} PF {base2['pf']:.3f} Sh {base2['sharpe']:.3f} DD {base2['dd']:,.0f}")
    # one-cut rules
    R = sel.rules(p1)
    pick = sel.choose(R, p1, s1)
    up1 = np.mean([sel.nets(m)[p1].sum() > sel.b[p1].sum() for m in R.values()])
    up2 = np.mean([sel.nets(m)[~p1].sum() > sel.b[~p1].sum() for m in R.values()])
    both = [n for n, m in R.items() if sel.nets(m)[p1].sum() > sel.b[p1].sum() and sel.nets(m)[~p1].sum() > sel.b[~p1].sum()]
    print(f"rules: {len(R)}; better net on P1 {up1:.0%}, on P2 {up2:.0%}; on both (information only): {len(both)}")
    res["rules"] = dict(n=len(R), up1=up1, up2=up2, both=both, pick=pick)
    if pick:
        m = R[pick]
        a1, a2 = V.stat(sel.nets(m)[p1], s1), V.stat(sel.nets(m)[~p1], s2)
        pn, pd_ = sel.placebo(m, ~p1, s2)
        print(f"  P1 pick: {pick}  skips {int(m[p1].sum())} P1 / {int(m[~p1].sum())} P2 trades")
        print(f"    P1 net {a1['net']:,.0f} PF {a1['pf']:.3f} Sh {a1['sharpe']:.3f} DD {a1['dd']:,.0f}")
        print(f"    P2 net {a2['net']:,.0f} PF {a2['pf']:.3f} Sh {a2['sharpe']:.3f} DD {a2['dd']:,.0f}   placebo share net {pn:.2f} dd {pd_:.2f}")
        res["rules"].update(p1=a1, p2=a2, placebo=(pn, pd_))
    for n in both:
        m = R[n]
        a1, a2 = V.stat(sel.nets(m)[p1], s1), V.stat(sel.nets(m)[~p1], s2)
        print(f"    both: {n}: P1 {a1['net'] - base1['net']:+,.0f} P2 {a2['net'] - base2['net']:+,.0f} "
              f"DD {a1['dd']:,.0f}/{a2['dd']:,.0f} skips {int(m.sum())}")
    wf_r = wf_b = 0.0
    for name, _a, b, c, d in S.FOLDS[1:]:
        tr, te = sel.mask(None, b), sel.mask(c, d)
        Rk = sel.rules(tr)
        pk = sel.choose(Rk, tr, F.sessions_between(None, b))
        v = sel.nets(Rk[pk]) if pk else sel.b
        wf_r += v[te].sum()
        wf_b += sel.b[te].sum()
        print(f"  wf {name}: {pk}  {v[te].sum():,.0f} vs {sel.b[te].sum():,.0f}")
    print(f"  rules walk-forward {wf_r:,.0f} vs base {wf_b:,.0f}")
    res["rules"]["wf"] = (wf_r, wf_b)
    # models
    res["models"] = {}
    for kind in ("ridge", "logit", "gbm"):
        for q in (0.10, 0.20, 0.30):
            m2 = sel.model_skip(kind, p1, ~p1, q)
            a2 = V.stat(sel.nets(m2)[~p1], s2)
            wf_m = 0.0
            for name, _a, b, c, d in S.FOLDS[1:]:
                tr, te = sel.mask(None, b), sel.mask(c, d)
                mk = sel.model_skip(kind, tr, te, q)
                wf_m += sel.nets(mk)[te].sum()
            pn, pd_ = sel.placebo(m2, ~p1, s2, n=1000)
            tag = " (primary)" if kind == "ridge" and q == 0.20 else ""
            print(f"  model {kind} q{q}{tag}: P2 skips {int(m2.sum())} net {a2['net']:,.0f} PF {a2['pf']:.3f} "
                  f"Sh {a2['sharpe']:.3f} DD {a2['dd']:,.0f} | placebo net {pn:.2f} dd {pd_:.2f} | WF {wf_m:,.0f} vs {wf_b:,.0f}")
            res["models"][f"{kind} q{q}"] = dict(p2=a2, wf=wf_m, placebo=(pn, pd_), skips=int(m2.sum()))
    json.dump(res, open(sys.argv[2], "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
