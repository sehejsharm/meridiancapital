import sys; sys.path.insert(0, "/lab/edge")
from idx import *
S = Idx(*nifty()); D = ~S.judged; r = S.c / S.pc[:, None] - 1; z = r / S.typ; hm = lambda k: f"{(555+k)//60}:{(555+k)%60:02d}"
def first(z, k0, k1, q):                                       # first minute k0..k1 with |z| >= q
    a = np.abs(z[:, k0:k1 + 1]) >= q; hit = a.any(1); return np.where(hit, a.argmax(1) + k0, -1)
def pnl(k, sd, end=354, stop=None):
    out = np.full(S.n, np.nan)
    for d in np.flatnonzero(k >= 0):
        e = S.c[d, k[d] + 1]; path = sd[d] * (S.c[d, k[d] + 1:end + 1] / e - 1); j = len(path) - 1
        if stop is not None:
            b = np.flatnonzero(stop(d, k[d]));                 # exit the minute after the rule turns against the trade
            if len(b): j = min(j, b[0] + 1)
        out[d] = path[j] * 1e4
    return out
def back(q):                                                   # the move since yesterday's close has shrunk below q x typical
    return lambda d, k: (np.sign(z[d, k]) * z[d, k + 1:355]) < q
print("NIFTY index, first minute from 'from' to 14:00 with a move since yesterday's close of at least q x typical; basis points to 15:10 or to the exit")
print(f"{'from':>6s} {'q':>5s} {'exit':>8s} {'days':>5s} {'gain':>6s} {'SD':>5s} {'t':>5s}   " + "  ".join(f"{p:>9s}" for p in ("2015-17", "2018-21", "21-Mar24", "Mar24-26")))
for k0 in (59, 89, 119, 149, 179, 209):
    for q in (1.0, 1.5, 2.0, 2.5):
        k = first(z, k0, 285, q); k = np.where(D, k, -1); sd = np.array([np.sign(z[d, x]) if x >= 0 else 0 for d, x in enumerate(k)])
        for nm, st in (("close", None), ("back 0.5q", back(.5 * q)), ("back 0.8q", back(.8 * q))):
            f = pnl(k, sd, stop=st); w = np.isfinite(f); print(f"{hm(k0+1):>6s} {q:5.1f} {nm:>9s} {w.sum():5d} {f[w].mean():+6.1f} {f[w].std():5.0f} {tstat(f[w]):5.2f}   " + "  ".join(f"{f[w & (S.period == p)].mean():+9.1f}" for p in range(4)))
