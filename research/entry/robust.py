"""Can the 'all settings moved' test be passed by a better-centred setting? Tuned years only (737 days), one lot.
For settings drawn from the lab's own ranges that earn at least half of v24's profit: 60 joint moves of up to 20% each."""
import sys, time; sys.path.insert(0, "/lab/val")
from entry import *
import stats as X
t0 = time.time(); S = E.Store(VAL + "/store_old"); days = np.flatnonzero(S.has); days = days[~S.unseen[days]]; n = len(E.cfg())
cont = ["LB", "START", "CUT", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N"]; keys = list(E.LIVE)
ix = {k: i for i, k in enumerate(keys)}; print("layout ok:", all(abs(E.cfg()[ix[k]] - E.LIVE[k]) < 1e-9 for k in cont))
def moved(row, g):
    r = row.copy()
    for k in cont:
        a, f = r[ix[k]], 1 + g.uniform(-.2, .2)
        if k in ("START", "CUT"): r[ix[k]] = 555 + round((a - 555) * f)
        elif k in ("RUN_AT", "LTP_LV") and a > 90 or k in ("RB_R", "SIG_K", "PD_K") and a < 0: continue
        else: r[ix[k]] = max(1, round(a * f)) if k in ("LB", "WT", "LTP_MIN", "PD_N") else a * f
    return r
g = np.random.default_rng(12); live = E.cfg(START=614, CUT=839); U = X.universe(6000); U[0] = live
P = E.many(S, U, days).sum(1).astype(float); n1 = (E.many(S, U, days) != 0).sum(1); pick = np.r_[0, np.flatnonzero((P >= .5 * P[0]) & (n1 >= 200))[0:]]; pick = np.unique(pick)[:400]
print(f"{len(pick)} of 6000 settings earn at least half of v24's profit; none better than v24: {(P > P[0]).sum() == 0} ({(P > P[0]).sum()} better)")
R = np.array([moved(U[i], g) for i in pick for _ in range(60)]); Q = E.many(S, R, days).sum(1).astype(float).reshape(len(pick), 60)
own = P[pick]; keep = (Q >= .5 * own[:, None]).mean(1); mid = Q.mean(1)
print(f"v24: 60 moves, {100*keep[0]:.0f}% keep half, its neighbourhood earns {100*mid[0]/P[0]:.0f}% of v24")
print("settings that pass (90% keep half):", int((keep >= .9).sum()), "| best neighbourhood of all:", f"{100*mid.max()/P[0]:.0f}% of v24, own profit {100*own[mid.argmax()]/P[0]:.0f}%, keeps half {100*keep[mid.argmax()]:.0f}%")
o = np.argsort(-mid)[:8]
for i in o: print("  ", f"own {100*own[i]/P[0]:3.0f}%  neighbourhood {100*mid[i]/P[0]:3.0f}%  keep half {100*keep[i]:3.0f}%", {k: round(float(U[pick[i]][ix[k]]), 2) for k in ("LB", "START", "CUT", "ITM", "DMIN", "DMAX", "STOP", "W0", "W1", "RUN_AT", "LTP_LV", "RB_R", "SIG_K", "PD_K")})
print("passing ones: own profit", np.round(100 * own[keep >= .9] / P[0]).astype(int)[:20], "neighbourhood", np.round(100 * mid[keep >= .9] / P[0]).astype(int)[:20]); print(round(time.time() - t0), "s")
