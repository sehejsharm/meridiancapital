import sys; sys.path.insert(0, "/lab/val")
import run4
from run4 import *
from noise import noise
N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-04-08"); O = [Ctx(VAL + "/store_all", s, None, "2026-04-08") for s in ("SENSEX", "BANKNIFTY")]
A = run4.model("2015-02-02", "2020-12-28"); A.sym = "NIFTY 2015-2020"; N.sym = "NIFTY 2021-2026"; dn = {d: i for i, d in enumerate(z["days"])}
for C in [N] + O: C.sd = np.array([dn.get(d, -1) for d in C.date])
use = {N.sym: N.days, A.sym: A.days[~(judged_days(A) & (A.date >= "2017"))[A.days]], **{C.sym: C.days for C in O}}
def flags(C):
    q = C.rowstk(BUSY["shares", 20]); return np.where(np.isfinite(q), q, 0), C.evening()[0][C.day] > 12
def res(C, F, G):
    d = use[C.sym]; r = C.run(F, G, d); return r[0] if C is A else r[1]
rows = []
for C in [N, A] + O:
    d = use[C.sym]; b, v = flags(C); wk = np.array([date.fromisoformat(k).toordinal() for k in C.date[d]]) // 7
    f0, g0 = C.entries(days=d); R = {"v24": (f0, g0), "VIX above 12": C.entries([(v, v)], days=d), "busy": C.entries([(b >= 1, b >= 1)], days=d), "both": C.entries([(v & (b >= 1),) * 2], days=d), "noise 1.5": noise(C, days=d)}
    for nm, e in R.items():
        p = res(C, *e) - (.023 if nm[0] == "n" and C is A else 0); k = np.isfinite(p); rows.append(pd.DataFrame(dict(set=C.sym, rule=nm, week=wk[k], p=p[k], busy=np.where(e[0][k] > 0, b[e[0][k]], np.nan), date=C.date[d][k])))
T = pd.concat(rows); T.to_pickle(VAL + "/pool.pkl")
def boot(x, B=4000, seed=7):
    g = x.groupby("week").p.agg(["sum", "count"]).to_numpy(); r = np.random.default_rng(seed); i = r.integers(len(g), size=(B, len(g))); s = g[i].sum(1); m = s[:, 0] / s[:, 1]; return m.std(), (m > 0).mean(), np.percentile(m, [2.5, 97.5])
print(T.groupby(["rule", "set"], sort=False).p.agg(n="count", average=lambda x: round(100 * x.mean(), 2)).unstack().to_string())
print("\npooled, whole weeks resampled:")
for nm in ("v24", "VIX above 12", "busy", "both", "noise 1.5"):
    x = T[T.rule == nm]; se, ch, ci = boot(x); print(f"  {nm:13s} {len(x):5d} trades  {100*x.p.mean():+.2f}%  t {x.p.mean()/se:.2f}  range {100*ci[0]:+.2f} to {100*ci[1]:+.2f}")
x = T[(T.rule == "v24") & (T.busy > 0)]; print("\nv24's own trades by how busy the market was at the breakout (1.0 = usual):")
for a, b in ((0, .7), (.7, .8), (.8, .9), (.9, 1.), (1., 1.15), (1.15, 1.35), (1.35, 99)):
    q = x[(x.busy >= a) & (x.busy < b)]; print(f"  {a:4.2f}-{b:5.2f}: {len(q):4d} trades {100*q.p.mean():+6.2f}%   " + "  ".join(f"{s[:5]+s[-9:] if 'NIFTY 2' in s else s}: {100*y.p.mean():+.1f} ({len(y)})" for s, y in q.groupby("set", sort=False)))
hi, lo = x[x.busy >= 1], x[x.busy < 1]; g = x.assign(h=(x.busy >= 1)); r = np.random.default_rng(3); w = g.groupby("week"); a = np.stack([w.apply(lambda y: (y.p * y.h).sum()), w.h.sum(), w.apply(lambda y: (y.p * ~y.h).sum()), w.apply(lambda y: (~y.h).sum())], 1).astype(float); s = a[r.integers(len(a), size=(4000, len(a)))].sum(1); dd = s[:, 0] / s[:, 1] - s[:, 2] / s[:, 3]
print(f"\nbusy {len(hi)} trades {100*hi.p.mean():+.2f}%, not busy {len(lo)} trades {100*lo.p.mean():+.2f}%, busy better in {100*(dd>0).mean():.1f}% of resamples; without NIFTY 2021-2026: busy {100*hi[hi.set!=N.sym].p.mean():+.2f}% ({(hi.set!=N.sym).sum()}), not busy {100*lo[lo.set!=N.sym].p.mean():+.2f}% ({(lo.set!=N.sym).sum()})")
