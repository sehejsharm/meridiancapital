"""The four open sets and helpers. Nothing here touches a judged day."""
import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
SPLIT = "2024-03-22"; HF = "/lab/"
def load(keys=("N", "BN", "S", "BM")): return {k: TrendH(*MK[k]) for k in keys}
def tr(T, F, W, k, **kw):
    n, p, r = T.run(F, W, days=T.days, **{**V, **kw}); ok = np.isfinite(p); d = T.C.date[T.days][ok].astype(str)
    return pd.DataFrame(dict(set=k, date=d, n=n[ok], p=p[ok], side=W[ok], why=r["why"][ok], dte=r["dte"][ok], entry=r["entry"][ok], exit=r["exit"][ok], peak=r["peak"][ok], min=T.S.m[F[ok]], xmin=T.S.m[r["xi"][ok]]))
def allsets(Ts, f, **kw): return pd.concat([tr(T, *f(k, T), k, **kw) for k, T in Ts.items()], ignore_index=True)
base = lambda k, T: T.entry(q=Q, t0=T0, days=T.days)
def st(x):
    if len(x) < 5: return dict(n=len(x), avg=np.nan, t=np.nan, chance=np.nan, pf=np.nan, tot=0)
    c, z = chance(x.p.values, WK(x.date.values)); return dict(n=len(x), avg=100 * x.p.mean(), t=t(x.p.values), chance=c, pf=E.pf(x.n.values), tot=100 * x.p.sum())
def row(nm, x, b=None):
    s = st(x); o = f"{nm:36s} {s['n']:4d}  {s['avg']:+5.2f}%  t {s['t']:5.2f}  pf {s['pf']:.2f}  {s['chance']:6.1%}  total {s['tot']:+6.0f}%"
    o += " |" + " ".join(f"{k} {100*x.p[x.set==k].mean():+5.1f}({(x.set==k).sum():3d})" for k in ("N", "BN", "S", "BM") if (x.set == k).any()); e = x.date < SPLIT; o += f" | early {100*x.p[e].mean():+5.2f} late {100*x.p[~e].mean():+5.2f}"; print(o)
def zother(sym):
    """day x minute table of an index's move since yesterday's close, in units of its usual size"""
    f = {"NIFTY": HF + "hf/index_NIFTY.parquet", "BANKNIFTY": HF + "hf2/BANKNIFTY/index_BANKNIFTY.parquet"}[sym]; x = pd.read_parquet(f); ts = x.timestamp.dt.tz_localize(None); m = ts.dt.hour * 60 + ts.dt.minute; k = (m >= 555) & (m < 930); x = x[k]; m = m[k].to_numpy(); d = x.trading_day.astype(str).to_numpy()
    days, di = np.unique(d, return_inverse=True); A = np.full((len(days), 375), np.nan); A[di, m - 555] = x.close.to_numpy(float); full = np.isfinite(A).sum(1) >= 300; A = pd.DataFrame(A[full].T).ffill().to_numpy().T; days = days[full]
    pc = np.r_[np.nan, A[:-1, 374]]; R = A / pc[:, None] - 1; ty = pd.DataFrame(np.abs(R)).shift(1).rolling(14, min_periods=10).mean().to_numpy(); return {q: i for i, q in enumerate(days)}, R / ty
