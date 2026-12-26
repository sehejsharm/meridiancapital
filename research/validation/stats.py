"""Section 1 of PLAN.md: is the profit real, or found by searching?   python -I stats.py <store dir> <out.json> <part>

Parts: overfit (1.1-1.3), sens (1.4), noise and search (1.5a), boot (1.5b), ablate (1.6). Research only.
RULE=v25 in the environment runs them on program v25: its entry's settings are drawn, moved and taken out with the exits'.
"""
from __future__ import annotations

import itertools
import json
import math
import sys

import numpy as np
from numba import njit, prange
from scipy.stats import kurtosis, norm, skew

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402

# Settings the change log and the lab record as tried up to v20 and after it: 576,232 exits, 166,000 no-trail exits,
# 27,648 and 3,600 and 2,300 and 2,000 more, and 65 entry changes.
ON_RECORD = 576_232 + 166_000 + 27_648 + 3_600 + 2_300 + 2_000 + 65
if E.TREND:                                       # v25 kept those exits and tried about 700 settings of its entry (branch test, research/trendday)
    ON_RECORD += 700
NSET = 6000
FEW = 60 if E.TREND else 200                      # settings with fewer trades than this are left out: about a quarter of the live rule's


def universe(n, seed=11):
    """The live settings and n-1 others drawn from the ranges the lab has searched."""
    r = np.random.default_rng(seed)
    pick = lambda *v: v[r.integers(len(v))]  # noqa: E731
    rows = [E.cfg()]
    while len(rows) < n:
        dmin, dmax = pick((0, 6), (1, 6), (2, 6), (3, 6), (2, 4), (2, 8), (0, 2), (4, 8))
        w0 = pick(.15, .2, .25, .275, .3, .35)
        if E.TREND:                                   # clock times are the start of the last candle read: 674 is 11:15
            rows.append(E.cfg(LB=pick(30, 45, 60, 75, 90, 105, 120), START=pick(674, 689, 704, 719, 734, 749, 764), CUT=pick(779, 809, 839, 869), TK=pick(1.25, 1.5, 1.75, 2., 2.25), TN=pick(10, 12, 14, 17, 20),
                              ITM=pick(-1, 0, 1, 2, 3, 4), DMIN=dmin, DMAX=dmax, STOP=pick(.2, .25, .3, .35, .45, .6), BE=pick(.1, .15, .2, .25, .3, .4),
                              W0=w0, W1=min(w0, pick(.1, .15, .2, .25)), RUN_AT=pick(.6, .9, 1.2, 99), LTP_LV=pick(.3, .4, .5, .6, 99),
                              LTP_MIN=pick(120, 180, 240), RB_R=pick(-1, .5, .75, 1), SIG_K=pick(-1, .75, 1, 1.5, 2), PD_K=pick(-1, .1, .2, .3)))
            continue
        rows.append(E.cfg(LB=pick(30, 45, 60, 75, 90, 105, 120, 150, 180), START=pick(585, 600, 615, 630, 660), CUT=pick(720, 780, 840, 870),
                          ITM=pick(-1, 0, 1, 2, 3, 4), DMIN=dmin, DMAX=dmax, STOP=pick(.2, .25, .3, .35, .45, .6), BE=pick(.1, .15, .2, .25, .3, .4),
                          W0=w0, W1=min(w0, pick(.1, .15, .2, .25)), RUN_AT=pick(.6, .9, 1.2, 99), LTP_LV=pick(.3, .4, .5, .6, 99),
                          LTP_MIN=pick(120, 180, 240), RB_R=pick(-1, .5, .75, 1), SIG_K=pick(-1, .75, 1, 1.5, 2), PD_K=pick(-1, .1, .2, .3)))
    return np.array(rows)


def boot_counts(T, B, block, seed):
    """Stationary bootstrap (Politis & Romano): how often each day is drawn, for B draws."""
    r = np.random.default_rng(seed)
    out = np.zeros((B, T), dtype=np.float32)
    new = r.random((B, T)) < 1 / block
    st = r.integers(T, size=(B, T))
    cur = st[:, 0]
    rows = np.arange(B)
    for t in range(T):
        cur = np.where(new[:, t], st[:, t], cur)
        np.add.at(out, (rows, cur), 1)
        cur = (cur + 1) % T
    return out


def psr(d, sr0=0.0):
    """Probabilistic Sharpe ratio: P(true daily Sharpe > sr0), with the returns' own skew and fat tails."""
    s = d.mean() / d.std()
    return float(norm.cdf((s - sr0) * math.sqrt(len(d) - 1) / math.sqrt(1 - skew(d) * s + (kurtosis(d, fisher=False) - 1) / 4 * s * s)))


def expected_max(var, n):
    g = 0.5772156649
    return 0.0 if n <= 1 else math.sqrt(var) * ((1 - g) * norm.ppf(1 - 1 / n) + g * norm.ppf(1 - 1 / (n * math.e)))


# The live settings were themselves chosen on these days, so they are left out of the pool that PBO and CPCV choose from:
# with them in it, "held-out" data would have been seen.
def cscv(D, nb=16):
    """Probability of backtest overfitting (Bailey, Borwein, Lopez de Prado & Zhu): every half against its other half."""
    ed = np.linspace(0, D.shape[1], nb + 1).astype(int)
    A = np.stack([D[:, a:b].sum(1) for a, b in zip(ed, ed[1:])], 1).astype(np.float64)
    Q = np.stack([(D[:, a:b].astype(np.float64) ** 2).sum(1) for a, b in zip(ed, ed[1:])], 1)
    n = np.diff(ed)
    rank, isb, oos = [], [], []
    for c in itertools.combinations(range(nb), nb // 2):
        w = np.zeros(nb)
        w[list(c)] = 1

        def sh(v):
            m, t = A @ v, n @ v
            return m / t / np.sqrt(np.maximum(Q @ v / t - (m / t) ** 2, 1e-9))
        a, b = sh(w), sh(1 - w)
        j = int(a.argmax())
        rank.append((b < b[j]).mean())
        isb.append(a[j])
        oos.append(b[j])
    rank, isb, oos = map(np.array, (rank, isb, oos))
    return dict(pbo=float((rank < 0.5).mean()), splits=len(rank), chosen_loses_oos=float((oos < 0).mean()),
                median_rank=float(np.median(rank)), sharpe_in=float(np.median(isb) * 252**.5), sharpe_out=float(np.median(oos) * 252**.5))


def cpcv(D, G=10, k=2, embargo=5):
    """Combinatorial purged cross-validation. No trade lasts past its day, so nothing overlaps; a day's signal reads the
    session before it, so `embargo` sessions either side of a held-out block are taken out of training."""
    T = D.shape[1]
    ed = np.linspace(0, T, G + 1).astype(int)
    D = D.astype(np.float64)
    paths = {g: [] for g in range(G)}
    picks, split_pnl = [], []
    for test in itertools.combinations(range(G), k):
        tr = np.ones(T, bool)
        for g in test:
            tr[max(0, ed[g] - embargo):ed[g + 1] + embargo] = False
        a = D[:, tr]
        j = int((a.mean(1) / np.maximum(a.std(1), 1e-9)).argmax())
        picks.append(j)
        o = [D[j, ed[g]:ed[g + 1]] for g in test]
        split_pnl.append(E.sharpe(np.concatenate(o)))
        for g, v in zip(test, o):
            paths[g].append((j, v))
    nP = len(paths[0])
    P = [np.concatenate([paths[g][q][1] for g in range(G)]) for q in range(nP)]
    sh = np.array([E.sharpe(p) for p in P])
    return dict(paths=nP, splits=len(picks), path_sharpe=[round(float(x), 2) for x in np.sort(sh)], path_pf=[round(E.pf(p), 2) for p in P],
                paths_in_profit=float(np.mean([p.sum() > 0 for p in P])), splits_in_profit=float(np.mean(np.array(split_pnl) > 0)),
                different_picks=len(set(picks)))


def live_paths(d, G=10, k=2):
    ed = np.linspace(0, len(d), G + 1).astype(int)
    v = [E.sharpe(np.concatenate([d[ed[g]:ed[g + 1]] for g in c])) for c in itertools.combinations(range(G), k)]
    return dict(splits_in_profit=float(np.mean(np.array(v) > 0)), sharpe_p10_p50_p90=[round(float(x), 2) for x in np.percentile(v, [10, 50, 90])])


def reality(D, B=3000, block=10, seed=5):
    """White's reality check and Hansen's SPA against doing nothing: is the best of all settings above zero?"""
    D = D.astype(np.float64)
    T = D.shape[1]
    m = D.mean(1)
    C = boot_counts(T, B, block, seed)
    M = (C @ D.T.astype(np.float32)) / T                               # bootstrap means (B, settings)
    om = np.maximum(M.std(0), 1e-9)
    rc = float(((M - m).max(1) >= m.max()).mean())
    t = m / om
    centre = np.where(t <= -math.sqrt(2 * math.log(math.log(T))), 0.0, m)   # Hansen: hopeless settings stay hopeless
    spa = float((np.maximum(((M - centre) / om).max(1), 0) >= max(t.max(), 0)).mean())
    live = float(((M[:, 0] - m[0]) >= m[0]).mean())
    return dict(settings=len(D), white_p=rc, spa_p=spa, live_alone_p=live, best_mean_vs_live=float(m.max() / m[0]))


def overfit(S):
    days = np.flatnonzero(S.has)
    U = universe(NSET)
    D = E.many(S, U, days)
    seen = ~S.unseen[days]
    n = (D != 0).sum(1)
    keep = (n >= FEW) | (np.arange(len(U)) == 0)
    U, D = U[keep], D[keep]
    out = {"settings": len(U)}
    for name, k in (("tuned", seen), ("all", np.ones(len(days), bool))):
        X = D[:, k].astype(np.float64)
        sr = X.mean(1) / X.std(1)
        ev = np.linalg.eigvalsh(np.corrcoef(X[:1500]))
        neff = float(ev.sum() ** 2 / (ev**2).sum())
        live = X[0]
        ds = {str(N): round(psr(live, expected_max(sr.var(), N)), 4) for N in (1, 10, 100, 1000, len(U), ON_RECORD)}
        # the number of tries at which the deflated Sharpe falls to 0.95
        N95 = next((N for N in np.unique(np.logspace(0, 7, 400).astype(int)) if psr(live, expected_max(sr.var(), int(N))) < .95), None)
        out[name] = dict(days=int(k.sum()), sharpe=round(E.sharpe(live), 3), skew=round(float(skew(live)), 2), kurt=round(float(kurtosis(live, fisher=False)), 1),
                         psr=round(psr(live), 4), dsr=ds, on_record=ON_RECORD, tries_at_095=None if N95 is None else int(N95), effective_tries=round(neff, 1),
                         dsr_at_effective=round(psr(live, expected_max(sr.var(), max(2, neff))), 4), expected_best_by_luck=round(expected_max(sr.var(), ON_RECORD) * 252**.5, 2),
                         sharpe_p5_p50_p95=[round(float(v) * 252**.5, 2) for v in np.percentile(sr, [5, 50, 95])],
                         settings_in_profit=round(float((X.mean(1) > 0).mean()), 3), live_percentile=round(float((sr < sr[0]).mean()), 3),
                         pbo=cscv(X[1:]), cpcv=cpcv(X[1:]), pbo_with_live=cscv(X)["pbo"], cpcv_live=live_paths(X[0]), reality=reality(X))
    a, b = D[:, seen], D[:, ~seen]
    sa, sb = a.mean(1) / a.std(1), b.mean(1) / np.maximum(b.std(1), 1e-9)
    top = np.argsort(-sa)[:max(1, len(sa) // 100)]
    out["carry"] = dict(rank_corr=round(float(np.corrcoef(sa.argsort().argsort(), sb.argsort().argsort())[0, 1]), 3),
                        unseen_in_profit_all=round(float((b.mean(1) > 0).mean()), 3), unseen_in_profit_top1pct=round(float((b[top].mean(1) > 0).mean()), 3),
                        unseen_sharpe_all=round(float(np.median(sb) * 252**.5), 2), unseen_sharpe_top1pct=round(float(np.median(sb[top]) * 252**.5), 2),
                        live_unseen_percentile=round(float((sb < sb[0]).mean()), 3))
    return out


def sens(S):
    days = np.flatnonzero(S.has)
    names, rows = ["live"], [E.cfg()]
    cont = ["LB", "START", "CUT", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N"] + (["TK", "TN"] if E.TREND else [])

    def move(n, f):
        v = E.LIVE[n]
        if n in ("START", "CUT"):                     # clock settings move as minutes after the open
            return 555 + round((v - 555) * f)
        return max(1, round(v * f)) if n in ("LB", "WT", "LTP_MIN", "PD_N", "TN") else v * f
    for n in cont:
        for f in (.8, .9, 1.1, 1.2):
            names.append(f"{n} {f - 1:+.0%}")
            rows.append(E.cfg(**{n: move(n, f)}))
    for n, vs in (("ITM", (0, 1, 3, 4)), ("DMIN", (1, 3)), ("DMAX", (5, 7, 8)), ("LB", (30, 45, 60, 120, 150, 180, 240)), ("STOP", (.15, .2, .4, .5, .6)),
                  ("START", (674, 689, 699, 703, 705, 709, 719, 734, 749) if E.TREND else (585, 600, 630, 645, 660)), ("CUT", (779, 809, 869) if E.TREND else (690, 720, 780, 870)),
                  *((("TK", (1., 1.25, 1.5, 2., 2.25, 2.5)), ("TN", (7, 10, 20, 30))) if E.TREND else ())):
        for v in vs:
            names.append(f"{n}={v}")
            rows.append(E.cfg(**{n: v}))
    r = np.random.default_rng(3)
    nj = 2000
    J = [E.cfg(**{n: move(n, 1 + r.uniform(-.2, .2)) for n in cont}) for _ in range(nj)]
    D = E.many(S, np.array(rows + J), days)
    un = S.unseen[days]
    tot, base = D.sum(1), D[0].sum()
    tab = {n: dict(profit=round(float(tot[i] / base), 3), pf=round(E.pf(D[i]), 3), pf_tuned=round(E.pf(D[i][~un]), 3), pf_unseen=round(E.pf(D[i][un]), 3), trades=int((D[i] != 0).sum()))
           for i, n in enumerate(names)}
    j = tot[len(rows):] / base
    near = [n for n in names if "%" in n]
    worst = min(near, key=lambda n: tab[n]["profit"])
    # smoothness: how far each +-10% point is from the straight line between its neighbours, as a share of the profit
    kink = max((abs(tab[f"{n} -10%"]["profit"] - (tab[f"{n} -20%"]["profit"] + 1) / 2), n) for n in cont)
    return dict(table=tab, worst_single=[worst, tab[worst]["profit"]], moves_within_30pct=round(float(np.mean([tab[n]["profit"] >= .7 for n in near])), 3), largest_kink=[kink[1], round(kink[0], 3)],
                joint=dict(n=nj, keep_half=round(float((j >= .5).mean()), 3), in_profit=round(float((j > 0).mean()), 3), better_than_live=round(float((j > 1).mean()), 3),
                           p5_p50_p95=[round(float(v), 2) for v in np.percentile(j, [5, 50, 95])]))


@njit(cache=True)
def _noise_day(P, d, x, m, d0, b0, blocks, lo, hi, ph, pl, step, band, iv, fair):
    """The rules on one made-up session; the option is priced by Black-Scholes at that day's real at-the-money volatility.
    fair: its time value runs off in trading minutes, at the pace the made-up index moves, so that holding it is worth
    nothing before costs. Otherwise in calendar time, as real quotes are read."""
    a, b = d0[d], d0[d + 1]
    i, sg, _h, _l = E.entry(P, x, m, d0, d)
    if i < 0:
        return 1, 0.0, 0.0
    best = -1
    for q in range(b0[d], b0[d + 1]):
        if P[4] <= blocks[q, 2] <= P[5] and (best < 0 or blocks[q, 2] < blocks[best, 2]):
            best = q
    if best < 0:
        return 2, 0.0, 0.0
    k = math.floor(x[i, 3] / 100.0 / step + 0.5) * step - sg * int(P[3]) * step
    dte = blocks[best, 2]
    p = np.full((2, 375, 4), -1, dtype=np.int32)
    side = 0 if sg > 0 else 1
    for j in range(i, b):
        t = max((dte * 1440 + 929.5 - m[j]) / 525600.0, 1.0 / 525600.0)
        if fair:
            t = max((929.5 - m[j]) / (252.0 * 375.0) + dte / 365.0, 1e-7)
        for q in range(4):
            u = q if sg > 0 or q in (0, 3) else 3 - q      # a put is dearest at the index's low
            p[side, m[j] - 555, q] = int(round(E.bs(x[j, u] / 100.0, float(k), t, iv, sg > 0) * 20.0)) * 5
    bl = np.zeros((1, 7), dtype=np.int64)
    bl[0, 2], bl[0, 4] = dte, 1
    b1 = np.zeros(len(b0), dtype=np.int64)
    b1[d + 1:] = 1
    # one contract, in the first slot: the engine is told a strike grid that lands on it
    g = int(step) if step == int(step) else 50
    bl[0, 3] = int(math.floor(x[i, 3] / 100.0 / g + 0.5) * g) - sg * int(P[3]) * g
    z = E.one_day(P, d, x, m, d0, b1, bl, p, lo, hi, ph, pl, g, 10**7, i, sg)
    return z[0], z[1], z[2]


@njit(cache=True, parallel=True)
def _noise(P, days, kind, runs, seed, x, m, d0, b0, blocks, step, band, ivs, slip, lot, stt):
    """kind 0 random walk at the option's own volatility; 1 GARCH(1,1) at the same average; 2 the real minutes with
    each minute's direction drawn by a coin; 3 the real minutes, whole 15-minute pieces with a coin for each piece."""
    n = len(x)
    nd = len(d0) - 1
    out = np.zeros((runs, len(days)), dtype=np.float32)
    for r in prange(runs):
        np.random.seed(seed + r)
        y = np.empty((n, 4), dtype=np.int32)
        c = math.log(float(x[0, 0]))
        g = 1.0
        coin = 1.0
        for d in range(nd):
            sd = ivs[d] / math.sqrt(252.0 * 375.0)
            for j in range(d0[d], d0[d + 1]):
                prev = x[j - 1, 3] if j else x[0, 0]
                o = math.log(x[j, 0] / prev)
                if kind >= 2:
                    if kind == 2 or m[j] % 15 == 0 or j == d0[d]:
                        coin = 1.0 if np.random.random() < 0.5 else -1.0
                    h, l, e = math.log(x[j, 1] / prev), math.log(x[j, 2] / prev), math.log(x[j, 3] / prev)
                    o, e = coin * o, coin * e
                    h, l = (h, l) if coin > 0 else (-l, -h)
                else:
                    z = np.random.normal()
                    v = sd
                    if kind == 1:
                        v = sd * math.sqrt(g)
                        g = min(0.02 + 0.08 * g * z * z + 0.90 * g, 25.0)
                    gap = 0.0 if j > d0[d] else (1.0 if np.random.random() < 0.5 else -1.0) * o
                    o = gap
                    e = o + v * z
                    w = abs(np.random.normal()) * v * 0.6
                    h, l = max(o, e) + w * np.random.random(), min(o, e) - w * np.random.random()
                y[j, 0], y[j, 1] = int(round(math.exp(c + o))), int(round(math.exp(c + h)))
                y[j, 2], y[j, 3] = int(round(math.exp(c + l))), int(round(math.exp(c + e)))
                c += e
        lo, hi = np.zeros(nd, dtype=np.int64), np.zeros(nd, dtype=np.int64)
        ph, pl = np.full(nd, np.nan), np.full(nd, np.nan)
        for d in range(nd):
            if d0[d + 1] > d0[d]:
                lo[d], hi[d] = y[d0[d]:d0[d + 1], 2].min(), y[d0[d]:d0[d + 1], 1].max()
                if d and d0[d] - d0[d - 1] >= 300:
                    ph[d], pl[d] = hi[d - 1] / 100.0, lo[d - 1] / 100.0
        for q in range(len(days)):
            f, e, s = _noise_day(P, days[q], y, m, d0, b0, blocks, lo, hi, ph, pl, step, band, ivs[days[q]], True)
            if f == 0:
                e, s = e + slip, s - slip
                out[r, q] = ((s - e) * lot - E.charges(e, s, lot, stt)) / (e * lot)      # share of the premium
    return out


def day_iv(S):
    """Each day's at-the-money implied volatility at 10:15, from real call and put prices of the traded expiry."""
    iv = np.full(len(S.days), np.nan)
    for d in np.flatnonzero(S.has):
        bl = S.blocks[S.b0[d]:S.b0[d + 1]]
        ok = bl[(bl[:, 2] >= 1)]
        rows = np.arange(S.d0[d], S.d0[d + 1])
        if not len(ok) or len(rows) < 100:
            continue
        q = ok[ok[:, 2].argmin()]
        s = S.x[rows[60], 3] / 100
        k = round(s / S.step) * S.step
        c = q[5] + 2 * ((k - q[3]) // S.step)
        t = (q[2] * 1440 + 930 - S.m[rows[60]]) / 525600
        v = [E.implied(S.p[c + z, S.m[rows[60]] - 555, 3] / 100, s, float(k), t, z == 0) for z in (0, 1)]
        if np.isfinite(v).any():
            iv[d] = np.nanmean(v)
    last = np.nanmedian(iv)
    for d in range(len(iv)):
        last = iv[d] = iv[d] if np.isfinite(iv[d]) else last
    return iv


def noise(S, runs=300):
    days = np.flatnonzero(S.has)
    t = E.trades(S)
    iv = day_iv(S)
    real = dict(mean=float(t["ret"].mean()), pf=E.pf(t["ret"]))
    out = {"real_mean_pct_of_premium": round(real["mean"] * 100, 2), "real_pf": round(real["pf"], 3), "runs": runs, "median_iv": round(float(np.median(iv)), 4)}
    for kind, name in enumerate(["random walk", "GARCH", "real minutes, random signs", "real 15-minute pieces, random signs"]):
        R = _noise(E.cfg(), days, kind, runs, 1000 * kind + 1, S.x, S.m, S.d0, S.b0, S.blocks, S.step, S.band, iv, E.SLIP, float(S.lot), E.STT)
        n = (R != 0).sum(1)
        mean = R.sum(1) / n
        pf = np.array([E.pf(r[r != 0]) for r in R])
        out[name] = dict(trades=int(np.median(n)), mean_pct=round(float(mean.mean()) * 100, 2), p5_p95_pct=[round(float(v) * 100, 2) for v in np.percentile(mean, [5, 95])],
                         pf=round(float(np.median(pf)), 3), pf_p95=round(float(np.percentile(pf, 95)), 3), runs_in_profit=round(float((mean > 0).mean()), 3),
                         share_beating_real=round(float((mean >= real["mean"]).mean()), 4), share_beating_real_pf=round(float((pf >= real["pf"]).mean()), 4))
    return out


def search(S, runs=16, tries=150):
    """How good the best of `tries` settings looks on prices with no trend in them at all, and what the live search found."""
    days = np.flatnonzero(S.has)
    iv, U = day_iv(S), universe(tries, seed=77)
    best = np.zeros((runs, 2))
    A = np.stack([_noise(P, days, 1, runs, 9000, S.x, S.m, S.d0, S.b0, S.blocks, S.step, S.band, iv, E.SLIP, float(S.lot), E.STT) for P in U], 1)
    for r in range(runs):
        half = len(days) // 2
        sh = [E.sharpe(v) if (v != 0).sum() > FEW else -9 for v in A[r]]
        first = [E.sharpe(v[:half]) if (v != 0).sum() > FEW else -9 for v in A[r]]
        best[r] = max(sh), E.sharpe(A[r][int(np.argmax(first))][half:])
    t = E.trades(S)
    d = np.zeros(len(days))
    d[np.searchsorted(days, t["day"])] = t["ret"]
    return dict(runs=runs, tries=tries, best_sharpe_median=round(float(np.median(best[:, 0])), 2), best_sharpe_max=round(float(best[:, 0].max()), 2),
                then_out_of_sample_median=round(float(np.median(best[:, 1])), 2), live_sharpe_same_measure=round(E.sharpe(d), 2))


def boot(S, B=20000):
    t = E.trades(S)
    out = {}
    for name, k in (("all", np.ones(len(t["net"]), bool)), ("tuned", ~t["unseen"]), ("unseen", t["unseen"])):
        n, r = t["net"][k], t["ret"][k]
        C = boot_counts(len(n), B, 10, 8)
        m = C @ r / len(r)
        g, l = C @ np.maximum(n, 0), C @ np.maximum(-n, 0)
        w = np.sort(n)[::-1]
        out[name] = dict(trades=len(n), mean_pct=round(float(r.mean()) * 100, 2), ci95_pct=[round(float(v) * 100, 2) for v in np.percentile(m, [2.5, 97.5])],
                         pf=round(E.pf(n), 3), pf_ci95=[round(float(v), 2) for v in np.percentile(g / l, [2.5, 97.5])], p_loss=round(float((C @ n <= 0).mean()), 4),
                         t=round(float(n.mean() / n.std() * len(n)**.5), 2), win=round(float((n > 0).mean()), 3),
                         top20_share=round(float(w[:20].sum() / n.sum()), 2), without_top=[int(np.argmax(n.sum() - np.cumsum(w) < 0)) + 1 if n.sum() > 0 else 0, len(n)])
    return out


def ablate(S, runs=2000):
    days = np.flatnonzero(S.has)
    un = S.unseen[days]
    base = E.many(S, E.cfg(), days)[0]
    off = {"live": {}, "no stop": dict(STOP=.99), "no break-even and trail": dict(BE=99, RUN_AT=99), "no runner lock": dict(RUN_AT=99), "no late take-profit": dict(LTP_LV=99),
           "no reverse-breakout exit": dict(RB_R=-1), "no failed-breakout exit": dict(SIG_K=-1), "no previous-day exit": dict(PD_K=-1),
           "no index exits at all": dict(RB_R=-1, SIG_K=-1, PD_K=-1), "no exits, hold to 15:09": E.OFF, "stop only": {**E.OFF, "STOP": .30},
           "no start time (09:16)": dict(START=556), "no cut-off (15:00)": dict(CUT=900), "any expiry 0-8 days": dict(DMIN=0, DMAX=8), "at the money": dict(ITM=0), "no premium cap": dict(PMAX=1e9)}
    if E.TREND:
        off |= {"any size of move: the day's side at 11:45": dict(TK=.001), "from 09:31": dict(START=570), "the breakout entry (v24)": dict(TK=0, START=614)}
    D = E.many(S, np.array([E.cfg(**v) for v in off.values()]), days)
    out = {"parts": {n: dict(profit=round(float(D[i].sum() / base.sum()), 3), pf=round(E.pf(D[i]), 3), pf_tuned=round(E.pf(D[i][~un]), 3), pf_unseen=round(E.pf(D[i][un]), 3), trades=int((D[i] != 0).sum()))
                     for i, n in enumerate(off)}}
    r = E.run(S)
    tr = np.flatnonzero(r["fail"] == 0)
    dd = r["day"][tr]
    i0, sd = r["i"][tr], r["side"][tr]
    mm = S.m[i0]
    rng = np.random.default_rng(2)
    F = np.empty((runs, len(dd)), dtype=np.int64)
    for q in range(runs):                             # the real signals' own clock times, dealt to other days
        want = rng.permutation(mm)
        for g, d in enumerate(dd):
            F[q, g] = min(S.d0[d + 1] - 20, max(S.d0[d], S.d0[d] + want[g] - S.m[S.d0[d]]))
    coin = rng.choice([-1, 1], size=(runs, len(dd)))
    same = np.tile(i0, (runs, 1))
    shuffled = np.array([rng.permutation(sd) for _ in range(runs)])
    un2 = S.unseen[dd]
    noix = E.cfg(RB_R=-1, SIG_K=-1, PD_K=-1)          # these exits read the breakout level, which a random entry does not have
    out["random"] = {}
    for lab_, P in (("all exits", E.cfg()), ("without the index exits", noix)):
        real = E.forced(S, i0[None, :], sd[None, :], P, dd)[0]
        for name, f, s in (("same minute, random side", same, coin), ("same minute, sides shuffled between days", same, shuffled), ("random minute, random side", F, coin)):
            Z = E.forced(S, f, s, P, dd)
            for part, w in (("", np.ones(len(dd), bool)), (", tuned", ~un2), (", unseen", un2)):
                R, x = Z[:, w].sum(1), real[w].sum()
                out["random"][f"{name}, {lab_}{part}"] = dict(real_beats=round(float((R < x).mean()), 4), random_in_profit=round(float((R > 0).mean()), 3), random_mean_vs_real=round(float(R.mean() / real.sum()), 3))
        opp = E.forced(S, i0[None, :], -sd[None, :], P, dd)[0]
        out["random"][f"opposite side, {lab_}"] = dict(pf=round(E.pf(opp), 3))
    return out


if __name__ == "__main__":
    S_ = E.Store(sys.argv[1])
    res = {"overfit": overfit, "sens": sens, "noise": noise, "search": search, "boot": boot, "ablate": ablate}[sys.argv[3]](S_)
    json.dump(res, open(sys.argv[2], "w"), indent=1)
    print(json.dumps(res, indent=1))
