"""v27 pooled exit tuning (Dec 2026, asked for by the owner: "make the exits better"). Every earlier search tuned the
exits on 414 NIFTY trades (2021-24), too few for a strategy whose best tenth of trades earns all of its profit. Here
the exits are tuned on every real option path available before 22 March 2024 and tested on the system's actual NIFTY
trades after it. Fixed before any result was seen:

  training  trades before the cut-off from: the system's NIFTY trades; four variants of its entry on the same real
            data (prep_lean with a 60- or 120-minute channel, or an at-the-money or four-strikes-in-the-money option;
            duplicates of an earlier set's (day, minute, strike, side) dropped); BANKNIFTY and SENSEX trades from the
            same entry rule (their own previous-session levels), their rupees scaled by the ratio of median premiums
            so that each trade weighs like a NIFTY trade.
  space     v24's families with a smaller ladder (3,240 settings) - stop, break-even, trail start / end / narrowing,
            runner, break-even offset; rupee floor; touch trail; late take-profit (resting limit, as the program);
            REVERSE_BRK; FAILED_BRK; PDAY_LOST; IV_GAIN; time stop; first passage.
  objective on the pooled training trades: highest per-trade Sharpe among settings whose net, profit factor and worst
            drawdown are no worse than the base's (v22 prospect final).
  search    exhaustive over every 1-, 2- and 3-family change (v24_robust.sparse: picks k1, k2, k3), then 10 million
            random settings with coordinate descent (v24_search.search: pick greedy).
  test      the picks on the actual NIFTY trades after the cut-off (exact engine, per lot, sessions as v25), once;
            yearly walk-forward with the cut-off at each 1 January (training = all pooled trades before it).

Result (224.7 million evaluations): every pick loses to the base on the actual NIFTY trades. After 22 March 2024
net -14% (k1) to -37% (greedy); yearly walk-forward 2023-26 -8% (k1) to -33% (greedy), the base winning 2023, 2024
and 2026 against every pick. The picks lean to a wider stop (40%), a break-even offset and wider trails: what
helps the pooled paths does not carry to NIFTY.

    MERIDIAN_LAB_DATA=... python -I v27_pool.py <markets dir> <variants dir> OUT.json
"""
from __future__ import annotations

import glob
import json
import os
import pickle
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import lab  # noqa: E402
import v20  # noqa: E402
import v24_engine as E  # noqa: E402
import v24_fact as F  # noqa: E402
import v24_robust as R  # noqa: E402
import v24_search as S  # noqa: E402
import v25_study as V  # noqa: E402

CUTS = [("main", E.P1_END, E.P1_END, None), ("wf2023", "2023-01-01", "2023-01-01", "2024-01-01"),
        ("wf2024", "2024-01-01", "2024-01-01", "2025-01-01"), ("wf2025", "2025-01-01", "2025-01-01", "2026-01-01"),
        ("wf2026", "2026-01-01", "2026-01-01", None)]


def small_families():
    F0 = F.families()
    lad = []
    for g in F._grid(STOP=[0.25, 0.30, 0.35, 0.40], BE=[0.15, 0.20, 0.25], W0=[0.225, 0.275, 0.325],
                     W1=[0.15, 0.20, 0.25], WT=[120.0, 180.0, 240.0],
                     RUN=[(99.0, 0.10), (0.9, 0.07), (0.9, 0.10), (0.9, 0.15), (1.2, 0.10)], BE_OFF=[0.0, 0.03]):
        g = dict(g)
        g["RUN_AT"], g["RUN_GAP"] = g.pop("RUN")
        g.update(IVW_B=0.0, CLOCK=9999.0, CLOCK_W=0.15)
        lad.append(g)
    F0["ladder"] = lad
    return F0


def pdl_for(path):
    return pickle.load(open(path, "rb"))


def tag(t, pdl):
    """Previous-session level for this trade's own market (v20's rule)."""
    t = dict(t)
    t["_pdl"] = pdl.get(t["d"])
    return t


def load_pool(markets, variants):
    own = lab.load()
    nifty_pdl = v20.pd_levels()
    sets = [("nifty", [tag(t, nifty_pdl) for t in own], 1.0)]
    seen = {(t["d"], t["ehm"], int(t["strike"]), t["right"]) for t in own}
    for f in sorted(glob.glob(os.path.join(variants, "t_*.pkl"))):
        add = []
        for t in sorted(pickle.load(open(f, "rb")), key=lambda x: x["d"]):
            key = (t["d"], t["ehm"], int(t["strike"]), t["right"])
            if key in seen:
                continue
            seen.add(key)
            add.append(tag(t, nifty_pdl))
        sets.append(("nifty " + os.path.basename(f)[2:-4], add, 1.0))
    med = float(np.median([t["entry"] for t in own]))
    for m in ("BANKNIFTY", "SENSEX"):
        d = os.path.join(markets, "lab_" + m)
        tr = pickle.load(open(os.path.join(d, "trades_all.pkl"), "rb"))
        pdl = pdl_for(os.path.join(d, "v20_pdlevels.pkl"))
        w = med / float(np.median([t["entry"] for t in tr]))
        sets.append((m.lower(), [tag(t, pdl) for t in sorted(tr, key=lambda x: x["d"])], w))
    trades, src, wt = [], [], []
    for name, tr, w in sets:
        trades += tr
        src += [name] * len(tr)
        wt += [w] * len(tr)
    order = sorted(range(len(trades)), key=lambda i: (trades[i]["d"], trades[i]["ehm"], src[i]))
    return [trades[i] for i in order], np.array([src[i] for i in order]), np.array([wt[i] for i in order]), sets


class PoolTables(F.Tables):
    def set_pool_scope(self, src, cut, test_from, test_to):
        d = self.D["d"]
        tr = np.array([x < cut for x in d])
        te = np.array([(x >= test_from) and (test_to is None or x < test_to) for x in d]) & (src == "nifty")
        self.scope = np.where(tr, 1, np.where(te, 2, 0)).astype(np.int8)
        self.s1 = float(tr.sum())            # per-trade Sharpe on the pool (several trades a day)
        self.s2 = float(te.sum())
        return self


def nifty_test(T, c, own_D, test_from, test_to):
    """Exact engine on the actual NIFTY trades in the test window, per lot, session statistics."""
    P = F.vector(T.params(c))
    px, _, _ = E.sim_all(own_D, P)
    v = E.nets(px, own_D["entry"], 0.0)
    m = np.array([(x >= test_from) and (test_to is None or x < test_to) for x in own_D["d"]])
    return v, m


def main():
    markets, variants, out = sys.argv[1], sys.argv[2], sys.argv[3]
    trades, src, wt, sets = load_pool(markets, variants)
    print("pool:", {n: len(t) for n, t, _ in sets}, "weights", {n: round(w, 3) for n, _, w in sets}, flush=True)
    D = E.pack(trades)
    T = PoolTables(D, fams=small_families(), verbose=False)
    T.N *= wt[None, :].astype(np.float32)
    own = lab.load()
    own_D = E.pack(own)
    base_v, _ = nifty_test(T, T.base(), own_D, "0000", None)
    res = {"pool": {n: len(t) for n, t, _ in sets}, "space": T.space, "folds": {}}
    for name, cut, a, b in CUTS:
        T.set_pool_scope(src, cut, a, b)
        if hasattr(T, "KN"):
            pass
        bm = T.fast(T.base())[0]
        score = S.scorer(bm, "sharpe")
        log = lambda m: print(m, flush=True)  # noqa: E731
        print(f"fold {name}: {int((T.scope == 1).sum())} training trades (pool), test NIFTY [{a}, {b})", flush=True)
        got, n1 = R.sparse(T, score, log)
        g = S.search(T, 10_000_000, seed=11, chunk=1_000_000, n_seeds=12, log=log)
        picks = {f"k{k}": c for k, (s, c) in got.items()}
        picks["greedy"] = g["best"]
        ss = F.sessions_between(a, b)
        fold = {"train_trades": int((T.scope == 1).sum()), "evals": n1 + g["evals"], "picks": {}}
        bmask = np.array([(x >= a) and (b is None or x < b) for x in own_D["d"]])
        fold["base_test"] = V.stat(base_v[bmask], ss)
        for k, c in picks.items():
            v, m = nifty_test(T, c, own_D, a, b)
            st = V.stat(v[m], ss)
            fold["picks"][k] = dict(test=st, desc=T.describe(c), params=T.params(c),
                                    train=dict(zip(F.FAST, map(float, T.fast(c)[0]))),
                                    changed=int((np.abs(v[m] - base_v[m]) > 0.01).sum()))
            bt = fold["base_test"]
            print(f"  {k:6s} NIFTY test net {st['net']:,.0f} PF {st['pf']:.3f} Sh {st['sharpe']:.3f} DD {st['dd']:,.0f} "
                  f"| base {bt['net']:,.0f} PF {bt['pf']:.3f} Sh {bt['sharpe']:.3f} DD {bt['dd']:,.0f} "
                  f"| changed {fold['picks'][k]['changed']}", flush=True)
            print("         " + T.describe(c), flush=True)
        res["folds"][name] = fold
        json.dump(res, open(out, "w"), indent=1, default=float)
    print("total evaluations", sum(f["evals"] for f in res["folds"].values()), flush=True)


if __name__ == "__main__":
    main()
