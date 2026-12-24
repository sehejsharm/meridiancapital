"""2015-2020: NIFTY's and the stocks' real minutes, option prices from a formula whose volatility is fitted on real trades of 2021-2026
(so that a busy or moving morning costs more, as it does in reality). The judged days of 2017-2020 are left out."""
import sys, time; sys.path.insert(0, "/lab/val"); t0 = time.time()
from entry import *
import duckdb
from numba import njit, prange
z = np.load(VAL + "/stk.npz"); good = np.flatnonzero(np.isfinite(z["C"][:, :, 374]).sum(0) >= 30)
sh = np.nansum(z["V"], axis=0).cumsum(1).astype(float); tv = np.nansum(z["C"] * z["V"], axis=0).cumsum(1).astype(float)
def ratio(a, k):
    ref = np.full_like(a, np.nan)
    for j, i in enumerate(good):
        if j >= k: ref[i] = a[good[j - k:j]].mean(0)
    return a / ref
BUSY = {(nm, k): ratio(a, k) for nm, a in (("value", tv), ("shares", sh)) for k in (14, 20)}

@njit(parallel=True, cache=True)
def grid(x, m, d0, k0, n, step, base, iv, dte, p):
    for d in prange(len(k0)):
        if n[d] == 0: continue
        for r in range(d0[d], d0[d + 1]):
            j = m[r] - 555
            if j < 0 or j >= 375: continue
            T = max((dte[d] * 1440 + 930 - m[r]) / 525600.0, 1e-7)
            for s in range(n[d]):
                k = float(k0[d] + s * step[d])
                for c in range(2):
                    q = [E.bs(x[r, a] / 100.0, k, T, iv[d], c == 0) for a in range(4)]
                    o, h, l, cc = (q[0], q[1], q[2], q[3]) if c == 0 else (q[0], q[2], q[1], q[3])
                    for a, v in enumerate((o, h, l, cc)): p[base[d] + 2 * s + c, j, a] = int(max(v, 0.0) * 100 + 0.5)

class Synth:
    """Looks like engine.Store. iv: one volatility a day; steps: one strike step a day, in proportion to the index."""
    def __init__(self, first, last, iv=None):
        q = duckdb.connect().execute("""SELECT strftime(date,'%Y-%m-%d') d,(hour(date)*60+minute(date))::INT m,open o,high h,low l,close c FROM read_csv('/lab/val/raw/idx1m/NIFTY 50_minute.csv',
            columns={'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'},header=true) WHERE (hour(date)*60+minute(date)) BETWEEN 555 AND 929 AND strftime(date,'%Y-%m-%d') BETWEEN ? AND ? ORDER BY date""", [first, last]).fetchnumpy()
        ds = np.array(q["d"].tolist()); self.days, d0 = np.unique(ds, return_index=True); self.d0 = np.r_[d0, len(ds)].astype(np.int64)
        self.x = np.rint(np.stack([q[k] for k in "ohlc"], 1) * 100).astype(np.int32); self.m = q["m"].astype(np.int32); nd = len(self.days)
        self.day = np.repeat(np.arange(nd), np.diff(self.d0)).astype(np.int32); self.dord = np.array([date.fromisoformat(k).toordinal() for k in self.days])
        self.lo, self.hi = np.minimum.reduceat(self.x[:, 2], d0).astype(np.int64), np.maximum.reduceat(self.x[:, 1], d0).astype(np.int64)
        self.ph, self.pl = np.full(nd, np.nan), np.full(nd, np.nan); ok = np.diff(self.d0)[:-1] >= 300; self.ph[1:][ok], self.pl[1:][ok] = self.hi[:-1][ok] / 100, self.lo[:-1][ok] / 100
        trading = set(self.dord); e = []
        for o in self.dord:
            y = o + (3 - date.fromordinal(int(o)).weekday()) % 7
            while y not in trading and y > o: y -= 1
            e.append(y)
        self.dte = np.array(e) - self.dord; self.has = (self.dte >= 2) & (self.dte <= 6) & (np.diff(self.d0) >= 300); self.has[0] = False
        self.unseen = np.zeros(nd, bool); self.lot = 65
        self.step = np.maximum(10, np.rint(self.x[self.d0[:-1], 0] / 100 / 24000 * 50)).astype(np.int64); self.k = self.step / 50.0
    def price(self, iv):
        s = self.step; k0 = ((self.lo / 100 - 4 * s) // s * s).astype(np.int64); n = ((self.hi / 100 + 4 * s - k0) // s + 1).astype(np.int64); n[~self.has] = 0; self.base = np.r_[0, 2 * np.cumsum(n)[:-1]]
        self.p = np.full((int(2 * n.sum()), 375, 4), -1, np.int32); grid(self.x, self.m, self.d0, k0, n, s, self.base, iv, self.dte, self.p)
        self.blocks = np.array([(i, 0, self.dte[i], k0[i], n[i], self.base[i], 0) for i in range(len(n))], dtype=np.int64); self.b0 = np.arange(len(n) + 1)

def evening(dates):
    V = vix(); ds = sorted(V); return np.array([V[ds[max(0, bisect.bisect_left(ds, d) - 1)]] for d in dates]) / 100

class SCtx(Ctx):
    def __init__(self, S):
        self.S, self.sym, self.slip, self.base = S, "NIFTY", .3, dict(REAL)
        self.c = S.x[:, 3].astype(float); self.m, self.day, self.date, self.days = S.m, S.day, S.days.astype(str), np.flatnonzero(S.has)
        self.hi, self.lo = roll(self.c, 90, "max"), roll(self.c, 90, "min"); self.brk = np.where(self.c > self.hi, 1, np.where(self.c < self.lo, -1, 0)); self.win = (self.m >= 614) & (self.m < 839)
        self.o0 = S.x[S.d0[:-1], 0].astype(float)[self.day]; dn = {d: i for i, d in enumerate(z["days"])}; self.sd = np.array([dn.get(d, -1) for d in self.date]); self.stk = True
    def run(self, F, W, days=None, **kw):
        """One year's strike step at a time; costs in proportion to the index (today's NIFTY = 24,000)."""
        S = self.S; days = self.days if days is None else days; ret = np.full(len(days), np.nan); why = np.full(len(days), -1)
        for s in np.unique(S.step[days]):
            q = np.flatnonzero(S.step[days] == s); k = s / 50.0; P = E.cfg(**{**self.base, "PMAX": 1e9, **kw})
            o = E._run(P, days[q], np.where(W[q] != 0, F[q], 0), W[q].astype(np.int64), S.x, S.m, S.d0, S.b0, S.blocks, S.p, S.lo, S.hi, S.ph, S.pl, int(s), int(10 * s))
            ok = (o[:, 1] == 0) & (W[q] != 0); e, x = o[ok, 2], o[ok, 3]; ret[q[ok]] = E.net(e / k, x / k, .3, 65) / (e / k * 65); why[q[ok]] = o[ok, 4]
        return ret, why

def features(C, F, W):
    i = (C.m[F] - 555).clip(0, 374); sd = C.sd[C.day[F]]; b = np.where(sd >= 0, BUSY["shares", 20][sd, i], np.nan)
    pc = np.where(C.day[F] > 0, C.c[C.S.d0[C.day[F]] - 1], np.nan); mv = C.c[F] / pc - 1; return b, mv, i
def design(b, mv, i, v): lb = np.log(b); return np.c_[np.ones(len(b)), np.log(v), lb, np.minimum(mv, 0) * 100, np.maximum(mv, 0) * 100, i / 100.0]
