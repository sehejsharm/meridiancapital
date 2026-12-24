import sys; sys.path.insert(0, "/lab/edge")
from idx import *
S = Idx(*nifty()); D = ~S.judged; r = S.c / S.pc[:, None] - 1; z = r / S.typ; P = ("2015-17", "2018-21", "21-Mar24", "Mar24-26"); hm = lambda k: f"{(555+k)//60}:{(555+k)%60:02d}"
s = np.load(VAL + "/stk.npz"); C_, V_ = s["C"], s["V"]; dn = {d: i for i, d in enumerate(s["days"].astype(str))}; vol = np.nansum(V_, axis=0) if False else None
sh = np.nansum(V_.astype(float), axis=0).cumsum(1); full = np.isfinite(C_[:, :, 374]).sum(0) >= 30; ref = np.full_like(sh, np.nan); g = np.flatnonzero(full)
for j, i in enumerate(g):
    if j >= 20: ref[i] = sh[g[j - 20:j]].mean(0)
b_ = sh / ref; B = np.full((S.n, 375), np.nan)
for a, d in enumerate(S.days):
    if d in dn and full[dn[d]]: B[a] = b_[dn[d]]
def first(ok, k0, k1): a = ok[:, k0:k1 + 1]; hit = a.any(1); return np.where(hit, a.argmax(1) + k0, -1)
def pnl(k, sd, back, end=354):
    out = np.full(S.n, np.nan)
    for d in np.flatnonzero(k >= 0):
        x = k[d]; path = sd[d] * (S.c[d, x + 1:end + 1] / S.c[d, x + 1] - 1); j = len(path) - 1; b = np.flatnonzero(sd[d] * z[d, x + 1:end + 1] < back); j = min(j, b[0] + 1) if len(b) else j; out[d] = path[j] * 1e4
    return out
def show(nm, f, w):
    w = w & np.isfinite(f); x = f[w]; print(f"  {nm:34s} {w.sum():5d} {x.mean():+6.1f} {x.std():4.0f} {tstat(x):5.2f}  net of 2.5: {tstat(x-2.5):5.2f}   " + "  ".join(f"{f[w & (S.period == p)].mean():+8.1f}" for p in range(4)))
print("INDEX, points of a basis; exit when the move shrinks below 0.8 q, else 15:10.  " + "  ".join(P)); 
for k0, q in ((89, 1.5), (149, 1.5), (149, 2.0), (209, 1.5)):
    ok = np.abs(z) >= q; k = np.where(D, first(ok, k0, 285), -1); sd = np.array([np.sign(z[d, x]) if x >= 0 else 0 for d, x in enumerate(k)]); f = pnl(k, sd, .8 * q); bb = np.array([B[d, x] if x >= 0 else np.nan for d, x in enumerate(k)])
    print(f"from {hm(k0+1)}, q {q}"); show("all", f, k >= 0); show("volume known", f, np.isfinite(bb))
    for lo, hi in ((0, .85), (.85, 1), (1, 1.15), (1.15, 1.35), (1.35, 9)): show(f"shares traded {lo}-{hi} x usual", f, (bb >= lo) & (bb < hi))
    for lo, hi in ((0, 12), (12, 14), (14, 17), (17, 22), (22, 99)): show(f"VIX evening before {lo}-{hi}", f, (S.vix > lo) & (S.vix <= hi))
print("\nOVERNIGHT: close 15:09 -> next day's 09:16 close, basis points, all design days (both days)")
nx = np.r_[S.c[1:, 0], np.nan] / S.c[:, 354] - 1; nx30 = np.r_[S.c[1:, 14], np.nan] / S.c[:, 354] - 1; w0 = D & np.r_[D[1:], False]; zc = z[:, 354]
for nm, w in (("all nights", w0), ("after a day up > 1x", w0 & (zc > 1)), ("up > 1.5x", w0 & (zc > 1.5)), ("up 0..1x", w0 & (zc > 0) & (zc <= 1)), ("down 0..1x", w0 & (zc < 0) & (zc >= -1)), ("down > 1x", w0 & (zc < -1)), ("down > 1.5x", w0 & (zc < -1.5))):
    show(nm, nx * 1e4, w)
