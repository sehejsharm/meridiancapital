import sys, time; sys.path.insert(0, "/lab/val"); t0 = time.time()
from entry import *
N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-05-27", stocks=True)
O = [Ctx(VAL + "/store_all", s, None, "2026-05-27", stocks=True) for s in ("SENSEX", "BANKNIFTY")]
half = N.date[N.days] < SPLIT; hasstk = N.sd[N.days] >= 0
z = np.load(VAL + "/stk.npz"); tv = np.nansum(z["C"] * z["V"], axis=0).cumsum(1); good = np.flatnonzero(np.isfinite(z["C"][:, :, 374]).sum(0) >= 30)
def busy(k):
    ref = np.full_like(tv, np.nan)
    for j, i in enumerate(good):
        if j >= k: ref[i] = tv[good[j - k:j]].mean(0)
    return tv / ref
BUSY = {k: busy(k) for k in (10, 14, 20)}
def own(C, kind, k=14):
    """NIFTY's own minutes: path length or range since 09:15 over its mean at the same minute in the last k sessions (rows)."""
    nd = len(C.date); j = (C.m - 555).clip(0, 375); g = pd.Series(C.day)
    if kind == "path":
        d = np.abs(np.diff(C.c, prepend=C.c[0])); first = np.r_[True, C.day[1:] != C.day[:-1]]; d[first] = np.abs(C.c[first] - C.o0[first]); a = pd.Series(d).groupby(g).cumsum().to_numpy() / C.o0
    else:
        a = (pd.Series(C.S.x[:, 1].astype(float)).groupby(g).cummax() - pd.Series(C.S.x[:, 2].astype(float)).groupby(g).cummin()).to_numpy() / C.o0
    A = np.full((nd, 376), np.nan); A[C.day, j] = a; A = pd.DataFrame(A.T).ffill().to_numpy().T
    return a / pd.DataFrame(A).shift(1).rolling(k).mean().to_numpy()[C.day, j]
OWN = {(C.sym, kd): own(C, kd) for C in [N] + O for kd in ("path", "range")}
def cond(C, name, x):
    if name[:2] == "B4": k = C.rowstk(BUSY[int(name[3:] or 14)]) >= x
    elif name == "B5": k = OWN[C.sym, "path"] >= x
    elif name == "B6": k = OWN[C.sym, "range"] >= x
    else: return C.cond(name, x)
    return k, k
def full(C, cs=(), **kw): return C.run(*C.entries([cond(C, *c) for c in cs]), **kw)
def fall(n): c = np.cumsum(n); return (np.maximum.accumulate(np.r_[0, c])[1:] - c).max()
L, OL = full(N), [full(C) for C in O]; rng = np.random.default_rng(5)
def show(cs):
    n, p, r = full(N, cs); late = full(N, cs, DIN=2)[0].sum(); bn, bp = L[0].copy(), L[1].copy(); stk = any(c[0][:2] == "B4" for c in cs)
    if stk: bn[~hasstk] = 0; bp[~hasstk] = np.nan
    k = np.isfinite(p); b = bp[np.isfinite(bp)]; tt = t(p); rs = np.mean([t(rng.choice(b, k.sum(), replace=False)) < tt for _ in range(1500)])
    q = []
    for C, o in zip(O, OL):
        u = full(C, cs)[1]; ob = o[1].copy()
        if stk: ob[C.sd[C.days] < 0] = np.nan
        q.append((np.nanmean(u) * 100, np.isfinite(u).sum(), np.nanmean(ob) * 100, t(u)))
    print(f"{' + '.join(f'{a} {b}' for a, b in cs):18s} n {k.sum():3d} mean {100*np.nanmean(p):5.2f}% win {100*(p[k]>0).mean():2.0f}% pf {E.pf(n[k]):.2f} t {tt:5.2f} (v24 {t(bp):.2f}) halves {t(p[half]):5.2f} {t(p[~half]):5.2f} (v24 {t(bp[half]):.2f} {t(bp[~half]):.2f}) profit {100*n.sum()/bn.sum():3.0f}% per worst fall {n.sum()/fall(n):.1f} (v24 {bn.sum()/fall(bn):.1f}) late {late/n.sum():.2f} skips {100*rs:3.0f}% | "
          + "; ".join(f"{C.sym[:4]} {a:+.2f}% of {c} (v24 {d:+.2f}%)" for C, (a, c, d, e) in zip(O, q)), flush=True)
for k in ("B4 10", "B4 14", "B4 20"):
    for x in (.9, 1., 1.1, 1.2): show([(k, x)])
for k in ("B5", "B6"):
    for x in (.9, 1., 1.1, 1.2): show([(k, x)])
for k, x in (("Q1", 12), ("B4 14", 1.), ("B4 14", 1.1), ("B5", 1.), ("B5", 1.1), ("B6", 1.), ("B6", 1.1)):
    show([("Q1", 12)] + ([] if k == "Q1" else [(k, x)]))
print(round(time.time() - t0), "s")
