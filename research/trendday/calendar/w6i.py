import sys; sys.path.insert(0, "/lab/edge")
from idx2 import *
def study(days, T, nm):
    X = Idx(days, T); op = ~closed(X.days); z = (X.c / X.pc[:, None] - 1) / X.typ; w = z[:, 149:284]; hit = np.abs(w) >= 1.75; F = np.where(hit.any(1), hit.argmax(1) + 149, -1); ok = (F >= 0) & op & np.isfinite(X.typ[:, 200]); i = np.flatnonzero(ok)
    f = np.array([np.sign(z[a, F[a]]) * X.fwd(F[a])[a] * 1e4 for a in i]); v = X.vix[i]; ty = np.array([X.typ[a, F[a]] for a in i]) * 1e4; print(f"{nm}: {len(i)} signals, {f.mean():+.1f} basis points; VIX known for {np.isfinite(v).sum()} (first {X.days[i][np.isfinite(v)][0]})")
    for lo, hi in ((0, 12), (12, 14), (14, 17), (17, 22), (22, 99)): k = (v > lo) & (v <= hi); print(f"   VIX {lo:2d} to {hi:2d}: {f[k].mean():+6.1f} bp (t {tstat(f[k]):4.1f}, {k.sum():3d})   in usual moves {np.mean(f[k]/ty[k]):+.3f}")
    k = v > 12; print(f"   above 12: {f[k].mean():+.1f} (t {tstat(f[k]):.1f}, {k.sum()})  12 or lower: {f[v<=12].mean():+.1f} (t {tstat(f[v<=12]):.1f}, {(v<=12).sum()})")
    q = np.quantile(ty, [0, .25, .5, .75, 1]); print("   by usual move (bp): " + "  ".join(f"{lo:.0f}-{hi:.0f}: {f[(ty>=lo)&(ty<=hi)].mean():+.1f}" for lo, hi in zip(q[:-1], q[1:])))
d0, A0 = older("NIFTY", "2008-01-01", "2014-12-31"); d1, A1 = nifty(); k = d1 >= "2015-01-01"; study(np.r_[d0, d1[k]], {a: np.vstack([A0[a], A1[a][k]]) for a in A0}, "NIFTY 2008 to 2026")
d0, A0 = older("BANKNIFTY", "2010-01-01", "2014-12-31"); d1, A1 = bank(); study(np.r_[d0, d1], {a: np.vstack([A0[a], A1[a]]) for a in A0}, "BANKNIFTY 2010 to 2026")
