"""The frozen rule under stress. O: open days it was chosen on; U: the days it was judged on. part: a costs and fills, b settings moved, c sides and luck, d years"""
import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
part = sys.argv[1]; Us = sets(); Os = [(k, TrendH(*v), None) for k, v in MK.items()]; Os = [(k, T, T.days) for k, T, _ in Os]
def pool(S, q=Q, t0=T0, t1=839, slipx=1.0, flip=False, look=None, **kw):
    out = []
    for s, T, d in S:
        F, W = T.entry(q=q, t0=t0, t1=t1, days=d); W = -W if flip else W; n, p, r = T.run(F, W, days=d, slip=T.C.slip * slipx, **{**V, **kw}); ok = np.isfinite(p); out.append(pd.DataFrame(dict(set=s, date=T.C.date[d][ok], p=p[ok], n=n[ok], side=W[ok], why=r["why"][ok], sym=T.C.sym)))
    return pd.concat(out, ignore_index=True)
def two(tag, **kw):
    o = [stat(x.p.values, x.n.values, x.date.values.astype(str)) for x in (pool(Os, **kw), pool(Us, **kw))]; print(f"{tag:46s}" + "   ".join(f"{nm} n {s['n']:4d} {s['avg']:+5.2f}% t {s['t']:5.2f} pf {s['pf']:.2f} chance {s['chance']:5.1%}" for nm, s in zip(("open", "unseen"), o)), flush=True); return o
if part == "a":
    two("as judged")
    for x in (2, 3): two(f"slippage x {x}", slipx=float(x))
    two("every stop at the worst price of its minute", WORST=0); two("stops at the worst of this and the next minute", WORST=1)
    for k in (1, 2, 3, 5): two(f"bought at the open of minute {k} after the signal", DIN=k)
    for k in (1, 2, 5): two(f"sold {k} minutes late", DOUT=k)
elif part == "b1":
    for a in (1.4, 1.5, 1.6, 1.7, 1.75, 1.8, 1.9, 2.0, 2.1): two(f"size {a} x usual", q=a)
elif part == "b2":
    for m in (674, 689, 694, 699, 704, 709, 714, 719, 734): two(f"from {(m+1)//60}:{(m+1)%60:02d}", t0=m)
    for m in (779, 809, 839, 869): two(f"until {m//60}:{m%60:02d}", t1=m)
elif part == "c":
    o, u = pool(Os), pool(Us); fo, fu = pool(Os, flip=True), pool(Us, flip=True)
    for nm, x, f in (("open", o, fo), ("unseen", u, fu)):
        s = stat(f.p.values, f.n.values, f.date.values.astype(str)); print(f"{nm}: the other side at the same moment: {s['avg']:+.2f}% on {s['n']} (pf {s['pf']:.2f})"); j = x.merge(f, on=["set", "date"], suffixes=("", "_f")); rng = np.random.default_rng(7); a, b = j.p.values, j.p_f.values; w = rng.random((20000, len(j))) < .5; m = np.where(w, a, b).mean(1); print(f"   coin flips that do at least as well: {(m >= a.mean()).mean():.2%} of 20,000")
        for k in (0, 3, 5, 10):
            y = np.sort(x.p.values)[: len(x) - k]; yr = np.sort(x.n.values)[: len(x) - k]; print(f"   without the best {k}: {100*y.mean():+.2f}%  t {t(y):.2f}  pf {E.pf(yr):.2f}")
        mm = pd.Series(x.date.astype(str)).str[:7]; c = chance(x.p.values, pd.factorize(mm)[0])[0]; print(f"   resampled by month: {c:.1%}; trade by trade: {chance(x.p.values, np.arange(len(x)))[0]:.1%}")
else:
    a = pd.concat([pool(Os).assign(where="open"), pool(Us).assign(where="unseen")], ignore_index=True); a["y"] = a.date.astype(str).str[:4]; a.to_csv("/lab/edge/all_trend.csv", index=False); print("average trade % (trades) by year"); print(f"{'':6s}" + "".join(f"{s:>22s}" for s in ("NIFTY", "BANKNIFTY", "SENSEX")) + f"{'all':>30s}")
    for y in sorted(a.y.unique()):
        r = [];
        for s in ("NIFTY", "BANKNIFTY", "SENSEX"): z = a[(a.y == y) & (a.sym == s)]; r.append(f"{100*z.p.mean():+6.1f}% ({len(z):3d}) pf {E.pf(z.n):4.2f}" if len(z) else "-")
        z = a[a.y == y]; print(f"{y:6s}" + "".join(f"{x:>22s}" for x in r) + f"{100*z.p.mean():+15.1f}% ({len(z):3d}) pf {E.pf(z.n):4.2f}")
    for nm, z in (("NIFTY, all days", a[a.sym == "NIFTY"]), ("everything", a), ("NIFTY 2017-2023", a[(a.sym == "NIFTY") & (a.y < "2024")]), ("NIFTY 2024-2026", a[(a.sym == "NIFTY") & (a.y >= "2024")]), ("all markets 2024-2026", a[a.y >= "2024"])): line(nm, z)
