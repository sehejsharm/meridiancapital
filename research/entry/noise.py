"""The noise-area entry on real option prices. Bounds: the higher of today's first price and yesterday's last close, plus k x the usual
size of the move since 09:15 at that minute (mean of the last 14 sessions); the same below. First close outside, once a day."""
import sys; sys.path.insert(0, "/lab/val")
from entry import *
def bounds(C, k, look=14):
    pc = np.r_[np.nan, C.c[C.S.d0[1:-1] - 1]][C.day]; ty = C.typical() if look == 14 else typ(C, look)
    return np.fmax(C.o0, pc) * (1 + k * ty), np.fmin(C.o0, pc) * (1 - k * ty)
def typ(C, look):
    nd = len(C.date); A = np.full((nd, 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = np.abs(C.c / C.o0 - 1); A = pd.DataFrame(A.T).ffill().to_numpy().T
    return pd.DataFrame(A).shift(1).rolling(look).mean().to_numpy()[C.day, (C.m - 555).clip(0, 375)]
def noise(C, k=1.5, st=629, cut=839, look=14, extra=(), days=None):
    u, d = bounds(C, k, look); w = (C.m >= st) & (C.m < cut)
    return C.entries(extra, brk=np.where(C.c > u, 1, np.where(C.c < d, -1, 0)), win=w, days=days)
def fall(n): c = np.cumsum(n); return (np.maximum.accumulate(np.r_[0, c])[1:] - c).max()
def line(tag, n, p, base=None, late=None, half=None):
    k = np.isfinite(p); s = f"{tag:30s} trades {k.sum():4d}  average {100*p[k].mean():+5.2f}%  won {100*(p[k]>0).mean():2.0f}%  pf {E.pf(n[k]):.2f}  t {t(p):5.2f}"
    if half is not None: s += f"  halves {t(p[half]):5.2f} {t(p[~half]):5.2f}"
    if base is not None: s += f"  profit {100*n.sum()/base.sum():4.0f}%  per worst fall {n.sum()/fall(n):.1f} (v24 {base.sum()/fall(base):.1f})"
    if late is not None: s += f"  a minute late keeps {100*late/n.sum():.0f}%"
    print(s)
