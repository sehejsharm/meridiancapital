"""Baseline: the failed tests on v24's rules, on the years they were built on (nothing after 27 May 2026 is in this store)."""
import sys, json, time
sys.path.insert(0, "/lab/val/code")
import numpy as np, engine as E, stats as X
S = E.Store("/lab/val/store_old"); days = np.flatnonzero(S.has); days = days[~S.unseen[days]]
part = sys.argv[1]; t0 = time.time()
if part == "over":
    U = X.universe(X.NSET); D = E.many(S, U, days); n = (D != 0).sum(1); k = (n >= 200) | (np.arange(len(U)) == 0); D = D[k].astype(float)
    r = X.reality(D); c = X.cpcv(D[1:]); print("settings", len(D), "white", r["white_p"], "hansen", r["spa_p"], "live alone", r["live_alone_p"]); print("cpcv paths in profit", c["paths_in_profit"], c["path_sharpe"], "splits", c["splits_in_profit"])
    sr = D.mean(1) / D.std(1); 
    for N in (1, 10, 100, 1000, X.ON_RECORD): print("deflated Sharpe at", N, "tries", round(X.psr(D[0], X.expected_max(sr.var(), N)), 3))
    print("live sharpe", round(E.sharpe(D[0]), 2), "pbo", X.cscv(D[1:])["pbo"])
if part == "sens":
    cont = ["LB", "START", "CUT", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N"]
    for lab, base in (("lab 10:15", {}), ("program 10:14", dict(START=614, CUT=839))):
        L = {**E.LIVE, **base}
        def move(n, f):
            v = L[n]
            if n in ("START", "CUT"): return 555 + round((v - 555) * f)
            return max(1, round(v * f)) if n in ("LB", "WT", "LTP_MIN", "PD_N") else v * f
        g = np.random.default_rng(3); rows = [E.cfg(**L), E.cfg(**{**L, "DIN": 1}), E.cfg(**{**L, "DIN": 2})]
        J = [E.cfg(**{**L, **{n: move(n, 1 + g.uniform(-.2, .2)) for n in cont}}) for _ in range(2000)]
        st = [E.cfg(**{**L, "START": L["START"] + s}) for s in (-12, -10, -5, -2, -1, 1, 2, 5, 10, 12)]
        T = E.many(S, np.array(rows + st + J), days).sum(1); j = T[13:] / T[0]
        print(lab, "next open", round(T[1] / T[0], 2), "one minute late", round(T[2] / T[0], 2), "start moved", np.round(T[3:13] / T[0], 2), "joint keep half", round((j >= .5).mean(), 3), "better", round((j > 1).mean(), 3), "median", round(np.median(j), 2))
print(round(time.time() - t0), "s")
