"""v24 statistics on a v24_search run: is the search's pick better than the base beyond what searching buys?

  1. holdout   the main pick (chosen on P1) on P2: per-lot metrics and a paired stationary bootstrap of the per-trade
               difference to the base (P(mean difference <= 0)).
  2. walk-forward  each test year's pick (chosen on the years before it) on that year, concatenated 2023 - May 2026,
               against the base on the same trades.
  3. PBO       combinatorially symmetric cross-validation (Bailey, Borwein, Lopez de Prado & Zhu, 2015): 16 time
               blocks, all 12,870 half/half splits; the probability that the in-sample best (by Sharpe) of the
               candidate set ranks below the median out of sample, and that it trails the base out of sample.
  4. reality check / SPA (White 2000; Hansen 2005) over the candidate set on all trades: H0 no candidate's mean
               per-trade P&L beats the base's. Stationary bootstrap, mean block 10 trades, 2,000 draws.
  5. deflated Sharpe (Bailey & Lopez de Prado 2014) of the main pick's P1 Sharpe, for the number of combinations
               the main search evaluated and the spread of Sharpe across random combinations.
The candidate set is a subset of all evaluated combinations (the search's best 400, its descent end points, 20,000
random ones and the base), so 3 and 4 understate the search's multiplicity: their p-values are optimistic.

    MERIDIAN_LAB_DATA=... python -I v24_stats.py RUN.json
"""
from __future__ import annotations

import itertools
import json
import math
import os
import sys

import numpy as np
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import v23  # noqa: E402
import v24_engine as E  # noqa: E402
import v24_fact as F  # noqa: E402


def stat(v, sess):
    v = np.asarray(v, dtype=np.float64)
    tot = v.sum()
    gw, gl = v[v > 0].sum(), -v[v <= 0].sum()
    mu = tot / sess
    var = (v ** 2).sum() / sess - mu * mu
    cum = np.cumsum(v)
    dd = float((cum - np.maximum.accumulate(np.maximum(cum, 0))).min())
    return dict(net=float(tot), pf=float(gw / max(gl, 1e-9)), sharpe=float(mu / math.sqrt(var) * math.sqrt(252)),
                dd=min(0.0, dd), n=int(len(v)))


def stationary_idx(n, mean_block, rng):
    idx = np.empty(n, dtype=np.int64)
    p = 1.0 / mean_block
    i = rng.integers(n)
    for t in range(n):
        if t > 0 and rng.random() < p:
            i = rng.integers(n)
        else:
            i = (i + 1) % n if t > 0 else i
        idx[t] = i
    return idx


def paired_boot(d, B=4000, mean_block=10, seed=3):
    """P(mean of the per-trade difference d <= 0) under a stationary bootstrap (centred at the observed mean)."""
    rng = np.random.default_rng(seed)
    n = len(d)
    m = d.mean()
    cnt = 0
    for _ in range(B):
        mb = d[stationary_idx(n, mean_block, rng)].mean()
        if mb - m >= m:            # the shift needed to reach zero from the observed mean
            cnt += 1
    return cnt / B


@njit(cache=True, parallel=True)
def _cscv(S, Q, sess, splits, base_j):
    """For each split (mask over blocks): in-sample best by Sharpe, its out-of-sample relative rank, whether it
    beats the base out of sample."""
    ns, nb = splits.shape
    nc = S.shape[0]
    rank = np.empty(ns)
    beat = np.empty(ns)
    for k in prange(ns):
        best = -1e18
        bj = 0
        oos = np.empty(nc)
        for j in range(nc):
            s1 = 0.0
            q1 = 0.0
            n1 = 0.0
            s2 = 0.0
            q2 = 0.0
            n2 = 0.0
            for b in range(nb):
                if splits[k, b]:
                    s1 += S[j, b]
                    q1 += Q[j, b]
                    n1 += sess[b]
                else:
                    s2 += S[j, b]
                    q2 += Q[j, b]
                    n2 += sess[b]
            m1 = s1 / n1
            v1 = q1 / n1 - m1 * m1
            sr1 = m1 / math.sqrt(v1) if v1 > 0 else 0.0
            m2 = s2 / n2
            v2 = q2 / n2 - m2 * m2
            oos[j] = m2 / math.sqrt(v2) if v2 > 0 else 0.0
            if sr1 > best:
                best = sr1
                bj = j
        x = oos[bj]
        below = 0.0
        for j in range(nc):
            if oos[j] < x:
                below += 1.0
        rank[k] = (below + 1.0) / (nc + 1.0)
        beat[k] = 1.0 if x > oos[base_j] else 0.0
    return rank, beat


def pbo(nets, dates, base_j, nblk=16):
    n = nets.shape[1]
    edges = np.linspace(0, n, nblk + 1).astype(int)
    blk = np.zeros(n, dtype=np.int64)
    for b in range(nblk):
        blk[edges[b]:edges[b + 1]] = b
    S = np.zeros((nets.shape[0], nblk))
    Q = np.zeros((nets.shape[0], nblk))
    for b in range(nblk):
        S[:, b] = nets[:, blk == b].sum(axis=1)
        Q[:, b] = (nets[:, blk == b] ** 2).sum(axis=1)
    sess = np.array([F.sessions_between(dates[edges[b]], dates[edges[b + 1]] if b + 1 < nblk else None)
                     for b in range(nblk)], dtype=np.float64)
    splits = np.array([[b in c for b in range(nblk)] for c in itertools.combinations(range(nblk), nblk // 2)])
    rank, beat = _cscv(S, Q, sess, splits, base_j)
    logit = np.log(rank / (1 - rank))
    return dict(pbo=float((logit <= 0).mean()), p_trails_base=float(1 - beat.mean()), splits=len(splits),
                median_rank=float(np.median(rank)))


def reality_check(nets, base_j, B=2000, mean_block=10, seed=5):
    d = nets - nets[base_j][None, :]
    keep = np.ones(len(d), dtype=bool)
    keep[base_j] = False
    d = d[keep]
    n = d.shape[1]
    m = d.mean(axis=1)
    rng = np.random.default_rng(seed)
    boots = np.empty((B, len(d)))
    for b in range(B):
        boots[b] = d[:, stationary_idx(n, mean_block, rng)].mean(axis=1)
    om = np.sqrt(n) * boots.std(axis=0) + 1e-9
    v_rc = np.sqrt(n) * m.max()
    rc = np.sqrt(n) * (boots - m[None, :]).max(axis=1)
    t = np.sqrt(n) * m / om
    v_spa = max(t.max(), 0.0)
    mu_c = np.where(t <= -np.sqrt(2 * np.log(np.log(n))), m, 0.0)
    spa = np.maximum((np.sqrt(n) * (boots - mu_c[None, :]) / om[None, :]).max(axis=1), 0.0)
    return dict(rc_p=float((rc >= v_rc).mean()), spa_p=float((spa >= v_spa).mean()),
                best_mean_gain_per_trade=float(m.max()), candidates=int(len(d)))


def deflated_sharpe(sr_daily, T_obs, skew, kurt, var_sr, N):
    g = 0.5772156649
    from scipy.stats import norm
    sr0 = math.sqrt(var_sr) * ((1 - g) * norm.ppf(1 - 1.0 / N) + g * norm.ppf(1 - 1.0 / (N * math.e)))
    z = (sr_daily - sr0) * math.sqrt(T_obs - 1) / math.sqrt(1 - skew * sr_daily + (kurt - 1) / 4 * sr_daily ** 2)
    return float(norm.cdf(z)), float(sr0)


def main():
    run = json.load(open(sys.argv[1]))
    D = E.pack(v23.trades())
    T = F.Tables(D, verbose=False, cache=os.environ.get("V24_CACHE"))
    dates = D["d"]
    p1 = np.array([d < E.P1_END for d in dates])
    out = {}
    base = T.base()
    bn, _ = T.nets(base)
    bn = bn[0]
    s_all, s1, s2 = E.sessions()
    # 1. holdout
    m = run["folds"].get("main")
    if m:
        pk = np.array(m["pick_rows"], dtype=np.int32)
        pn = T.nets(pk)[0][0]
        d2 = (pn - bn)[~p1]
        out["holdout"] = dict(pick_p2=stat(pn[~p1], s2), base_p2=stat(bn[~p1], s2), pick_p1=stat(pn[p1], s1),
                              base_p1=stat(bn[p1], s1), changed_p2=int((np.abs(d2) > 0.01).sum()),
                              p_no_gain_p2=paired_boot(d2), pick=T.describe(pk))
        # 5. deflated Sharpe on P1
        z = np.load(sys.argv[1].replace(".json", "_main.npz"))
        sh = z["sample_m"][:, 2] / math.sqrt(252)
        v = pn[p1]
        daily = np.concatenate([v, np.zeros(int(s1) - len(v))])
        mu, sd = daily.mean(), daily.std()
        skew = float(((daily - mu) ** 3).mean() / sd ** 3)
        kurt = float(((daily - mu) ** 4).mean() / sd ** 4)
        dsr, sr0 = deflated_sharpe(mu / sd, len(daily), skew, kurt, float(np.var(sh[np.isfinite(sh)])), m["evals"])
        out["deflated_sharpe"] = dict(dsr=dsr, sr0_annual=sr0 * math.sqrt(252), pick_sr_annual=mu / sd * math.sqrt(252),
                                      trials=m["evals"])
        # 3, 4 over the candidate set
        C = np.vstack([base[None, :], z["finals"], z["top"], z["sample_c"]])
        _, u = np.unique(C, axis=0, return_index=True)
        C = C[np.sort(u)]
        nets, _ = T.nets(C)
        bj = 0
        out["pbo"] = pbo(nets, dates, bj)
        out["reality_check"] = reality_check(nets, bj)
    # 2. walk-forward
    wf = [k for k in run["folds"] if k.startswith("wf")]
    if wf:
        pn_all, bn_all = [], []
        rows = []
        for k in sorted(wf):
            f = run["folds"][k]
            spec = [x for x in __import__("v24_search").FOLDS if x[0] == k][0]
            _, a, b, c, d = spec
            sel = np.array([(c is None or x >= c) and (d is None or x < d) for x in dates])
            pn = T.nets(np.array(f["pick_rows"], dtype=np.int32))[0][0]
            ss = F.sessions_between(c, d)
            rows.append(dict(fold=k, pick=stat(pn[sel], ss), base=stat(bn[sel], ss)))
            pn_all.append(pn[sel])
            bn_all.append(bn[sel])
        ss = F.sessions_between("2023-01-01", None)
        P, Bv = np.concatenate(pn_all), np.concatenate(bn_all)
        out["walk_forward"] = dict(years=rows, pick=stat(P, ss), base=stat(Bv, ss), p_no_gain=paired_boot(P - Bv))
    json.dump(out, open(sys.argv[1].replace(".json", "_stats.json"), "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
