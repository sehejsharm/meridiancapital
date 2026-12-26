"""Idea 8 on the open days: v25's signal on Mondays and Tuesdays, bought in the contract of 7 to 11 days"""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "/lab/v26")
from opn import *
def mt(T, a="2021-05-24", b="2026-05-27"): d = T.C.date.astype(str); w = pd.to_datetime(d).dayofweek; has = [((T.S.blocks[T.S.b0[i]:T.S.b0[i+1], 2] >= 7) & (T.S.blocks[T.S.b0[i]:T.S.b0[i+1], 2] <= 11)).any() for i in range(len(d))]; return np.array([i for i in range(len(d)) if w[i] < 2 and a <= d[i] <= b and has[i]])
def go(T, k, days, sx=None, **kw):
    F, W = T.entry(q=Q, t0=T0, days=days); n, p, r = T.run(F, W, days=days, **{**V, "DMIN": 7, "DMAX": 11, **kw}); ok = np.isfinite(p); e, x, q = r["entry"][ok], r["exit"][ok], T.S.lot
    if sx is not None: n1 = E.net(e * (1 + sx), x * (1 - sx), 0.0, q); p1 = n1 / (e * q)
    else: n1, p1 = n[ok], p[ok]
    return pd.DataFrame(dict(set=k, date=T.C.date[days][ok].astype(str), n=n1, p=p1, dte=r["dte"][ok], entry=e, exit=x, lot=q, why=r["why"][ok], side=W[ok])), int((W != 0).sum())
if __name__ == "__main__":
    Nd, Na, Sd = TrendH("store_d14", "NIFTY", "2021-05-24", "2026-05-27"), TrendH("store_all", "NIFTY", "2021-05-24", "2026-05-27"), TrendH("store_d14", "SENSEX", "2023-08-01", "2026-05-27")
    d1 = mt(Nd); have = set(Nd.C.date[d1].astype(str)); d2 = np.array([i for i in mt(Na) if str(Na.C.date[i]) not in have]); d3 = mt(Sd, "2023-08-01")
    print("sessions: NIFTY old calendar", len(d1), "| NIFTY with 7 or 8 days (as now)", len(d2), "| SENSEX", len(d3))
    def all_(sx=None, **kw): return pd.concat([go(T, k, d, sx, **kw)[0] for T, k, d in ((Nd, "N", d1), (Na, "N", d2), (Sd, "S", d3))], ignore_index=True)
    x = all_(); x.to_pickle(HF + "v26/w8.pkl"); print("signals", sum(go(T, k, d)[1] for T, k, d in ((Nd, "N", d1), (Na, "N", d2), (Sd, "S", d3))), "trades", len(x), "| days to expiry", dict(x.dte.value_counts().sort_index()))
    def r(nm, z): c, y = chance(z.p.values, WK(z.date.values)); print(f"  {nm:44s} {len(z):4d}  {100*z.p.mean():+5.2f}%  ({100*y[0]:+.1f} to {100*y[1]:+.1f})  t {t(z.p.values):5.2f}  pf {E.pf(z.n.values):.2f}  won {(z.p>0).mean():.0%}  {c:6.1%}")
    r("all", x); r("NIFTY", x[x.set == "N"]); r("SENSEX", x[x.set == "S"]); r("with 7 or 8 days, as now", x[x.dte <= 8]); r("   NIFTY", x[(x.dte <= 8) & (x.set == "N")]); r("   SENSEX", x[(x.dte <= 8) & (x.set == "S")]); r("with 9 to 11 days", x[x.dte >= 9]); y = all_(.01); r("1% slippage each way", y)
    w = pd.to_datetime(x.date).dt.dayofweek; r("Mondays", x[w == 0]); r("Tuesdays", x[w == 1]); print("by year:", "  ".join(f"{a}: {100*z.p.mean():+.1f}%({len(z)})" for a, z in x.groupby(x.date.str[:4]))); r("bought 1 minute late", all_(DIN=1)); r("stops at the worst of their minute", all_(WORST=0)); print("premium at entry, middle:", x.groupby("set").entry.median().round(0).to_dict())
