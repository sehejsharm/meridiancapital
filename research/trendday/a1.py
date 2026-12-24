import sys; sys.path.insert(0, "/lab/edge")
from idx import *
S = Idx(*nifty()); D = ~S.judged; print("sessions", S.n, S.days[0], S.days[-1], "| may be looked at:", D.sum(), "| locked:", S.judged.sum()); P = ("2015-17", "2018-21", "21-Mar 24", "Mar 24-26")
hm = lambda k: f"{(555+k)//60}:{(555+k)%60:02d}"
print("\nNIFTY from a clock time to 15:10 in the direction it has moved since yesterday's close, basis points (1 bp = 2.4 points at 24,000)")
print(f"{'at':>6s} {'move >=':>8s} {'days':>5s} {'gain':>6s} {'t':>5s}  " + "  ".join(f"{p:>10s}" for p in P))
for k in (29, 59, 89, 119, 149, 179, 209, 239, 269, 299, 314):
    r = S.c[:, k] / S.pc - 1; f = S.fwd(k) * np.sign(r) * 1e4
    for q in (0, 1.0, 1.5, 2.0):
        w = D & (np.abs(r) >= q * S.typ[:, k]) & np.isfinite(f) & np.isfinite(S.typ[:, k]); print(f"{hm(k+1):>6s} {q:8.1f} {w.sum():5d} {f[w].mean():+6.1f} {tstat(f[w]):5.2f}  " + "  ".join(f"{f[w & (S.period == p)].mean():+10.1f}" for p in range(4)))
