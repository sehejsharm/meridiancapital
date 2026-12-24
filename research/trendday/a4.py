import sys; sys.path.insert(0, "/lab/edge")
from idx2 import *
from numba import njit
@njit(cache=True)
def walk(c, z, use, k0, k1, q, back, end):
    n = len(c); out = np.full(n, np.nan)
    for d in range(n):
        if not use[d]: continue
        for k in range(k0, k1 + 1):
            a = z[d, k]
            if a == a and abs(a) >= q:
                s = 1.0 if a > 0 else -1.0; e = c[d, k + 1]; x = end
                for j in range(k + 1, end):
                    if s * z[d, j] < back: x = j + 1; break
                out[d] = s * (c[d, x] / e - 1) * 1e4; break
    return out
S1, S2 = Idx(*nifty()), Idx(*bank()); T0 = (59, 89, 104, 119, 134, 149, 164, 179, 209); Q = (1.0, 1.25, 1.5, 1.75, 2.0); BK = (-99, .5, .7, .8, .9, 1.0); res = {}
for nm, S in (("NIFTY", S1), ("BANKNIFTY", S2)):
    z = (S.c / S.pc[:, None] - 1) / S.typ; use = ~closed(S.days); print(nm, "open days", use.sum(), S.days[use][0], S.days[use][-1]); R = np.zeros((len(T0), len(Q), len(BK), 3))
    for i, k0 in enumerate(T0):
        for j, q in enumerate(Q):
            for b, bk in enumerate(BK):
                f = walk(S.c, z, use, k0, 285, q, bk * q if bk > 0 else -99., 354); w = np.isfinite(f); R[i, j, b] = tstat(f - 2.5), f[w].mean(), w.sum()
    res[nm] = R
M = (res["NIFTY"][..., 0] + res["BANKNIFTY"][..., 0]) / 2; hm = lambda k: f"{(555+k+1)//60}:{(555+k+1)%60:02d}"
print("mean of the two t values, net of 2.5 basis points a trade; columns: threshold q; blocks: exit when the move falls below x q")
for b, bk in enumerate(BK):
    print(f"  exit {'at 15:10 only' if bk < 0 else f'below {bk} q'}:   " + "  ".join(f"q {q:4.2f}" for q in Q))
    for i, k0 in enumerate(T0): print(f"    from {hm(k0)}:   " + "  ".join(f"{M[i, j, b]:6.2f}" for j in range(len(Q))))
P = np.pad(M, ((1, 1), (1, 1), (1, 1)), mode="edge"); A = sum(P[1 + a:P.shape[0] - 1 + a, 1 + b:P.shape[1] - 1 + b, 1 + c:P.shape[2] - 1 + c] for a in (-1, 0, 1) for b in (-1, 0, 1) for c in (-1, 0, 1)) / 27
o = np.dstack(np.unravel_index(np.argsort(-A.ravel())[:8], A.shape))[0]; print("best neighbourhoods (mean of 27 settings around each):")
for i, j, b in o: print(f"   from {hm(T0[i])}, q {Q[j]}, exit {BK[b]}: neighbourhood {A[i, j, b]:.2f}, itself {M[i, j, b]:.2f}; NIFTY {res['NIFTY'][i, j, b, 1]:+.1f} bp on {int(res['NIFTY'][i, j, b, 2])} days (t gross-2.5 {res['NIFTY'][i, j, b, 0]:.2f}), BANKNIFTY {res['BANKNIFTY'][i, j, b, 1]:+.1f} bp on {int(res['BANKNIFTY'][i, j, b, 2])} (t {res['BANKNIFTY'][i, j, b, 0]:.2f})")
