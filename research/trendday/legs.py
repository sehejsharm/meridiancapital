"""Other option structures on given entries, real prices. A leg is (type, strikes, size): type "with" = the option that gains when the trade is right
(call after an up-breakout), "vs" = the other one; strikes = how many strikes out of the money (minus = in the money); size +1 bought, -1 sold."""
import sys; sys.path.insert(0, "/lab/val"); sys.path.insert(0, "/lab/edge")
from entry import *
from newdata import chance
def ffill(a):
    a = a.astype(float); a[a < 0] = np.nan; return pd.DataFrame(a.T).ffill().to_numpy().T
class Legs:
    def __init__(s, C): s.C, s.S = C, C.S
    def pick(s, day, i, side, legs, dmin=2, dmax=6):
        """contracts and entry prices for one trade; None when a leg is not in the data or has not traded in the last 5 minutes"""
        S = s.S; B = S.blocks[S.b0[day]:S.b0[day + 1]]; B = B[(B[:, 2] >= dmin) & (B[:, 2] <= dmax)]
        if not len(B): return None
        q = B[B[:, 2].argmin()]; spot = S.x[i, 3] / 100.0; atm = int(np.floor(spot / S.step + .5) * S.step); k0 = S.m[i] - 555; out = []
        for typ, n, z in legs:
            call = (side > 0) == (typ == "with"); K = atm + (1 if call else -1) * n * S.step; j = (K - q[3]) // S.step
            if j < 0 or j >= q[4]: return None
            c = q[5] + 2 * j + (0 if call else 1); w = np.array(S.p[c, max(0, k0 - 4):k0 + 1, 3])
            if (w >= 0).sum() == 0: return None
            out.append((int(c), z))
        return out
    def run(s, days, F, W, X, legs, slip, late=0):
        """entry rows F, sides W, exit rows X -> rupees a lot after costs, credit(+)/debit(-) in points, one row a day (nan = no trade)"""
        S = s.S; n = len(days); net = np.full(n, np.nan); cr = np.full(n, np.nan); q = S.lot
        for a in range(n):
            if W[a] == 0 or X[a] <= F[a]: continue
            L = s.pick(days[a], F[a], W[a], legs)
            if L is None: continue
            k0, k1 = S.m[F[a]] - 555, S.m[X[a]] - 555; tot = 0.0; cre = 0.0; prem = 0.0
            for c, z in L:
                f = ffill(np.array(S.p[c:c + 1, :, 3]))[0]; e, x = f[min(374, k0 + late)] / 100.0, f[min(374, k1)] / 100.0
                e2, x2 = (e + z * slip), (x - z * slip); e2, x2 = max(e2, .05), max(x2, .05)
                buy, sell = (e2, x2) if z > 0 else (x2, e2); b, v = buy * q, sell * q; ex, sb = (b + v) * .0003503, (b + v) * 1e-6
                tot += v - b - (40 + ex + sb + b * .00003 + v * E.STT + .18 * (40 + ex + sb)); cre -= z * e
            net[a] = tot; cr[a] = cre
        return net, cr
def line(name, v, days, C, unit=1.0, wk=None):
    ok = np.isfinite(v); x = v[ok]; d = C.date[days[ok]]; late = d >= SPLIT
    w = np.maximum(x, 0).sum(); l = -np.minimum(x, 0).sum(); cu = x.cumsum(); dd = (np.maximum.accumulate(np.r_[0, cu]) - np.r_[0, cu]).max()
    print(f"{name:46s} {len(x):5d} {x.mean():+7.0f} {x.std(ddof=1):6.0f} {t(x):5.2f} {t(x[~late]) if (~late).sum()>5 else np.nan:6.2f} {t(x[late]) if late.sum()>5 else np.nan:6.2f} {w/l:5.2f} {(x>0).mean():4.0%} {x.sum()/1e3:7.0f}k {dd/1e3:5.0f}k  " + " ".join(f"{x[np.char.startswith(d, y)].sum()/1e3:+5.0f}" for y in ("2021","2022","2023","2024","2025","2026")))
HEAD = f"{'':46s} {'n':>5s} {'avg Rs':>7s} {'SD':>6s} {'t':>5s} {'1st':>6s} {'2nd':>6s} {'PF':>5s} {'won':>4s} {'total':>8s} {'fall':>6s}   by year, thousands"
