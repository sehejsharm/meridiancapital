"""Why do contracts of 2 and 3 days earn more than those of 4 to 6? The index after the signal, how much of the index a rupee of premium holds, and luck. Trades of the frozen rule only."""
import sys; sys.path.insert(0, "/lab/v26")
from opn import *
a = pd.read_pickle(HF + "v26/raw.pkl"); a = a[a["where"].isin(["open", "unseen"])].reset_index(drop=True); a["n"] = [E.net(e, x, s, l) for e, x, s, l in zip(a.entry, a.exit, a.slip, a.lot)]; a["p"] = a.n / (a.entry * a.lot)
Ts = load(); TT = {**Ts, **{s: T for s, T, d in sets()}}; a["ix"] = np.nan; a["spot"] = np.nan; a["typ"] = np.nan
for s, g in a.groupby("set"):
    T = TT[s]; C = T.C; A = np.full((len(C.date), 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = C.c; A = pd.DataFrame(A.T).ffill().to_numpy().T; at = {d: i for i, d in enumerate(C.date.astype(str))}; i = np.array([at[d] for d in g.date]); m = g["min"].values.astype(int) - 555
    c0 = A[i, m]; a.loc[g.index, "ix"] = g.side.values * (A[i, 354] / c0 - 1) * 1e4; a.loc[g.index, "spot"] = c0 / 100.0
u = np.median(a.spot / a.entry); a["spot"] = a.spot * (1 if u > 20 else 100); a["lev"] = a.spot / a.entry
cal = pd.to_datetime(pd.read_parquet(HF + "hf/index_NIFTY.parquet", columns=["trading_day"]).trading_day.astype(str).unique()); hist = np.array(sorted(set(cal.strftime("%Y-%m-%d")) | {str(d) for T in TT.values() for d in T.C.date.astype(str)}))
ex = (pd.to_datetime(a.date) + pd.to_timedelta(a.dte, unit="D")).dt.strftime("%Y-%m-%d").values; a["td"] = np.searchsorted(hist, ex, side="right") - np.searchsorted(hist, a.date.values, side="right"); a.to_pickle(HF + "v26/dte2.pkl")
def r(nm, x):
    if len(x) < 5: print(f"  {nm:34s} {len(x)}"); return
    c, z = chance(x.p.values, WK(x.date.values)); print(f"  {nm:34s} {len(x):4d}  {100*x.p.mean():+6.2f}%  t {t(x.p.values):5.2f}  {c:6.1%} | index after the signal {x.ix.mean():+5.1f} bp (t {t(x.ix.values):4.1f})  index held per rupee {x.lev.median():4.0f}  premium {x.entry.median():4.0f} | gain per bp of the index {100*x.p.mean()/x.ix.mean() if abs(x.ix.mean())>1 else np.nan:+.2f}")
print("by calendar days to expiry"); [r(f"{d} days", a[a.dte == d]) for d in range(2, 7)]
print("by sessions to expiry"); [r(f"{d} sessions", a[a.td == d]) for d in sorted(a.td.unique())]
print("2-3 days against 4-6 days, each market"); 
for s in ("NIFTY", "BANKNIFTY", "SENSEX"): r(f"{s} 2-3 days", a[(a.sym == s) & (a.dte <= 3)]); r(f"{s} 4-6 days", a[(a.sym == s) & (a.dte >= 4)])
N = a[a.sym == "NIFTY"]; print("NIFTY before and since the Tuesday expiry (1 Sep 2025)"); r("before, 2-3 days", N[(N.date < "2025-09-01") & (N.dte <= 3)]); r("before, 4-6 days", N[(N.date < "2025-09-01") & (N.dte >= 4)]); r("since, 4-6 days", N[(N.date >= "2025-09-01") & (N.dte >= 4)])
o = a[a["where"] == "open"]; print("open days only (these may be used to choose)"); r("2-3 days", o[o.dte <= 3]); r("4-5 days", o[o.dte.isin([4, 5])]); r("6 days", o[o.dte == 6]); r("4-6 days", o[o.dte >= 4])
print("\nother strikes, open days, all markets (0 = at the money, 2 = two in the money = v25, -2 = two out of it)")
for lo, hi in ((2, 3), (4, 6)):
    for itm in (4, 3, 2, 1, 0, -1, -2):
        z = pd.concat([tr(T, *base(k, T), k, itm=itm, DMIN=lo, DMAX=hi) for k, T in Ts.items()], ignore_index=True); row(f"{lo}-{hi} days, strike {itm:+d}", z)
