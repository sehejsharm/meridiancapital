import sys; sys.path.insert(0, "/lab/edge")
from idx2 import *
from newdata import chance
def walk(S, q=1.75, k0=164, k1=283, back=.7 * 1.75, end=354):                  # k0: the 11:59 candle is minute 164, known at 12:00
    z = (S.c / S.pc[:, None] - 1) / S.typ; f = np.full(S.n, np.nan); g = f.copy()
    for d in range(S.n):
        a = np.flatnonzero(np.abs(z[d, k0:k1 + 1]) >= q)
        if not len(a): continue
        k = k0 + a[0]; s = np.sign(z[d, k]); e = S.c[d, k + 1]; b = np.flatnonzero(s * z[d, k + 1:end] < back); x = k + 2 + b[0] if len(b) else end; f[d] = s * (S.c[d, x] / e - 1) * 1e4; g[d] = s * (S.c[d, end] / e - 1) * 1e4
    return f, g
def brk(S, k0=59, k1=283, end=354):
    f = np.full(S.n, np.nan); H = np.full((S.n, 375), np.nan); L = H.copy(); x = pd.Series(S.c.ravel()); hi = x.shift(1).rolling(90).max().to_numpy().reshape(S.n, 375); lo = x.shift(1).rolling(90).min().to_numpy().reshape(S.n, 375)
    for d in range(1, S.n):
        u, v = S.c[d, k0:k1 + 1] > hi[d, k0:k1 + 1], S.c[d, k0:k1 + 1] < lo[d, k0:k1 + 1]; a = np.flatnonzero(u | v)
        if len(a): k = k0 + a[0]; f[d] = (1 if u[a[0]] else -1) * (S.c[d, end] / S.c[d, k + 1] - 1) * 1e4
    return f
N, B = Idx(*older("NIFTY", "2008-01-01", "2014-12-31")), Idx(*older("BANKNIFTY", "2010-01-01", "2014-12-31"))
def show(nm, parts):
    x = np.concatenate([f[np.isfinite(f)] for S, f in parts]); w = np.concatenate([S.wk[np.isfinite(f)] for S, f in parts]); c, z = chance(x, w); print(f"  {nm:52s} {len(x):5d} trades {x.mean():+6.1f} bp  SD {x.std():4.0f}  t {tstat(x):5.2f}  95% range {z[0]:+.1f} to {z[1]:+.1f}  chance above zero {c:.1%}")
print("sessions: NIFTY", N.n, N.days[0], N.days[-1], "| BANKNIFTY", B.n, B.days[0], B.days[-1]); (fn, gn), (fb, gb) = walk(N), walk(B)
print("TREND DAY, as fixed"); show("NIFTY 2008-2014  <- judged", [(N, fn)]); show("both indices  <- judged", [(N, fn), (B, fb)]); show("BANKNIFTY 2010-2014", [(B, fb)]); show("NIFTY, held to 15:09", [(N, gn)]); show("BANKNIFTY, held to 15:09", [(B, gb)])
for y in range(2008, 2015):
    k = (N.year == str(y)) & np.isfinite(fn); print(f"     {y}: NIFTY {k.sum():3d} trades {fn[k].mean():+6.1f} bp")
print("v24's breakout, to 15:09 (shown, not judged)"); bn, bb = brk(N), brk(B); show("NIFTY 2008-2014", [(N, bn)]); show("BANKNIFTY 2010-2014", [(B, bb)]); show("both", [(N, bn), (B, bb)])
