"""v24 robust searches: the same space, objective and folds as v24_search, with two selection rules that resist
overfitting (fixed before any result was seen):

  sparse  exhaustive over every combination that changes at most two families from the base (all 1-family changes,
          all 2-family changes: about 2.7 x 10^8 combinations) and every 3-family change among the nine small
          families (all but the ladder); the best of each size k = 1, 2, 3 on the training trades, each tested.
  bag     bootstrap-aggregated selection: the objective is the mean training Sharpe over 16 month-block bootstrap
          resamples of the training trades (subject to the full training net, PF and drawdown constraints), searched
          with random combinations and coordinate descent as v24_search.

    MERIDIAN_LAB_DATA=... V24_CACHE=... python -I v24_robust.py OUT.json sparse|bag [folds]
"""
from __future__ import annotations

import json
import math
import os
import sys
import time
import zlib

import numpy as np
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import v23  # noqa: E402
import v24_engine as E  # noqa: E402
import v24_fact as F  # noqa: E402
import v24_search as S  # noqa: E402


def best_of(T, gen, score, log, label):
    """Evaluate the batches `gen` yields; return (best score, best combination, evaluations)."""
    bs, bc, n = -np.inf, None, 0
    t0 = time.time()
    for C in gen:
        s = score(T.fast(C))
        n += len(C)
        j = int(np.argmax(s))
        if s[j] > bs:
            bs, bc = s[j], C[j].copy()
    log(f"    {label}: {n:,} combinations, best {bs:.4f}, {time.time() - t0:.0f}s")
    return bs, bc, n


def sparse(T, score, log):
    base = T.base()
    names = T.names
    lad = names.index("ladder")
    small = [j for j in range(T.nf) if j != lad]
    rows = {j: T.start[names[j]] + np.arange(T.size[names[j]]) for j in range(T.nf)}

    def k1():
        for j in range(T.nf):
            C = np.tile(base, (len(rows[j]), 1))
            C[:, j] = rows[j]
            yield C

    def k2():
        for f in small:
            for r in rows[f]:
                C = np.tile(base, (len(rows[lad]), 1))
                C[:, lad] = rows[lad]
                C[:, f] = r
                yield C
        for x in range(len(small)):
            for y in range(x + 1, len(small)):
                f, g = small[x], small[y]
                a, b = np.meshgrid(rows[f], rows[g], indexing="ij")
                C = np.tile(base, (a.size, 1))
                C[:, f], C[:, g] = a.ravel(), b.ravel()
                yield C

    def k3():
        for x in range(len(small)):
            for y in range(x + 1, len(small)):
                for z in range(y + 1, len(small)):
                    f, g, h = small[x], small[y], small[z]
                    a, b, c = np.meshgrid(rows[f], rows[g], rows[h], indexing="ij")
                    for s0 in range(0, a.size, 2_000_000):
                        C = np.tile(base, (min(2_000_000, a.size - s0), 1))
                        C[:, f] = a.ravel()[s0:s0 + len(C)]
                        C[:, g] = b.ravel()[s0:s0 + len(C)]
                        C[:, h] = c.ravel()[s0:s0 + len(C)]
                        yield C

    out = {}
    total = 0
    for k, gen in ((1, k1), (2, k2), (3, k3)):
        s, c, n = best_of(T, gen(), score, log, f"k={k}")
        total += n
        out[k] = (s, c if c is not None else base)
    return out, total


@njit(cache=True, parallel=True)
def _eval_bag(C, KN, W, sess):
    """Mean over resamples b of the training Sharpe with trade weights W[b] (sessions sess[b])."""
    nrow, nf = C.shape
    nb, n_tr = W.shape
    out = np.empty(nrow)
    for r in prange(nrow):
        tot = np.zeros(nb)
        sq = np.zeros(nb)
        for i in range(n_tr):
            b = KN[0, i]
            for f in range(nf):
                x = KN[C[r, f], i]
                if x < b:
                    b = x
            v = ((2 ** 31 - 1) - (b & 0xFFFFFFFF) - 2 ** 30) * 0.01
            for k in range(nb):
                w = W[k, i]
                if w != 0.0:
                    tot[k] += w * v
                    sq[k] += w * v * v
        acc = 0.0
        for k in range(nb):
            mu = tot[k] / sess[k]
            var = sq[k] / sess[k] - mu * mu
            acc += mu / math.sqrt(var) * math.sqrt(252.0) if var > 0 else 0.0
        out[r] = acc / nb
    return out


def bag_weights(T, B=16, seed=0):
    """Month-block bootstrap of the training trades: W[b, i] = times trade i is drawn; sessions scale with the
    months drawn."""
    rng = np.random.default_rng(seed)
    d = T.D["d"]
    tr = np.where(T.scope == 1)[0]
    months = sorted({d[i][:7] for i in tr})
    by = {m: [i for i in tr if d[i][:7] == m] for m in months}
    W = np.zeros((B, len(d)))
    sess = np.zeros(B)
    for b in range(B):
        pick = rng.choice(len(months), len(months), replace=True)
        for p in pick:
            for i in by[months[p]]:
                W[b, i] += 1.0
        sess[b] = T.s1 * W[b].sum() / len(tr)
    return W, sess


def bag(T, score_full, n_random, log, seed=0, chunk=1_000_000, n_seeds=12):
    rng = np.random.default_rng(seed)
    if not hasattr(T, "KN"):
        T.KN = F._pack(T.K, T.N)
    W, sess = bag_weights(T, seed=seed)
    base = T.base()

    def score(C):
        ok = np.isfinite(score_full(T.fast(C)))
        s = np.full(len(C), -np.inf)
        if ok.any():
            s[ok] = _eval_bag(np.ascontiguousarray(C[ok]), T.KN, W, sess)
        return s

    evals = 0
    top_c = base[None, :].copy()
    top_s = score(top_c)
    t0 = time.time()
    for a in range(0, n_random, chunk):
        n = min(chunk, n_random - a)
        C = T.random(n, rng)
        C[n // 2:] = T.random(n - n // 2, rng, keep_base=0.6, base=base)
        s = score(C)
        evals += n
        j = np.argpartition(-s, 199)[:200]
        top_c = np.vstack([top_c, C[j]])
        top_s = np.concatenate([top_s, s[j]])
        o = np.argsort(-top_s)[:200]
        top_c, top_s = top_c[o], top_s[o]
    log(f"    bag random {evals:,}: best {top_s[0]:.4f}  {time.time() - t0:.0f}s")
    finals = []
    for st in [base] + list(top_c[:n_seeds]):
        cur = st.copy()
        cs = score(cur[None, :])[0]
        while True:
            moved = False
            for f in rng.permutation(T.nf):
                nm = T.names[f]
                cand = np.tile(cur, (T.size[nm], 1))
                cand[:, f] = T.start[nm] + np.arange(T.size[nm])
                s = score(cand)
                evals += len(cand)
                j = int(np.argmax(s))
                if s[j] > cs + 1e-12:
                    cur, cs, moved = cand[j].copy(), s[j], True
            if not moved:
                break
        finals.append((cs, cur))
    finals.sort(key=lambda x: -x[0])
    log(f"    bag descent: best {finals[0][0]:.4f} (base {score(base[None, :])[0]:.4f}), {evals:,} evaluations, "
        f"{time.time() - t0:.0f}s")
    return finals[0][1], evals


def main():
    out, mode = sys.argv[1], sys.argv[2]
    folds = sys.argv[3].split(",") if len(sys.argv) > 3 else [f[0] for f in S.FOLDS]
    D = E.pack(v23.trades())
    T = F.Tables(D, verbose=False, cache=os.environ.get("V24_CACHE"))
    res = {"mode": mode, "folds": {}}
    log = lambda m: print(m, flush=True)  # noqa: E731
    for name, a, b, c, d in S.FOLDS:
        if name not in folds:
            continue
        T.set_scope(a, b, c, d)
        bm = T.fast(T.base())[0]
        score = S.scorer(bm, "sharpe")
        print(f"fold {name} ({mode})", flush=True)
        picks = {}
        if mode == "sparse":
            got, n = sparse(T, score, log)
            for k, (s, cc) in got.items():
                picks[f"k{k}"] = cc
        else:
            cc, n = bag(T, score, int(float(os.environ.get("V24_BAG_N", "20000000"))), log,
                        seed=zlib.crc32(name.encode()))
            picks["bag"] = cc
        res["folds"][name] = {"evals": n, "base_metrics": S.summary(T, T.base()), "picks": {}}
        for k, cc in picks.items():
            pm = S.summary(T, cc)
            res["folds"][name]["picks"][k] = dict(rows=[int(x) for x in cc], params=T.params(cc), metrics=pm,
                                                  desc=T.describe(cc))
            print(f"  {k}: train Sh {pm['tr_sharpe']:.3f} net {pm['tr_net']:,.0f} | test net {pm['te_net']:,.0f} "
                  f"PF {pm['te_pf']:.3f} Sh {pm['te_sharpe']:.3f} DD {pm['te_dd']:,.0f}", flush=True)
            print("     " + T.describe(cc), flush=True)
        bmm = res["folds"][name]["base_metrics"]
        print(f"  base: train Sh {bmm['tr_sharpe']:.3f} net {bmm['tr_net']:,.0f} | test net {bmm['te_net']:,.0f} "
              f"PF {bmm['te_pf']:.3f} Sh {bmm['te_sharpe']:.3f} DD {bmm['te_dd']:,.0f}", flush=True)
        json.dump(res, open(out, "w"), indent=1, default=float)
    res["total_evals"] = sum(v["evals"] for v in res["folds"].values())
    json.dump(res, open(out, "w"), indent=1, default=float)
    print(f"total evaluations {res['total_evals']:,}", flush=True)


if __name__ == "__main__":
    main()
