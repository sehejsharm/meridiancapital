"""v24's trade, then a second chance: flat (first trade closed, skipped or none) and the index has moved q x its usual size since yesterday -> buy that way, v24's exits."""
import sys; sys.path.insert(0, "/lab/edge")
from trend import *
V = dict(own=False, back=None)
def two(T, vixmin=0, q=1.75, t0=719, t1=839, mode="flat", gap=1, days=None, slip=None, **kw):
    """-> first trades (n, p, r, W) and second trades (n, p, r, W); mode flat: first minute from t0 where the program is flat and the signal holds; cross: only if flat at the signal's first minute"""
    days = T.days if days is None else days; S = T.S; F, W = T.C.entries(days=days); W = np.where(T.evn[days] > vixmin, W, 0) if vixmin else W; n1, p1, r1 = T.run(F, W, days=days, slip=slip, **{**V, **kw}); done = (W != 0) & (r1["fail"] == 0); G, H = np.zeros(len(days), int), np.zeros(len(days), int)
    for a, d in enumerate(days):
        lo, hi = S.d0[d], S.d0[d + 1]; m = S.m[lo:hi]; w = (m >= t0) & (m < t1) & (np.abs(T.z[lo:hi]) >= q); j = np.flatnonzero(w)
        if not len(j): continue
        if done[a]:
            free = r1["xi"][a] - lo + gap                       # the minute after the sale
            if mode == "cross":
                if j[0] < free: continue
            else:
                j = j[j >= free]
                if not len(j): continue
        G[a], H[a] = lo + j[0], int(np.sign(T.z[lo + j[0]]))
    n2, p2, r2 = T.run(G, H, days=days, slip=slip, **{**V, **kw}); return (n1, p1, r1, W), (n2, p2, r2, H)
