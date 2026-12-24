import sys; sys.path.insert(0, "/lab/edge")
from trend import *
Ts = {k: Trend(*v) for k, v in MK.items()}; V = dict(own=False, back=None); vix_, dmax = float(sys.argv[1]), int(sys.argv[2])
def run(t0, q, slip=1.0, **kw):
    P, N, D, K = [], [], [], []
    for k, T in Ts.items():
        F, W = T.entry(q=q, t0=t0); W = np.where(T.evn[T.days] > vix_, W, 0); n, p, r = T.run(F, W, slip=T.C.slip * slip, DMAX=dmax, **{**V, **kw}); ok = np.isfinite(p); P.append(p[ok]); N.append(n[ok]); D.append(T.C.date[T.days][ok]); K.append(np.full(ok.sum(), k))
    return map(np.concatenate, (P, N, D, K))
TT = (644, 659, 674, 689, 704, 719, 734, 749, 764); QQ = (1.25, 1.5, 1.75, 2.0, 2.25); A = np.zeros((len(TT), len(QQ), 4))
for i, t0 in enumerate(TT):
    for j, q in enumerate(QQ):
        p, n, d, k = run(t0, q); A[i, j] = t(p), 100 * p.mean(), len(p), t(p[k == "N"])
print(f"== VIX above {vix_:.0f}, contracts 2 to {dmax} days: t of the average trade, all four sets (average %, trades; t on NIFTY)"); print("            " + "  ".join(f"{q:>24}" for q in QQ))
for i, t0 in enumerate(TT): print(f"  from {(t0+1)//60}:{(t0+1)%60:02d} " + "  ".join(f"{A[i,j,0]:5.2f} ({A[i,j,1]:+4.1f}%,{int(A[i,j,2]):4d};{A[i,j,3]:5.2f})" for j in range(len(QQ))))
