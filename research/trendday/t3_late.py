"""The frozen rule under stress. O: open days it was chosen on; U: the days it was judged on. part: a costs and fills, b settings moved, c sides and luck, d years"""
import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
part = "x"; Us = sets(); Os = [(k, TrendH(*v), None) for k, v in MK.items()]; Os = [(k, T, T.days) for k, T, _ in Os]
def pool(S, q=Q, t0=T0, t1=839, slipx=1.0, flip=False, look=None, **kw):
    out = []
    for s, T, d in S:
        F, W = T.entry(q=q, t0=t0, t1=t1, days=d); W = -W if flip else W; n, p, r = T.run(F, W, days=d, slip=T.C.slip * slipx, **{**V, **kw}); ok = np.isfinite(p); out.append(pd.DataFrame(dict(set=s, date=T.C.date[d][ok], p=p[ok], n=n[ok], side=W[ok], why=r["why"][ok], sym=T.C.sym)))
    return pd.concat(out, ignore_index=True)
def two(tag, **kw):
    o = [stat(x.p.values, x.n.values, x.date.values.astype(str)) for x in (pool(Os, **kw), pool(Us, **kw))]; print(f"{tag:46s}" + "   ".join(f"{nm} n {s['n']:4d} {s['avg']:+5.2f}% t {s['t']:5.2f} pf {s['pf']:.2f} chance {s['chance']:5.1%}" for nm, s in zip(("open", "unseen"), o)), flush=True); return o
print("the program started, or able to buy, only from this minute on (shown, not a choice)")
for m in (704, 734, 749, 764, 779, 794, 809, 824): two(f"from {(m+1)//60}:{(m+1)%60:02d}", t0=m)
def later(S, lo, hi):
    """trades bought at minute k when the first touch was at least lo and less than hi minutes earlier and the size is still there"""
    out = []
    for s, T, d in S:
        F0, W0 = T.entry(q=Q, t0=T0, t1=839, days=d)
        for back in (15, 30, 60):
            if not lo <= back < hi: continue
            m = T.S.m; C = T.C; F = F0.copy(); W = W0.copy()
            for i in range(len(d)):
                if not W0[i]: continue
                j = F0[i] + back
                if j < len(m) and C.day[j] == d[i] and m[j] < 839 and W0[i] * T.z[j] >= Q: F[i] = j
                else: W[i] = 0
            n, p, r = T.run(F, W, days=d, **V); ok = np.isfinite(p); out.append(pd.DataFrame(dict(set=s, date=T.C.date[d][ok], p=p[ok], n=n[ok], side=W[ok], why=r["why"][ok], sym=T.C.sym)))
    return pd.concat(out, ignore_index=True)
for b in (15, 30, 60):
    o = [stat(x.p.values, x.n.values, x.date.values.astype(str)) for x in (later(Os, b, b + 1), later(Us, b, b + 1))]; print(f"{f'bought {b} minutes after the first touch, size still there':60s}" + "   ".join(f"{nm} n {s['n']:4d} {s['avg']:+5.2f}% t {s['t']:5.2f} pf {s['pf']:.2f} chance {s['chance']:5.1%}" for nm, s in zip(("open", "unseen"), o)), flush=True)
