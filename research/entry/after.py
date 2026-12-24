"""The failed tests again: v24, and v24 without new trades after an evening with India VIX at 12 or lower. Same code, same marks."""
import sys, time; sys.path.insert(0, "/lab/val")
from entry import *
import stats as X
t0 = time.time(); part = sys.argv[1]; REAL = dict(START=614, CUT=839)
def load(store):
    S = E.Store(VAL + "/" + store); days = np.flatnonzero(S.has); C = Ctx.__new__(Ctx); C.date = S.days.astype(str); v = Ctx.evening(C)[0][days]; return S, days, v
if part == "over":
    S, days, v = load("store_old"); k = ~S.unseen[days]; days, v = days[k], v[k]
    U = X.universe(X.NSET); U[0] = E.cfg(**REAL); D = E.many(S, U, days).astype(np.float32); LV = (0, 11, 12, 13, 14)
    n = (D != 0).sum(1); D = D[(n >= 200) | (np.arange(len(U)) == 0)]; live = {"v24": D[0], "with VIX 12": np.where(v > 12, D[0], 0)}
    sets = {"v24": np.vstack([live["v24"], D[1:]]), "with VIX 12, every setting tried with and without VIX levels 11-14": np.vstack([live["with VIX 12"]] + [np.where(v > a, D[1:], 0) for a in LV] + [np.where(v > a, D[0], 0) for a in LV])}
    for nm, Q in sets.items():
        r = X.reality(Q); c = X.cpcv(Q[1:]); d = Q[0].astype(float); sr = Q.mean(1) / Q.std(1); N = X.ON_RECORD + (0 if nm == "v24" else 34 + 24 + 1364 + 9)
        print(f"{nm}: {len(Q)} settings | White {r['white_p']:.3f} Hansen {r['spa_p']:.3f} | cross-validation paths in profit {c['paths_in_profit']:.3f} of {c['paths']}, worst Sharpe {c['path_sharpe'][0]}, splits in profit {c['splits_in_profit']:.2f} | deflated Sharpe at {N} tries {X.psr(d, X.expected_max(sr.var(), N)):.3f}, at 1000 {X.psr(d, X.expected_max(sr.var(), 1000)):.2f}, at 10 {X.psr(d, X.expected_max(sr.var(), 10)):.2f} | Sharpe {E.sharpe(d):.2f} | overfit {X.cscv(Q[1:] if len(Q) < 9000 else Q[1::5])['pbo']:.2f}", flush=True)
if part == "sens":
    cont = ["LB", "START", "CUT", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N"]; L = {**E.LIVE, **REAL}
    def move(n, f):
        a = L[n]; return 555 + round((a - 555) * f) if n in ("START", "CUT") else max(1, round(a * f)) if n in ("LB", "WT", "LTP_MIN", "PD_N") else a * f
    g = np.random.default_rng(3); J = [E.cfg(**{**L, **{n: move(n, 1 + g.uniform(-.2, .2)) for n in cont}}) for _ in range(2000)]; lv = 12 * (1 + g.uniform(-.2, .2, 2000))
    G = [E.cfg(**L), E.cfg(**{**L, "DIN": 1}), E.cfg(**{**L, "DIN": 2})] + [E.cfg(**{**L, "START": L["START"] + s}) for s in (-10, -5, 5, 10)]
    for store in ("store_old", "store_all"):
        S, days, v = load(store); D = E.many(S, np.array(G + J), days).astype(float); q = v > 12; un = S.unseen[days]
        for nm, M, JJ in (("v24", D, D[7:]), ("with VIX 12", D * q, D[7:] * (v[None] > lv[:, None]))):
            T = M.sum(1); j = JJ.sum(1) / T[0]
            print(f"{'tuned years' if store == 'store_old' else 'all 881 trades'} | {nm}: trades {(M[0]!=0).sum()}, profit {100*T[0]/D[0].sum():.0f}% of v24 | next open keeps {T[1]/T[0]:.2f}, a minute late {T[2]/T[0]:.2f} | start -10 -5 +5 +10: {np.round(T[3:7]/T[0], 2)} | all settings moved: {100*(j>=.5).mean():.0f}% keep half, middle {np.median(j):.2f}, {100*(j>0).mean():.0f}% still earn", flush=True)
print(round(time.time() - t0), "s")
