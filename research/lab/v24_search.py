"""v24 search: a very large search over ten exit families around the v22 prospect final (v24_fact.families(): the
ladder - hard stop, break-even, trail, runner, IV-scaled and clock widths -, the rupee floor, a touch trail, the late
take-profit, REVBRK, SIGBRK, PDH, IV_GAIN, a time stop and a first-passage exit; about 4 x 10^19 combinations), with
the selection rules fixed before any result was seen:

  objective   on the TRAINING trades only: the highest Sharpe among combinations whose training net, profit factor
              and worst drawdown (per lot) are all at least the base's ("all four at once"); objective "net" swaps
              Sharpe and net.
  search      random combinations (half uniform over the space, half a cloud around the base), then coordinate
              descent (each family's every setting, the others fixed) and pairwise descent over the small families
              from the best distinct starting points, until no move improves the objective.
  base        the v22 prospect final with the late take-profit as the live program runs it (a resting limit).
  folds       main: train P1 (before 2024-03-22), test P2, one look. Walk-forward: the whole search re-run on the
              trades before each test year (2023, 2024, 2025, 2026 to May), tested on that year only.

    MERIDIAN_LAB_DATA=... python -I v24_search.py OUT.json [n_random] [objective]

Output: JSON (picks as parameter dicts, training and test metrics, evaluation counts) and the candidate sets used by
v24_stats.py (PBO, reality check, deflated Sharpe). Rupee results stay out of the repository (OUT in the scratchpad).
"""
from __future__ import annotations

import json
import os
import sys
import time
import zlib

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import v23  # noqa: E402
import v24_engine as E  # noqa: E402
import v24_fact as F  # noqa: E402

FOLDS = [("main", None, E.P1_END, E.P1_END, None),
         ("wf2023", None, "2023-01-01", "2023-01-01", "2024-01-01"),
         ("wf2024", None, "2024-01-01", "2024-01-01", "2025-01-01"),
         ("wf2025", None, "2025-01-01", "2025-01-01", "2026-01-01"),
         ("wf2026", None, "2026-01-01", "2026-01-01", None)]


def scorer(b, objective):
    def score(M):
        if objective == "net":
            ok = (M[:, 2] >= b[2]) & (M[:, 1] >= b[1]) & (M[:, 4] >= b[4])
            return np.where(ok, M[:, 0], -np.inf)
        ok = (M[:, 0] >= b[0]) & (M[:, 1] >= b[1]) & (M[:, 4] >= b[4])
        return np.where(ok, M[:, 2], -np.inf)
    return score


def search(T, n_random, seed=0, chunk=2_000_000, topk=400, n_seeds=24, objective="sharpe", log=print):
    rng = np.random.default_rng(seed)
    base = T.base()
    b = T.fast(base)[0]
    score = scorer(b, objective)
    evals = 0
    top_c = base[None, :].copy()
    top_s = score(T.fast(top_c))
    sample = None
    t0 = time.time()
    for a in range(0, n_random, chunk):
        n = min(chunk, n_random - a)
        C = T.random(n, rng)
        h = n // 2
        C[h:] = T.random(n - h, rng, keep_base=0.6, base=base)
        M = T.fast(C)
        evals += n
        s = score(M)
        if sample is None:
            sample = (C[:20000].copy(), M[:20000].copy())
        k = min(topk, n)
        j = np.argpartition(-s, k - 1)[:k]
        top_c = np.vstack([top_c, C[j]])
        top_s = np.concatenate([top_s, s[j]])
        _, u = np.unique(top_c, axis=0, return_index=True)
        top_c, top_s = top_c[u], top_s[u]
        o = np.argsort(-top_s)[:topk]
        top_c, top_s = top_c[o], top_s[o]
        if (a // chunk) % 10 == 0:
            log(f"    random {a + n:,}/{n_random:,}  best {top_s[0]:.4f}  {time.time() - t0:.0f}s")
    # descent from the best distinct starting points (and the base)
    small = [j for j, nm in enumerate(T.names) if nm != "ladder"]
    finals = []
    starts = [base] + [c for c in top_c[:n_seeds] if np.isfinite(score(T.fast(c))[0])]
    for st in starts:
        cur = st.copy()
        cs = score(T.fast(cur))[0]
        while True:
            moved = False
            for f in rng.permutation(T.nf):
                nm = T.names[f]
                cand = np.tile(cur, (T.size[nm], 1))
                cand[:, f] = T.start[nm] + np.arange(T.size[nm])
                s = score(T.fast(cand))
                evals += len(cand)
                j = int(np.argmax(s))
                if s[j] > cs + 1e-12:
                    cur, cs, moved = cand[j].copy(), s[j], True
            for x in range(len(small)):
                for y in range(x + 1, len(small)):
                    fx, fy = small[x], small[y]
                    nx, ny = T.names[fx], T.names[fy]
                    gx, gy = np.meshgrid(np.arange(T.size[nx]), np.arange(T.size[ny]), indexing="ij")
                    cand = np.tile(cur, (gx.size, 1))
                    cand[:, fx] = T.start[nx] + gx.ravel()
                    cand[:, fy] = T.start[ny] + gy.ravel()
                    s = score(T.fast(cand))
                    evals += len(cand)
                    j = int(np.argmax(s))
                    if s[j] > cs + 1e-12:
                        cur, cs, moved = cand[j].copy(), s[j], True
            if not moved:
                break
        finals.append((cs, cur))
    finals.sort(key=lambda x: -x[0])
    best = finals[0][1] if np.isfinite(finals[0][0]) else base
    log(f"    descent done: best {finals[0][0]:.4f} (base {score(T.fast(base))[0]:.4f}), {evals:,} evaluations, "
        f"{time.time() - t0:.0f}s")
    return dict(best=best, finals=finals, top=top_c, evals=evals, sample=sample, base_train=b)


def summary(T, c):
    M = T.evaluate(c)[0]
    return {m: float(v) for m, v in zip(F.MET, M)}


def main():
    out = sys.argv[1]
    n_random = int(float(sys.argv[2])) if len(sys.argv) > 2 else 100_000_000
    objective = sys.argv[3] if len(sys.argv) > 3 else "sharpe"
    folds = sys.argv[4].split(",") if len(sys.argv) > 4 else [f[0] for f in FOLDS]
    D = E.pack(v23.trades())
    T = F.Tables(D, verbose=False, cache=os.environ.get("V24_CACHE"))
    print(f"space {T.space:.3g} combinations; families {T.size}", flush=True)
    res = {"space": T.space, "objective": objective, "n_random": n_random, "folds": {}}
    keep = {}
    for name, a, b, c, d in FOLDS:
        if name not in folds:
            continue
        T.set_scope(a, b, c, d)
        print(f"fold {name}: train [{a}, {b}) {T.s1:.0f} sessions, test [{c}, {d}) {T.s2:.0f} sessions", flush=True)
        r = search(T, n_random, seed=zlib.crc32(name.encode()), objective=objective,
                   log=lambda m: print(m, flush=True))
        base = T.base()
        res["folds"][name] = dict(
            pick=T.params(r["best"]), pick_rows=[int(x) for x in r["best"]], evals=r["evals"],
            pick_metrics=summary(T, r["best"]), base_metrics=summary(T, base),
            finals=[(float(s), [int(x) for x in cc]) for s, cc in r["finals"]])
        keep[name] = r
        pm, bm = res["folds"][name]["pick_metrics"], res["folds"][name]["base_metrics"]
        print(f"  pick  train net {pm['tr_net']:,.0f} PF {pm['tr_pf']:.3f} Sh {pm['tr_sharpe']:.3f} DD {pm['tr_dd']:,.0f}"
              f" | test net {pm['te_net']:,.0f} PF {pm['te_pf']:.3f} Sh {pm['te_sharpe']:.3f} DD {pm['te_dd']:,.0f}", flush=True)
        print(f"  base  train net {bm['tr_net']:,.0f} PF {bm['tr_pf']:.3f} Sh {bm['tr_sharpe']:.3f} DD {bm['tr_dd']:,.0f}"
              f" | test net {bm['te_net']:,.0f} PF {bm['te_pf']:.3f} Sh {bm['te_sharpe']:.3f} DD {bm['te_dd']:,.0f}", flush=True)
        print("  pick: " + T.describe(r["best"]), flush=True)
        json.dump(res, open(out, "w"), indent=1, default=float)
        np.savez_compressed(out.replace(".json", f"_{name}.npz"), top=r["top"], sample_c=r["sample"][0],
                            sample_m=r["sample"][1], finals=np.array([cc for _, cc in r["finals"]]))
    total = sum(v["evals"] for v in res["folds"].values())
    res["total_evals"] = total
    json.dump(res, open(out, "w"), indent=1, default=float)
    print(f"total evaluations {total:,}", flush=True)


if __name__ == "__main__":
    main()
