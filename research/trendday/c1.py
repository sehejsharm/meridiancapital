import sys; sys.path.insert(0, "/lab/edge")
from legs import *
sym = sys.argv[1]; first, last = {"NIFTY": ("2021-05-24", "2026-05-27"), "SENSEX": ("2023-08-01", "2026-05-27")}[sym]
C = Ctx(VAL + "/store_all", sym, first, last); S = C.S; sl = {"NIFTY": .20, "SENSEX": .60}[sym]; q = S.lot * 2; st = S.step
P = S.p; cache = {}
def path(c):
    if c not in cache: cache[c] = ffill(np.array(P[c:c + 1, :, 3]))[0] / 100.0
    return cache[c]
def struct(d, k0, dmin, dmax, short, wing):
    """sold: call short strikes above, put short strikes below the money; bought: wing further. -> per-minute value of the sold package minus the bought one, leg prices"""
    B = S.blocks[S.b0[d]:S.b0[d + 1]]; B = B[(B[:, 2] >= dmin) & (B[:, 2] <= dmax)]
    if not len(B): return None
    b = B[B[:, 2].argmin()]; r = S.d0[d] + k0
    if r >= S.d0[d + 1] or S.m[r] != 555 + k0: return None
    atm = int(np.floor(S.x[r, 3] / 100.0 / st + .5) * st); out = []
    for K, cp, z in ((atm + short * st, 0, -1), (atm - short * st, 1, -1), (atm + (short + wing) * st, 0, 1), (atm - (short + wing) * st, 1, 1)):
        if z > 0 and wing == 0: continue
        j = (K - b[3]) // st
        if j < 0 or j >= b[4]: return None
        f = path(int(b[5] + 2 * j + cp))
        if not np.isfinite(f[k0]): return None
        out.append((z, f))
    return out
def cost(e, x, z):                                              # rupees a leg for q units, slippage included
    e2, x2 = max(e + z * sl, .05), max(x - z * sl, .05); buy, sell = (e2, x2) if z > 0 else (x2, e2); b, v = buy * q, sell * q; ex, sb = (b + v) * .0003503, (b + v) * 1e-6
    return v - b - (40 + ex + sb + b * .00003 + v * E.STT + .18 * (40 + ex + sb))
print(sym, "design years | sell both sides near the money, buy protection further out; points gross, rupees a lot net at 2 lots")
print(f"{'entry':>6s} {'expiry':>7s} {'sold':>5s} {'wing':>5s} {'days':>5s} {'credit':>7s} {'gross pts':>9s} {'% of credit':>11s} {'t gross':>8s} | {'net Rs/lot':>10s} {'SD':>6s} {'t net':>6s} {'1st':>6s} {'2nd':>6s}")
for k0 in (15, 59, 119):
    for lab, a, b in (("0", 0, 0), ("1", 1, 1), ("2-6", 2, 6)):
        for short, wing in ((0, 0), (0, 4), (0, 8), (2, 4), (4, 4)):
            G, N, CR, D = [], [], [], []
            for d in C.days:
                L = struct(d, k0, a, b, short, wing)
                if L is None: continue
                g = sum(z * (f[354] - f[k0]) for z, f in L); G.append(g); N.append(sum(cost(f[k0], f[354], z) for z, f in L) / 2); CR.append(-sum(z * f[k0] for z, f in L)); D.append(d)
            G, N, CR, D = map(np.array, (G, N, CR, D)); 
            if len(G) < 40: continue
            e = C.date[D] < SPLIT; tt = lambda x: x.mean() / x.std(ddof=1) * len(x) ** .5 if len(x) > 5 else np.nan
            print(f"{(555+k0+1)//60:3d}:{(555+k0+1)%60:02d} {lab:>7s} {short:5d} {wing:5d} {len(G):5d} {CR.mean():7.0f} {G.mean():+9.2f} {G.sum()/CR.sum():+11.1%} {tt(G):8.2f} | {N.mean():+10.0f} {N.std():6.0f} {tt(N):6.2f} {tt(N[e]):6.2f} {tt(N[~e]):6.2f}")
