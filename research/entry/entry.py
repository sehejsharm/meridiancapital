"""Entry ideas of PLAN_v25.md on the compiled v24 exits. Everything a condition reads is known at the close of the minute it acts on."""
import gzip, json, os, sys, bisect
from datetime import date
sys.path.insert(0, "/lab/val/code")
import numpy as np, pandas as pd, engine2 as E
VAL = "/lab/val"; SPLIT = "2024-03-22"; REAL = dict(START=614, CUT=839)
SLIPS = {"NIFTY": .30, "BANKNIFTY": 1.0, "SENSEX": 1.0}

def vix():
    out = {}
    for f in sorted(os.listdir(VAL + "/raw/vix")):
        b = open(VAL + "/raw/vix/" + f, "rb").read(); a = json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
        c = [np.cumsum(np.r_[v[0], -np.array(v[1:], dtype=np.int64)]) for v in a[:5]]
        for i, t in enumerate(c[0]): out[date.fromordinal(719163 + int((t / 1000 + 19800) // 86400)).isoformat()] = c[4][i] / 100
    return out

def roll(v, n, f):                                     # over the n values BEFORE each row
    return getattr(pd.Series(v).shift(1).rolling(n), f)().to_numpy()

class Ctx:
    """One market: rows are index minutes. days = the days with option prices that may be used."""
    def __init__(self, store, sym="NIFTY", first=None, last=None, stocks=False):
        S = self.S = E.Store(store, sym); self.sym = sym; self.slip = SLIPS[sym]
        self.base = dict(REAL) if sym == "NIFTY" else dict(REAL, PMAX=1e9)
        self.c = S.x[:, 3].astype(float); self.m = S.m; self.day = S.day; self.date = S.days.astype(str)
        d = np.flatnonzero(S.has); s = self.date[d]; k = np.ones(len(d), bool)
        if first: k &= s >= first
        if last: k &= s <= last
        self.days = d[k]
        self.hi, self.lo = roll(self.c, 90, "max"), roll(self.c, 90, "min")
        self.brk = np.where(self.c > self.hi, 1, np.where(self.c < self.lo, -1, 0))
        self.win = (self.m >= 614) & (self.m < 839)
        self.o0 = S.x[S.d0[:-1].clip(max=len(self.c) - 1), 0].astype(float)[self.day]          # the day's first price
        self.stk = None
        if stocks: self._stocks()
    def _stocks(self):
        z = np.load(VAL + "/stk.npz"); dn = {d: i for i, d in enumerate(z["days"])}
        self.sd = np.array([dn.get(d, -1) for d in self.date]); C, V = z["C"], z["V"]
        self.sdays = z["days"]; n = C.shape[1] * 375
        F = pd.DataFrame(C.reshape(len(C), n).T).ffill(limit=30).to_numpy()                      # (minute, stock)
        up = np.full((n, 3), np.nan, np.float32); dnw = up.copy()
        base = np.repeat(C[:, :, 0].T, 375, axis=0)                                              # each stock's first minute close
        def share(a, b):
            ok = np.isfinite(a) & np.isfinite(b); t = ok.sum(1); t = np.where(t >= 30, t, np.nan)
            return ((a > b) & ok).sum(1) / t, ((a < b) & ok).sum(1) / t
        up[:, 0], dnw[:, 0] = share(F, base)
        up[90:, 1], dnw[90:, 1] = share(F[90:], F[:-90])
        P = pd.DataFrame(F).shift(1).rolling(90, min_periods=60)
        up[:, 2], dnw[:, 2] = share(F, P.max().to_numpy())[0], share(F, P.min().to_numpy())[1]
        tv = np.nansum(C * V, axis=0).cumsum(1)                                                   # traded value since 09:15 (day, minute)
        full = np.isfinite(C[:, :, 374]).sum(0) >= 30; ref = np.full_like(tv, np.nan)
        good = np.flatnonzero(full)
        for j, i in enumerate(good):
            if j >= 14: ref[i] = tv[good[j - 14:j]].mean(0)
        self.busy_ = tv / ref
        self.up_, self.dn_ = up.reshape(-1, 375, 3), dnw.reshape(-1, 375, 3)
        self.stk = True
    def rowstk(self, a):                                                                         # a (stock day, minute, ...) array on this market's rows
        sd = self.sd[self.day]; k = (self.m - 555).clip(0, 374); out = np.full((len(self.m),) + a.shape[2:], np.nan)
        ok = (sd >= 0) & (self.m < 930); out[ok] = a[sd[ok], k[ok]]; return out
    def typical(self, k=14):
        """Mean size of the move since 09:15 at the same minute over the last k sessions."""
        if not hasattr(self, "_typ"):
            nd = len(self.date); A = np.full((nd, 376), np.nan); A[self.day, (self.m - 555).clip(0, 375)] = np.abs(self.c / self.o0 - 1)
            A = pd.DataFrame(A.T).ffill().to_numpy().T
            self._typ = pd.DataFrame(A).shift(1).rolling(k).mean().to_numpy()[self.day, (self.m - 555).clip(0, 375)]
        return self._typ
    def dayrange(self):
        if not hasattr(self, "_dr"):
            g = pd.Series(self.c).groupby(self.day); self._dr = (g.cummax().groupby(self.day).shift(1).to_numpy(), g.cummin().groupby(self.day).shift(1).to_numpy())
        return self._dr
    def evening(self):
        if not hasattr(self, "_ev"):
            V = vix(); ds = sorted(V); v = np.array([V[d] for d in ds]); rk = np.full(len(v), np.nan)
            for i in range(249, len(v)): rk[i] = (v[i - 249:i + 1] < v[i]).mean()
            j = np.array([bisect.bisect_left(ds, d) - 1 for d in self.date]); self._ev = (v[j], rk[j])
        return self._ev
    # one condition -> (allowed for a call, allowed for a put), one flag a row
    def cond(self, name, x):
        c = self.c
        if name in ("B1", "B2", "B3"):
            j = int(name[1]) - 1; return self.rowstk(self.up_[:, :, j]) >= x, self.rowstk(self.dn_[:, :, j]) >= x
        if name == "B4": k = self.rowstk(self.busy_) >= x; return k, k
        if name == "Q1": k = (self.evening()[0] > x)[self.day]; return k, k
        if name == "Q2": k = (self.evening()[1] >= x)[self.day]; return k, k
        if name == "N1": t = self.typical() * x; r = c / self.o0 - 1; return r >= t, -r >= t
        if name == "D1": h, l = self.dayrange(); return c > h, c < l
        if name == "S1":
            k = int(x); s = pd.Series(c); a = s.rolling(k).mean().to_numpy(); return a > s.shift(k).rolling(90).max().to_numpy(), a < s.shift(k).rolling(90).min().to_numpy()
        if name == "S2": return c > self.hi * (1 + x / 100), c < self.lo * (1 - x / 100)
        raise KeyError(name)
    def entries(self, conds=(), brk=None, win=None, days=None):
        """First minute of each day where the breakout and every condition hold: (row or 0, side or 0) per day."""
        b = self.brk if brk is None else brk; w = self.win if win is None else win
        up, dn = (b == 1) & w, (b == -1) & w
        for u, d in conds: up, dn = up & u, dn & d
        days = self.days if days is None else days
        r = np.flatnonzero(up | dn); dd, i = np.unique(self.day[r], return_index=True); F = np.zeros(len(self.date), int); F[dd] = r[i]
        F = F[days]; return F, np.where(F > 0, np.where(up[F], 1, -1), 0)
    def run(self, F, W, days=None, lots=1, **kw):
        days = self.days if days is None else days
        r = E.run(self.S, E.cfg(**{**self.base, **kw}), days=days, fi=np.where(W != 0, F, 0), fs=W)
        ok = (r["fail"] == 0) & (W != 0); n = np.zeros(len(days)); p = np.full(len(days), np.nan)
        q = self.S.lot * lots; n[ok] = E.net(r["entry"][ok], r["exit"][ok], self.slip, q) / lots; p[ok] = n[ok] / (r["entry"][ok] * self.S.lot)
        r["ok"] = ok; return n, p, r

def t(p):
    p = np.asarray(p); p = p[np.isfinite(p)]; return p.mean() / p.std(ddof=1) * len(p) ** .5 if len(p) > 2 else np.nan
