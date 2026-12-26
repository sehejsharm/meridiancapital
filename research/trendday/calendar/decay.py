"""What a buyer pays for time from 11:45 to 15:09, whatever the direction: the call and the put two strikes in the money, average of both changes, on every OPEN day (no signal needed)."""
import sys; sys.path.insert(0, "/lab/v26")
from opn import *
Ts = load(); NOX = dict(STOP=.99, BE=99., RUN_AT=99., LTP_LV=99., RB_R=-1, SIG_K=-1, PD_K=-1, W0=9., W1=9.); HOLD = {}
X = []
for k, T in Ts.items():
    f0 = {int(d): i for i, d in zip(np.flatnonzero(T.C.m == T0)[::-1], T.C.day[T.C.m == T0][::-1])}; F = np.array([f0.get(int(d), 0) for d in T.days]); ok0 = F > 0; dt = T.C.date[T.days].astype(str)
    for e in (734, 764, 794, 824, 854, 884, 909):
        P = {}
        for s in (1, -1):
            n, p, r = T.run(F, np.where(ok0, s, 0), days=T.days, own=False, back=None, slip=0.0, EOD=e, PMAX=1e9, **NOX); P[s] = np.where(np.isfinite(n), r["exit"] / np.where(r["entry"] > 0, r["entry"], np.nan) - 1, np.nan); dte = r["dte"]
        X.append(pd.DataFrame(dict(set=k, date=dt, end=e, both=(P[1] + P[-1]) / 2, dte=dte)))
x = pd.concat(X, ignore_index=True).dropna(); x["wd"] = pd.to_datetime(x.date).dt.day_name().str[:3]; x.to_pickle(HF + "v26/decay.pkl"); z = x[x.end == 909]; W5 = ["Mon", "Tue", "Wed", "Thu", "Fri"]
def cell(q): return f"{100*q.mean():+5.1f}% ({len(q):3d}, se {100*q.std()/len(q)**.5:.1f})" if len(q) >= 8 else " " * 22
print("change of the premium from 11:45 to 15:09, call and put together: mean, days, standard error"); print("      " + "".join(f"{w:>24s}" for w in W5 + ["all"]))
for d in (2, 3, 4, 5, 6): print(f"{d} days" + "".join(f"{cell(z.both[(z.dte==d)&(z.wd==w)]):>24s}" for w in W5) + f"{cell(z.both[z.dte==d]):>24s}")
print("all   " + "".join(f"{cell(z.both[z.wd==w]):>24s}" for w in W5) + f"{cell(z.both):>24s}")
print("\nby market"); [print(f"{k:3s}" + "   " + "".join(f"{cell(z.both[(z.set==k)&(z.wd==w)]):>24s}" for w in W5)) for k in Ts]
n = z[(z.set == "N") & (z.date >= "2025-09-01")]; print("NIFTY since the Tuesday expiry (to 27 May 2026): " + "  ".join(f"{w} {cell(n.both[n.wd==w])}" for w in ("Wed", "Thu", "Fri")))
print("\nwhen the time is paid, all markets, 4 to 6 days: from 11:45 to ..."); 
for w in W5: print("  " + w + "  " + "  ".join(f"{(e+1)//60}:{(e+1)%60:02d} {100*x.both[(x.end==e)&(x.wd==w)&(x.dte>=4)].mean():+5.1f}%" for e in (734, 764, 794, 824, 854, 884, 909)))
a = pd.read_pickle(HF + "v26/dte2.pkl"); a["wd"] = pd.to_datetime(a.date).dt.day_name().str[:3]; o = a[a["where"] == "open"]; print("\nv25's trades on the open days by weekday"); 
for w in W5: q = o[o.wd == w]; c = chance(q.p.values, WK(q.date.values))[0]; print(f"  {w} {len(q):4d}  {100*q.p.mean():+5.2f}%  t {t(q.p.values):5.2f}  {c:6.1%}  index {q.ix.mean():+5.1f} bp | " + "  ".join(f"{s} {100*q.p[q.sym==s].mean():+5.1f}% ({(q.sym==s).sum()})" for s in ("NIFTY", "BANKNIFTY", "SENSEX") if (q.sym == s).any()))
