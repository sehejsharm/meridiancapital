import sys; sys.path.insert(0, "/lab/val")
import run4
from run4 import *
from noise import noise, fall
N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-04-08"); dn = {d: i for i, d in enumerate(z["days"])}; N.sd = np.array([dn.get(d, -1) for d in N.date])
C = run4.model("2021-04-01", "2026-04-08")
def both(tag, eN, eC):
    pn = N.run(*eN); pc = C.run(*eC)[0]; A = dict(zip(N.date[N.days], zip(pn[1], pn[2]["iv"], pn[2]["entry"], eN[0]))); B = dict(zip(C.date[C.days], pc)); k = [d for d in A if d in B and np.isfinite(A[d][0]) and np.isfinite(B[d])]
    a, b = np.array([A[d][0] for d in k]), np.array([B[d] for d in k]); print(f"{tag:12s} same days {len(k):4d}: real {100*a.mean():+5.2f}%  formula {100*b.mean():+5.2f}%  correlation {np.corrcoef(a,b)[0,1]:.2f} | all real days {np.isfinite(pn[1]).sum()} {100*np.nanmean(pn[1]):+.2f}%, all formula days {np.isfinite(pc).sum()} {100*np.nanmean(pc):+.2f}%")
    b_, mv, i = features(N, eN[0], eN[1]); ok = pn[2]["ok"] & np.isfinite(pn[2]["iv"]) & np.isfinite(b_) & np.isfinite(mv); fit = np.exp(design(b_, mv, i, evening(N.date[N.days]))[ok] @ W_); q = pn[2]["iv"][ok] / fit; w = eN[1][ok]
    print(f"             real entry volatility over the formula's: calls {np.median(q[w>0]):.2f}, puts {np.median(q[w<0]):.2f}"); return
both("v24", N.entries(), C.entries()); both("noise 1.5", noise(N), noise(C)); both("noise 1.25", noise(N, 1.25), noise(C, 1.25))
# is it the days? the formula on every session (4 days to expiry), split by how many days the real contract had left
import run5
B, d = run5.B, run5.dB; p, _ = B.run(*noise(B, days=d), d); p0, _ = B.run(*B.entries(days=d), d); has = {}
al = np.unique(N.S.blocks[:, 1])
for i in d:
    o = date.fromisoformat(B.date[i]).toordinal(); e = al[al >= o]; e2 = al[al >= o + 2]; has[i] = int(e2[0] - o) if len(e2) else -1
q = np.array([has[i] for i in d])
for nm, k in (("2-6 days left (tradable)", (q >= 2) & (q <= 6)), ("7-8 days left (skipped by v24)", (q >= 7) & (q <= 8))): print(f"formula, {nm}: noise {np.isfinite(p[k]).sum()} trades {100*np.nanmean(p[k]):+.2f}% t {t(p[k]):.2f}; v24 {np.isfinite(p0[k]).sum()} trades {100*np.nanmean(p0[k]):+.2f}% t {t(p0[k]):.2f}")
