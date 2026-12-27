"""What v25 could buy on a Monday or Tuesday now that NIFTY expires on Tuesdays (26 December 2026, asked for by the owner). Its rule, stops and exits; only the contract
changes. Open days only, to 27 May 2026: no judged day and no reserve day is touched. Shares of the premium and profit factors only."""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "/lab/v26")
from opn import *
END = "2026-05-27"
def go(T, k, a, b, mt, **kw):
    d = T.C.date.astype(str); w = pd.to_datetime(d).dayofweek; days = np.array([i for i in T.days if a <= d[i] <= b and (w[i] < 2 or not mt)]); F, W = T.entry(q=Q, t0=T0, days=days); n, p, r = T.run(F, W, days=days, **{**V, **kw}); ok = np.isfinite(p)
    return pd.DataFrame(dict(set=k, date=d[days][ok], n=n[ok], p=p[ok], dte=r["dte"][ok]))
def r(nm, x):
    if len(x) < 5: print(f"  {nm:58s} {len(x):4d}"); return
    c, y = chance(x.p.values, WK(x.date.values)); print(f"  {nm:58s} {len(x):4d}  pf {E.pf(x.n.values):.2f}  {100*x.p.mean():+5.2f}%  won {(x.n>0).mean():3.0%}  {c:6.1%}")
Ts = load(); T = Ts["N"]; assert max(max(q.C.date[q.days].astype(str)) for q in Ts.values()) <= END
for nm, kw in (("this week's contract, 1 day left", dict(DMIN=1, DMAX=1)), ("this week's contract, 0 days left (expiry day)", dict(DMIN=0, DMAX=0)), ("next week's contract, 7 or 8 days left", dict(DMIN=7, DMAX=8))):
    print(nm); r("NIFTY, Mon and Tue since Sept 2025 (exactly as now)", go(T, "N", "2025-09-01", END, True, **kw)); r("NIFTY, any weekday, May 2021 to May 2026", go(T, "N", "2021-05-24", END, False, **kw))
    a = pd.concat([go(q, k, "2021-05-24", END, False, **kw) for k, q in Ts.items()]); r("all markets, any weekday", a); a = pd.concat([go(q, k, "2021-05-24", END, False, **{**kw, "WORST": 0}) for k, q in Ts.items()]); r("  the same, stops at the worst price of their minute", a)
print("SENSEX (expires on Thursdays now), 2 or 3 days left"); S = Ts["S"]; r("SENSEX, Mon and Tue since Sept 2025 (exactly as now)", go(S, "S", "2025-09-01", END, True, DMIN=2, DMAX=6)); r("SENSEX, 2 or 3 days left, any weekday", go(S, "S", "2021-05-24", END, False, DMIN=2, DMAX=3)); r("SENSEX, 2 to 6 days left, any weekday", go(S, "S", "2021-05-24", END, False, DMIN=2, DMAX=6))
