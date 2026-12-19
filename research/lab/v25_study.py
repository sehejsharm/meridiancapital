"""v25 study (Dec 2026, asked for by the owner: "other ways to optimize the exits"): exits from information the
algorithm has never used, a different position structure, and execution, each against v22 prospect final with the
late take-profit as the program executes it (a resting limit). Fixed before any result was seen:

  new information (add-on close exits, sell at the next open; the base's own exits unchanged; series: v25_aux.py)
    bnf    BANKNIFTY leads: its move since entry, against the trade, reaches K x its own one-minute sigma (from the
           60 minutes before entry) x sqrt(minutes held); "diverge" also needs NIFTY still on the trade's side
    oi     open-interest flow: writing at the five strikes beyond NIFTY against the trade (calls above for a call
           trade) minus writing on the trade's side, since entry, as a share of their entry OI, above a P1 quantile
    skew   the put-minus-call at-the-money IV spread moves against the trade by d since entry
    basis  the synthetic futures premium moves against the trade by b basis points of NIFTY since entry
    each with gate (always / only while the option is below entry) and a minimum hold.
  structure
    split  two lots, the second under a different exit (a menu of 16 plain alternatives); per lot = the mean of
           the two legs, less Rs 11.8 a lot when the legs leave apart (one more sell order, Rs 20 + GST, on 2 lots)
  execution
    fill   close decisions filled at that minute's close instead of the next open (an upper bound on deciding faster)
    eod    the last minute held at 15:15, 15:20, 15:24 instead of 15:09
  selection: per family, the variant with the highest P1 Sharpe among those with P1 net, profit factor and worst
  drawdown (per lot) no worse than the base; tested once on P2, and by a yearly walk-forward (2023 - May 2026).

    MERIDIAN_LAB_DATA=... python -I v25_study.py AUX.pkl OUT.json
"""
from __future__ import annotations

import json
import math
import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import v23  # noqa: E402
import v24_engine as E  # noqa: E402
import v24_fact as F  # noqa: E402
import v24_search as S  # noqa: E402

PRIO_NEW = 8
SPLIT_EXTRA = 20 * 1.18 / 2


def stat(v, sess):
    v = np.asarray(v, dtype=float)
    tot = v.sum()
    gw, gl = v[v > 0].sum(), -v[v <= 0].sum()
    mu = tot / sess
    var = (v ** 2).sum() / sess - mu * mu
    cum = np.cumsum(v)
    dd = float(min(0.0, (cum - np.maximum.accumulate(np.maximum(cum, 0))).min())) if len(v) else 0.0
    return dict(net=float(tot), pf=float(gw / max(gl, 1e-9)), sharpe=float(mu / math.sqrt(var) * math.sqrt(252)) if var > 0 else 0.0,
                dd=dd)


class Study:
    def __init__(self, aux):
        self.T = v23.trades()
        self.D = E.pack(self.T)
        self.aux = aux
        self.P0 = E.default(LTP_MODE=1.0)
        px, why, k = E.sim_all(self.D, self.P0)
        self.bkey = np.where(why == 10, 2 ** 30, k * 16 + F.PRIO[why]).astype(np.int64)
        self.bnet = E.nets(px, self.D["entry"], 0.0)
        self.bk = k
        self.dates = self.D["d"]
        self.p1 = np.array([d < E.P1_END for d in self.dates])

    # ---- add-on close exits ------------------------------------------------------------------------------------
    def addon(self, signal):
        """signal(t, a) -> boolean array over the trade's minutes (True = sell at the next open). Returns nets."""
        out = self.bnet.copy()
        for i, t in enumerate(self.T):
            sig = signal(t, self.aux[t["d"]])
            hm = t["hm"]
            ok = np.array([h < "15:09" for h in hm]) & sig
            ks = np.nonzero(ok)[0]
            if not len(ks):
                continue
            k = int(ks[0])
            if k * 16 + PRIO_NEW < self.bkey[i]:
                x = float(t["o"][k + 1]) if k + 1 < len(hm) else float(t["c"][k])
                e = float(t["entry"])
                out[i] = (x - e) * 65 - E.charges(e, x, 65)
        return out

    def engine(self, **over):
        P = E.default(**{"LTP_MODE": 1.0, **over})
        px, _, _ = E.sim_all(self.D, P)
        return E.nets(px, self.D["entry"], 0.0)

    # ---- scoring -----------------------------------------------------------------------------------------------
    def scope(self, train_to, test_from=None, test_to=None):
        tr = np.array([d < train_to for d in self.dates])
        te = np.array([(test_from is None or d >= test_from) and (test_to is None or d < test_to) for d in self.dates]) & ~tr
        return tr, te, F.sessions_between(None, train_to), F.sessions_between(test_from, test_to)

    def choose(self, variants, tr, s1):
        b = stat(self.bnet[tr], s1)
        best, bs = None, -np.inf
        for name, v in variants.items():
            m = stat(v[tr], s1)
            if m["net"] >= b["net"] and m["pf"] >= b["pf"] and m["dd"] >= b["dd"] - 1e-6 and m["sharpe"] > bs:
                best, bs = name, m["sharpe"]
        return best


def families(st: Study):
    out = {}
    T, A = st.T, st.aux
    sg = lambda t: 1.0 if t["right"] == "CE" else -1.0  # noqa: E731
    held = lambda t: np.array([lab_mins(h) - lab_mins(t["ehm"]) for h in t["hm"]], dtype=float)  # noqa: E731
    red = lambda t: np.array([float(c) < float(t["entry"]) for c in t["c"]])  # noqa: E731

    # bnf
    fam = {}
    for K in (1.0, 1.5, 2.0, 2.5):
        for mode in ("against", "diverge"):
            for gate in ("all", "red"):
                for N in (1, 5):
                    def sig(t, a, K=K, mode=mode, gate=gate, N=N):
                        pre = a["bnf_pre"]
                        r = np.diff(np.log(pre[np.isfinite(pre)]))
                        sd = max(float(np.std(r)) if len(r) > 10 else 0.0, 2e-4)
                        h = held(t)
                        rb = a["bnf"][1:] / a["bnf"][0] - 1
                        s = sg(t) * rb <= -K * sd * np.sqrt(np.maximum(1.0, h))
                        if mode == "diverge":
                            s &= sg(t) * (np.asarray(t["sc"], float) / t["entry_spot"] - 1) >= 0
                        if gate == "red":
                            s &= red(t)
                        return s & (h >= N) & np.isfinite(rb)
                    fam[f"bnf K{K} {mode} {gate} N{N}"] = st.addon(sig)
    out["bnf"] = fam

    # oi: thresholds from P1 trade-minutes only
    def oi_w(t, a):
        a = dict(a, oi_up=np.where(a["oi_up"] > 0, a["oi_up"], np.nan), oi_dn=np.where(a["oi_dn"] > 0, a["oi_dn"], np.nan))
        up0, dn0 = a["oi_up"][0], a["oi_dn"][0]
        den = up0 + dn0
        if not (den > 0):
            return np.full(len(t["hm"]), np.nan)
        return sg(t) * ((a["oi_up"][1:] - up0) - (a["oi_dn"][1:] - dn0)) / den if sg(t) > 0 else \
            ((a["oi_dn"][1:] - dn0) - (a["oi_up"][1:] - up0)) / den
    pool = np.concatenate([oi_w(t, A[t["d"]])[held(t) >= 10] for t in T if t["d"] < E.P1_END])
    pool = pool[np.isfinite(pool)]
    fam = {}
    for q in (0.80, 0.90, 0.95, 0.98):
        th = float(np.quantile(pool, q))
        for gate in ("all", "red"):
            for N in (10, 30):
                def sig(t, a, th=th, gate=gate, N=N):
                    w = oi_w(t, a)
                    s = np.nan_to_num(w, nan=-np.inf) >= th
                    if gate == "red":
                        s &= red(t)
                    return s & (held(t) >= N)
                fam[f"oi q{q} ({th:.3f}) {gate} N{N}"] = st.addon(sig)
    out["oi"] = fam

    # skew
    fam = {}
    for d in (0.01, 0.02, 0.03, 0.05):
        for gate in ("all", "red"):
            for N in (5, 15):
                def sig(t, a, d=d, gate=gate, N=N):
                    sp = a["iv_pe"] - a["iv_ce"]
                    z = sg(t) * (sp[1:] - sp[0])
                    s = np.nan_to_num(z, nan=-np.inf) >= d
                    if gate == "red":
                        s &= red(t)
                    return s & (held(t) >= N)
                fam[f"skew d{d} {gate} N{N}"] = st.addon(sig)
    out["skew"] = fam

    # basis
    fam = {}
    for b in (2.0, 4.0, 6.0, 10.0):
        for gate in ("all", "red"):
            for N in (5, 15):
                def sig(t, a, b=b, gate=gate, N=N):
                    u = -sg(t) * (a["basis"][1:] - a["basis"][0]) / t["entry_spot"] * 1e4
                    s = np.nan_to_num(u, nan=-np.inf) >= b
                    if gate == "red":
                        s &= red(t)
                    return s & (held(t) >= N)
                fam[f"basis b{b} {gate} N{N}"] = st.addon(sig)
    out["basis"] = fam

    # split: the second lot under a different exit
    menu = {"TP .30": dict(TP=0.30), "TP .50": dict(TP=0.50), "TP .80": dict(TP=0.80), "TP 1.0": dict(TP=1.0),
            "EOD 12:30": dict(EOD=750.0), "EOD 13:30": dict(EOD=810.0), "EOD 14:30": dict(EOD=870.0),
            "trail tight": dict(W0=0.20, W1=0.15), "trail loose": dict(W0=0.35, W1=0.25),
            "v21": dict(FL_T=0.0, IV_D=9.0), "late TP .30": dict(LTP_LV=0.30), "late TP .60": dict(LTP_LV=0.60),
            "BE .10": dict(BE=0.10), "BE .30": dict(BE=0.30), "floor 1500 all IV": dict(FL_T=1500.0, FL_IVMAX=99.0),
            "floor 4000/2000": dict(FL_T=4000.0, FL_KEEP=2000.0)}
    px0, _, k0 = E.sim_all(st.D, st.P0)
    fam = {}
    for name, over in menu.items():
        P = E.default(**{"LTP_MODE": 1.0, **over})
        px, _, k = E.sim_all(st.D, P)
        v = E.nets(px, st.D["entry"], 0.0)
        apart = (np.abs(px - px0) > 1e-9) | (k != k0)
        fam["split " + name] = 0.5 * (st.bnet + v) - SPLIT_EXTRA * apart
    out["split"] = fam

    out["fill"] = {"fill at close": st.engine(FILL=1.0)}
    out["eod"] = {f"EOD {h}": st.engine(EOD=float(m)) for h, m in (("15:15", 915), ("15:20", 920), ("15:24", 924))}
    return out


def lab_mins(hm):
    return int(hm[:2]) * 60 + int(hm[3:5])


def main():
    aux = pickle.load(open(sys.argv[1], "rb"))
    st = Study(aux)
    fams = families(st)
    s_all, s1, s2 = E.sessions()
    res = {"base": {"p1": stat(st.bnet[st.p1], s1), "p2": stat(st.bnet[~st.p1], s2)}, "families": {}}
    print(f"base  P1 {res['base']['p1']}\n      P2 {res['base']['p2']}", flush=True)
    for fn, fam in fams.items():
        tr, te, a1, a2 = st.scope(E.P1_END)
        pick = st.choose(fam, tr, a1)
        info = {"variants": len(fam), "pick": pick}
        # information only (P2 not used to choose): how many variants beat the base's P2 net
        info["share_p2_up"] = float(np.mean([v[~st.p1].sum() > st.bnet[~st.p1].sum() for v in fam.values()]))
        info["share_p1_up"] = float(np.mean([v[st.p1].sum() > st.bnet[st.p1].sum() for v in fam.values()]))
        if pick:
            v = fam[pick]
            info["p1"], info["p2"] = stat(v[st.p1], s1), stat(v[~st.p1], s2)
            info["changed"] = int((np.abs(v - st.bnet) > 0.01).sum())
        wf_p, wf_b = 0.0, 0.0
        years = []
        for name, _a, b, c, d in S.FOLDS[1:]:
            tr, te, a1, a2 = st.scope(b, c, d)
            pk = st.choose(fam, tr, a1)
            v = fam[pk] if pk else st.bnet
            years.append((name, pk, float(v[te].sum()), float(st.bnet[te].sum())))
            wf_p += v[te].sum()
            wf_b += st.bnet[te].sum()
        info["wf"] = dict(pick=float(wf_p), base=float(wf_b), years=years)
        res["families"][fn] = info
        p2 = info.get("p2")
        print(f"{fn:6s} {len(fam):3d} variants | P1 pick: {pick} | "
              + (f"P1 net {info['p1']['net']:,.0f} Sh {info['p1']['sharpe']:.2f} | P2 net {p2['net']:,.0f} PF {p2['pf']:.2f} "
                 f"Sh {p2['sharpe']:.2f} DD {p2['dd']:,.0f} | changed {info['changed']}" if pick else "none passes P1")
              + f" | WF {wf_p:,.0f} vs {wf_b:,.0f} | share up P1 {info['share_p1_up']:.2f} P2 {info['share_p2_up']:.2f}",
              flush=True)
        if fn in ("fill", "eod"):
            for k, v in fam.items():
                print(f"       {k}: P1 {stat(v[st.p1], s1)['net']:,.0f} P2 {stat(v[~st.p1], s2)['net']:,.0f} "
                      f"all Sh {stat(v, s_all)['sharpe']:.2f} DD {stat(v, s_all)['dd']:,.0f}", flush=True)
    json.dump(res, open(sys.argv[2], "w"), indent=1, default=str)


if __name__ == "__main__":
    main()
