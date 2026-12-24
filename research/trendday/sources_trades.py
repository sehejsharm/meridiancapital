"""v25's trades of 2020 on two separate price sources: the monthly archive and the Kaggle set, on the days both have a contract 2 to 6 days from expiry with the same expiry."""
import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
O, K = TrendH("store_1720", "NIFTY"), TrendH("store_kg", "NIFTY")
def rows(T):
    d = T.days[(T.C.date[T.days].astype(str) >= "2020-01-01") & (T.C.date[T.days].astype(str) < "2020-12-29")]; F, W = T.entry(q=Q, t0=T0, days=d); n, p, r = T.run(F, W, days=d, **V); out = {}
    for g, x in enumerate(d):
        if W[g] and np.isfinite(p[g]):
            i = int(r["c"][g]); b = [q for q in T.S.blocks if q[0] == x and q[5] <= i < q[5] + 2 * q[4]]; out[str(T.C.date[x])] = (int(b[0][3] + (i - b[0][5]) // 2 * 50) if b else None, int(b[0][2]) if b else None, int(W[g]), int(T.S.m[F[g]]), round(float(r["entry"][g]), 2), round(float(r["exit"][g]), 2), E.WHY[r["why"][g]] if r["why"][g] < len(E.WHY) else "BACK", p[g])
    return out
a, b = rows(O), rows(K); both = sorted(set(a) & set(b)); same = [d for d in both if a[d][:2] == b[d][:2]]
print("trades in the archive", len(a), "| in the Kaggle set", len(b), "| on the same day", len(both), "| of the same contract", len(same), "| same minute and side", sum(a[d][2:4] == b[d][2:4] for d in same), "| same exit", sum(a[d][6] == b[d][6] for d in same))
if same: g = np.array([100 * (b[d][7] - a[d][7]) for d in same]); print("average", round(100 * np.mean([a[d][7] for d in same]), 2), round(100 * np.mean([b[d][7] for d in same]), 2), "| largest difference in one trade", round(np.abs(g).max(), 2), "points")
for d in same: print(d, a[d][:7], b[d][4:7])
