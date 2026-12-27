"""Index only, days already open: does the move go on after the signal on every day of the week, and more so when the other index agrees?"""
import sys; sys.path.insert(0, "/lab/edge")
from idx2 import *
def study(days, T, nm):
    X = Idx(days, T); op = ~closed(X.days); z = (X.c / X.pc[:, None] - 1) / X.typ; w = z[:, 149:284]; hit = np.abs(w) >= 1.75; F = np.where(hit.any(1), hit.argmax(1) + 149, -1); ok = (F >= 0) & op & np.isfinite(X.typ[:, 200]); i = np.flatnonzero(ok)
    f = np.array([np.sign(z[a, F[a]]) * X.fwd(F[a])[a] * 1e4 for a in i]); wd = np.array([date.fromisoformat(d).weekday() for d in X.days[i]]); yr = X.days[i]
    print(f"{nm}: signals {len(i)}, sold at 15:09: {f.mean():+.1f} basis points, t {tstat(f):.2f}")
    print("   by weekday " + "  ".join(f"{n} {f[wd==k].mean():+.1f} (t {tstat(f[wd==k]):.1f}, {int((wd==k).sum())})" for k, n in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri"))))
    for a, b in (("2008", "2015"), ("2015", "2019-02-11"), ("2019-02-11", "2025-09-01"), ("2025-09-01", "2027")):
        k = (yr >= a) & (yr < b)
        if k.sum() > 20: print(f"   {a} to {b}: {f[k].mean():+.1f} (t {tstat(f[k]):.1f}, {int(k.sum())}) | " + "  ".join(f"{n} {f[k & (wd==j)].mean():+.1f}({int((k & (wd==j)).sum())})" for j, n in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri"))))
d0, A0 = older("NIFTY", "2008-01-01", "2014-12-31"); d1, A1 = nifty(); k = d1 >= "2015-01-01"; study(np.r_[d0, d1[k]], {a: np.vstack([A0[a], A1[a][k]]) for a in A0}, "NIFTY 2008 to 2026")
d0, A0 = older("BANKNIFTY", "2010-01-01", "2014-12-31"); d1, A1 = bank(); study(np.r_[d0, d1], {a: np.vstack([A0[a], A1[a]]) for a in A0}, "BANKNIFTY 2010 to 2026")
