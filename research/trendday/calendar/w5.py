import sys; sys.path.insert(0, "/lab/v26")
from opn import *
Ts = load(); X = dict(DMIN=0, DMAX=0)
def go(tag, slipx=1.0, **kw):
    o = []
    for k, T in Ts.items():
        F, W = base(k, T); n, p, r = T.run(F, W, days=T.days, slip=T.C.slip * slipx, **{**V, **X, **kw}); ok = np.isfinite(p); o.append(pd.DataFrame(dict(set=k, date=T.C.date[T.days][ok].astype(str), n=n[ok], p=p[ok], why=r["why"][ok], entry=r["entry"][ok], exit=r["exit"][ok], peak=r["peak"][ok], min=T.S.m[F[ok]], xmin=T.S.m[r["xi"][ok]], c=r["c"][ok], side=W[ok])))
    x = pd.concat(o, ignore_index=True); row(tag, x); return x
print("expiry day, that day's contract, v25's rule, open days"); x = go("as v25 (slippage as before)"); go("slippage x 2", 2.0); go("slippage x 3", 3.0); go("slippage x 5", 5.0); go("bought 1 minute late", DIN=1); go("bought 2 minutes late", DIN=2); go("bought 3 minutes late", DIN=3); go("sold 1 minute late", DOUT=1); go("stops at the worst of their minute", WORST=0); go("stops at the worst of 2 minutes", WORST=1)
print("premium at entry, median:", x.groupby("set").entry.median().round(0).to_dict(), "| sells by", x.why.map(dict(enumerate(E.WHY))).value_counts().to_dict(), "| rupees a lot a trade", x.groupby("set").n.mean().round(0).to_dict())
y = np.sort(x.p.values)[::-1]; print("without the best 1, 3, 5, 10:", [f"{100*y[k:].mean():+.1f}%" for k in (1, 3, 5, 10)]); print("by year", x.groupby(x.date.str[:4]).p.agg(["size", "mean"]).assign(mean=lambda z: (100 * z["mean"]).round(1)).T.to_string())
print("\nneighbours (start, size), all sets together"); 
for q in (1.5, 1.75, 2.0): print(f"  {q}: " + "  ".join(f"{(m+1)//60}:{(m+1)%60:02d} {100*z.mean():+5.1f}% t {t(z):4.1f} ({len(z)})" for m in (689, 704, 719, 734) for z in [np.concatenate([T.run(*T.entry(q=q, t0=m, days=T.days), days=T.days, **{**V, **X})[1] for T in Ts.values()])] for z in [z[np.isfinite(z)]]))
print("\nthe other side at the same minute"); o = []
for k, T in Ts.items(): F, W = base(k, T); n, p, r = T.run(F, -W, days=T.days, **{**V, **X}); o.append(p[np.isfinite(p)])
z = np.concatenate(o); print(f"  {100*z.mean():+.1f}% on {len(z)}")
x.to_pickle("/lab/v26/w5.pkl")
