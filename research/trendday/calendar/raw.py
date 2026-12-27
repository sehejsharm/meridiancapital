"""v25's frozen rule on every open and judged day, raw prices kept (no slippage), so that any slippage can be charged afterwards."""
import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
import time
t0 = time.time()
def raw(T, days, tag, sym, **kw):
    F, W = T.entry(q=Q, t0=T0, days=days); n, p, r = T.run(F, W, days=days, **{**V, **kw}); ok = np.isfinite(p)
    # how much of the contract traded in the minutes around the buy, and the range of the minute of the buy
    c, m = r["c"][ok], T.S.m[F[ok]] - 555; vol = np.array([T.S.v[a, b + 1] if b + 1 < T.S.v.shape[1] else -1 for a, b in zip(c, m)], float); nx = np.array([T.S.p[a, b + 1] for a, b in zip(c, m)]) / 100.0
    return pd.DataFrame(dict(set=tag, sym=sym, lot=T.S.lot, slip=T.C.slip, date=T.C.date[days][ok].astype(str), side=W[ok], why=r["why"][ok], entry=r["entry"][ok], exit=r["exit"][ok], min=T.S.m[F[ok]], xmin=T.S.m[r["xi"][ok]], dte=r["dte"][ok], vol=vol, o1=nx[:, 0], h1=nx[:, 1], l1=nx[:, 2], c1=nx[:, 3]))
out = []
for k, v in MK.items():
    T = TrendH(*v); out.append(raw(T, T.days, k, v[1]).assign(where="open")); out.append(raw(T, T.days, k, v[1], WORST=0).assign(where="open_worst")); del T
print("open", round(time.time() - t0), "s")
for s, T, d in sets():
    sym = T.C.sym if hasattr(T.C, "sym") else T.S.sym; out.append(raw(T, d, s, sym).assign(where="unseen")); out.append(raw(T, d, s, sym, WORST=0).assign(where="unseen_worst"))
a = pd.concat(out, ignore_index=True); a.to_pickle("/lab/v26/raw.pkl"); print(a.groupby(["where", "sym"]).size().to_string(), round(time.time() - t0), "s")
