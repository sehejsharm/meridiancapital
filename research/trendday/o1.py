import sys; sys.path.insert(0, "/lab/edge")
from idx import *
from legs import *
C = Ctx(VAL + "/store_all", "NIFTY", "2021-05-24", "2026-05-27"); S = C.S; q = S.lot; st = S.step
I = Idx(*nifty()); zi = {d: I.c[a, 354] / I.pc[a] - 1 for a, d in enumerate(I.days)}; ti = {d: I.typ[a, 354] for a, d in enumerate(I.days)}
exp = {}                                                       # (expiry ordinal, day) -> block
for b in S.blocks: exp[(int(S.dord[b[0]]) + int(b[2]), int(b[0]))] = b
print("NIFTY design years: bought at the close of 15:09, sold at the close of 09:16 the next session, real prices, rupees a lot after costs"); print(HEAD)
dd = C.days
def trade(d, side, itm, amin, amax):
    n = d + 1
    if n >= len(S.days) or S.days[n].astype(str) > "2026-05-27": return np.nan
    B = S.blocks[S.b0[d]:S.b0[d + 1]]; B = B[(B[:, 2] >= amin) & (B[:, 2] <= amax)]
    if not len(B): return np.nan
    b = B[B[:, 2].argmin()]; e = int(S.dord[d]) + int(b[2]); g = exp.get((e, n))
    if g is None: return np.nan
    r = S.d0[d] + 354
    if r >= S.d0[d + 1] or S.m[r] != 909: return np.nan
    K = int(np.floor(S.x[r, 3] / 100.0 / st + .5) * st) - side * itm * st; j, h = (K - b[3]) // st, (K - g[3]) // st
    if not (0 <= j < b[4] and 0 <= h < g[4]): return np.nan
    c0, c1 = int(b[5] + 2 * j + (0 if side > 0 else 1)), int(g[5] + 2 * h + (0 if side > 0 else 1)); a = S.p[c0, 340:355, 3]; a = a[a >= 0]; z = S.p[c1, 0:3, 3]; z = z[z >= 0]
    if not len(a) or not len(z): return np.nan
    sl = .30 if itm <= 2 else .90; return float(E.net(a[-1] / 100.0, (S.p[c1, 1, 3] if S.p[c1, 1, 3] >= 0 else z[0]) / 100.0, sl, q))
mv = np.array([zi.get(str(x), np.nan) for x in C.date[dd]]); ty = np.array([ti.get(str(x), np.nan) for x in C.date[dd]]); zz = mv / ty
for nm, w, sd in (("up > 1x: buy calls", zz > 1, 1), ("up > 1.5x: buy calls", zz > 1.5, 1), ("any up day: buy calls", zz > 0, 1), ("every night: buy calls", zz > -99, 1), ("down > 1x: buy puts", zz < -1, -1)):
    for lab, a_, b_ in (("2-8 days", 2, 8), ("9-35 days", 9, 35)):
        for itm in (2, 8):
            v = np.array([trade(d, sd, itm, a_, b_) if k else np.nan for d, k in zip(dd, w)]); line(f"{nm}, {lab}, {itm} ITM", v, dd, C) if np.isfinite(v).sum() > 30 else None
