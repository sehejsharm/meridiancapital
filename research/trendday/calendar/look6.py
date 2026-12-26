"""THE ONE LOOK (26 Dec 2026): v25 with and without the VIX rule on the judged days A to D, costs exactly as in v25's main test."""
import sys; sys.path.insert(0, "/lab/v26")
from opn import *
o = []
for s, T, d in sets():
    F, W = T.entry(q=Q, t0=T0, days=d); 
    for nm, sx in (("base", None), ("one", .01)):
        n, p, r = T.run(F, W, days=d, **V); ok = np.isfinite(p); e, x = r["entry"][ok], r["exit"][ok]; q = T.S.lot
        if sx: E1, X1 = e * (1 + sx), x * (1 - sx); n1 = E.net(E1, X1, 0.0, q); p1 = n1 / (e * q)
        else: n1, p1 = n[ok], p[ok]
        o.append(pd.DataFrame(dict(cost=nm, set=s, sym=T.C.sym, date=T.C.date[d][ok].astype(str), n=n1, p=p1, vix=T.evn[d][ok], side=W[ok], entry=e, exit=x, lot=q)))
a = pd.concat(o, ignore_index=True); a.to_pickle(HF + "v26/look6.pkl")
def r(nm, x, m=None):
    if len(x) < 5: print(f"  {nm:44s} {len(x)} trades  {100*x.p.mean() if len(x) else float('nan'):+.2f}%"); return
    c, z = chance(x.p.values, WK(x.date.values)); print(f"  {nm:44s} {len(x):4d}  {100*x.p.mean():+5.2f}%  ({100*z[0]:+.1f} to {100*z[1]:+.1f})  won {(x.p>0).mean():.0%}  pf {E.pf(x.n.values):.2f}  {c:6.1%}" + (f"   mark {m:.0%}: {'PASS' if c >= m else 'FAIL'}" if m else ""))
b = a[a.cost == "base"]; one = a[a.cost == "one"]; print("no VIX for", int(b.vix.isna().sum()), "trades"); k = b.vix > 12
print("v25 as judged on 24 December"); r("main test A + B + C + D", b); r("NIFTY alone A + B", b[b.sym == "NIFTY"])
print("with the VIX rule"); r("main test", b[k], .95); r("NIFTY alone", b[k & (b.sym == "NIFTY")], .95); r("main test, 1% slippage each way", one[one.vix > 12], .95); r("   the same without the rule", one)
print(f"  average higher than v25's on the same days: {100*b[k].p.mean():+.2f}% against {100*b.p.mean():+.2f}%: {'PASS' if b[k].p.mean() > b.p.mean() else 'FAIL'}")
print("the trades left out"); r("all", b[~k]); r("NIFTY", b[~k & (b.sym == "NIFTY")]); print("each set with the rule / left out")
for s in ("A1", "A2", "A3", "B", "C", "D1", "D2"): r(s, b[k & (b.set == s)]); r("   left out", b[~k & (b.set == s)])
