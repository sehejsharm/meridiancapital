"""v24 factorised search: every exit family's first firing depends only on the trade's own path (no family's state
depends on another's), so a combination of families exits each trade at the earliest (minute, priority) firing:
the resting stops (ladder, floor, touch trail) first in a minute (if several fire in the same minute, the highest
level, i.e. the best price, fills), then the close decisions in the lab's order (late TP, REVBRK, SIGBRK, PDH,
IV_GAIN, time stop, first passage), else the 15:09 close. Each family's firing (key = minute x 16 + priority) and
the trade's net are tabulated once per setting of that family; a combination then costs ~7,000 table look-ups
instead of a 191,000-minute simulation. check() compares combinations with the full engine (v24_engine).

    import v24_fact as F
    T = F.Tables(D)                     # builds the family tables (about two minutes, ~2 GB)
    M = T.evaluate(combos)              # metrics per combination (rows of family row indices)
"""
from __future__ import annotations

import itertools
import math
import os
import sys

import numpy as np
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import v24_engine as E  # noqa: E402

BIG = np.int32(2 ** 30)
SLIP1 = 129.93695          # Rs 1 slippage each way on one lot: net - 130 + the charges' change (exact, per trade)
PRIO = np.array([0, 0, 0, 0, 1, 2, 3, 4, 5, 9, 9, 6, 7, 0], dtype=np.int32)   # by E.REASONS code
# all families off: the ladder can never fire (stop 1000%, break-even never armed), every other family off
OFF = dict(STOP=10.0, BE=99.0, LTP_LV=9.0, LTP_MODE=0.0, RB_R=-1.0, SIG_K=-1.0, PD_K=-1.0, FL_T=0.0, IV_D=9.0,
           TS_MIN=9999.0, FP_P=0.0, TT_Z=0.0)


def _grid(**axes):
    keys = list(axes)
    return [dict(zip(keys, v)) for v in itertools.product(*(axes[k] for k in keys))]


def families():
    """name -> list of parameter dicts (each only that family's parameters). Row 0 of each is 'off' where a family
    can be switched off; the ladder cannot."""
    F = {}
    lad = []
    for g in _grid(STOP=[0.20, 0.25, 0.30, 0.35, 0.40], BE=[0.10, 0.15, 0.20, 0.25, 0.30],
                   W0=[0.20, 0.25, 0.275, 0.30, 0.35], W1=[0.125, 0.15, 0.20, 0.25], WT=[90.0, 180.0, 270.0],
                   RUN=[(99.0, 0.10), (0.6, 0.07), (0.6, 0.10), (0.6, 0.15), (0.9, 0.07), (0.9, 0.10), (0.9, 0.15),
                        (1.2, 0.07), (1.2, 0.10), (1.2, 0.15)],
                   BE_OFF=[0.0, 0.03], IVW_B=[-0.5, 0.0, 0.5], CLK=[(9999.0, 0.15), (840.0, 0.15), (870.0, 0.10)]):
        g = dict(g)
        g["RUN_AT"], g["RUN_GAP"] = g.pop("RUN")
        g["CLOCK"], g["CLOCK_W"] = g.pop("CLK")
        lad.append(g)
    F["ladder"] = lad
    fl = [dict(FL_T=0.0)]
    for T in [1500.0, 2000.0, 2500.0, 3000.0, 3500.0, 4000.0, 5000.0]:
        for keep in [0.0, 300.0, 625.0, 1000.0, 1500.0, 2000.0]:
            if keep >= T * 0.75:
                continue
            for ivm in [0.15, 0.18, 0.20, 0.22, 0.25, 99.0]:
                for r in [0.0, 0.3, 0.5]:
                    fl.append(dict(FL_T=T, FL_KEEP=keep, FL_IVMAX=ivm, FL_RATCH=r))
    F["floor"] = fl
    F["touch"] = [dict(TT_Z=0.0)] + _grid(TT_Z=[1.5, 2.0, 2.5, 3.0, 4.0], TT_H=[5.0, 10.0, 20.0, 40.0])
    ltp = [dict(LTP_LV=9.0)]
    for mode in [1.0]:                 # the live program's resting limit (the lab's close booking is not executable)
        for lv in [0.30, 0.35, 0.40, 0.45, 0.50, 0.60, 0.80]:
            for mn in [60.0, 90.0, 120.0, 150.0, 180.0, 210.0, 240.0]:
                for end in [9.0, 0.20, 0.30]:
                    if end < 9.0 and end >= lv:
                        continue
                    ltp.append(dict(LTP_MODE=mode, LTP_LV=lv, LTP_MIN=mn, LTP_END=end))
    F["late_tp"] = ltp
    F["revbrk"] = [dict(RB_R=x) for x in [-1.0, 0.5, 0.7, 0.85, 1.0, 1.15, 1.3, 1.5]]
    F["sigbrk"] = [dict(SIG_K=x) for x in [-1.0, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 2.5]]
    F["pday"] = [dict(PD_K=-1.0)] + _grid(PD_K=[0.0, 0.1, 0.2, 0.3, 0.5], PD_N=[1.0, 5.0, 10.0, 20.0])
    F["iv_gain"] = [dict(IV_D=9.0)] + _grid(IV_X=[0.15, 0.20, 0.25, 0.30, 0.40, 0.50],
                                           IV_D=[0.02, 0.03, 0.04, 0.05, 0.06, 0.08])
    F["tstop"] = [dict(TS_MIN=9999.0)] + _grid(TS_MIN=[30.0, 60.0, 90.0, 120.0], TS_REACH=[0.05, 0.10, 0.20],
                                              TS_BELOW=[0.05, 0.10, 0.15, 0.20])
    F["fpass"] = [dict(FP_P=0.0)] + _grid(FP_P=[0.05, 0.10, 0.20, 0.30], FP_MIN=[15.0, 30.0, 60.0, 120.0])
    return F


# the v22 prospect final in family terms, the late take-profit as the live program runs it (LTP_MODE 1, a resting limit)
BASE_ROW = dict(ladder=dict(STOP=0.30, BE=0.20, W0=0.275, W1=0.20, WT=180.0, RUN_AT=0.9, RUN_GAP=0.10, BE_OFF=0.0,
                            IVW_B=0.0, CLOCK=9999.0, CLOCK_W=0.15),
                floor=dict(FL_T=2500.0, FL_KEEP=625.0, FL_IVMAX=0.20, FL_RATCH=0.0), touch=dict(TT_Z=0.0),
                late_tp=dict(LTP_MODE=1.0, LTP_LV=0.40, LTP_MIN=180.0, LTP_END=9.0), revbrk=dict(RB_R=1.0),
                sigbrk=dict(SIG_K=1.0), pday=dict(PD_K=0.2, PD_N=5.0), iv_gain=dict(IV_X=0.25, IV_D=0.04),
                tstop=dict(TS_MIN=9999.0), fpass=dict(FP_P=0.0))


def vector(params: dict) -> np.ndarray:
    """Full engine vector for a dict of parameters (missing ones take E.BASE)."""
    return E.default(**params)


def family_vector(p: dict) -> np.ndarray:
    d = dict(OFF)
    d.update(p)
    return E.default(**d)


@njit(cache=True, parallel=True)
def _table(Pm, prio, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm, dte, pdlv):
    nrow = Pm.shape[0]
    n_tr = len(entry)
    K = np.empty((nrow, n_tr), dtype=np.int32)
    N = np.empty((nrow, n_tr), dtype=np.float32)
    for r in prange(nrow):
        P = Pm[r]
        for i in range(n_tr):
            px, why, k = E.sim_trade(i, P, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo,
                                     ehm, dte, pdlv)
            ee = entry[i]
            N[r, i] = (px - ee) * 65 - E.charges(ee, px, 65)
            if why == 9 or why == 10:
                K[r, i] = 2 ** 30 if why == 10 else k * 16 + 9
            else:
                K[r, i] = k * 16 + prio[why]
    return K, N


@njit(cache=True, parallel=True)
def _eval(C, K, N, scope, s1, s2, out):
    """Per combination row of C (table row indices, one per family): per-lot metrics on the training trades
    (scope 1, s1 sessions), the test trades (scope 2, s2 sessions) and both (scope 0 trades are ignored).
    out columns: see MET."""
    nrow, nf = C.shape
    n_tr = K.shape[1]
    sall = s1 + s2
    for r in prange(nrow):
        # running stats for 3 scopes: 0 all, 1 P1, 2 P2
        tot = np.zeros(3)
        gw = np.zeros(3)
        gl = np.zeros(3)
        sq = np.zeros(3)
        dn = np.zeros(3)
        cum = np.zeros(3)
        pk = np.zeros(3)
        dd = np.zeros(3)
        cnt = np.zeros(3)
        win = 0.0
        for i in range(n_tr):
            bk = K[0, i]          # row 0 = the all-off row (15:09 close)
            bn = N[0, i]
            for f in range(nf):
                rr = C[r, f]
                kk = K[rr, i]
                if kk < bk:
                    bk = kk
                    bn = N[rr, i]
                elif kk == bk and (kk & 15) == 0:
                    if N[rr, i] > bn:
                        bn = N[rr, i]
            sc2 = np.int64(scope[i])
            if sc2 == 0:
                continue
            v = float(bn)
            if v > 0:
                win += 1.0
            for s in (0, sc2):
                tot[s] += v
                if v > 0:
                    gw[s] += v
                else:
                    gl[s] -= v
                    dn[s] += v * v
                sq[s] += v * v
                cum[s] += v
                if cum[s] > pk[s]:
                    pk[s] = cum[s]
                if cum[s] - pk[s] < dd[s]:
                    dd[s] = cum[s] - pk[s]
                cnt[s] += 1.0
        for s in range(3):
            ns = sall if s == 0 else (s1 if s == 1 else s2)
            mu = tot[s] / ns
            var = sq[s] / ns - mu * mu
            sd = math.sqrt(var) if var > 0 else 1e-9
            dv = math.sqrt(dn[s] / ns) if dn[s] > 0 else 1e-9
            out[r, s * 6 + 0] = tot[s]
            out[r, s * 6 + 1] = gw[s] / max(1e-9, gl[s])
            out[r, s * 6 + 2] = mu / sd * math.sqrt(252.0)
            out[r, s * 6 + 3] = mu / dv * math.sqrt(252.0)
            out[r, s * 6 + 4] = dd[s]
            out[r, s * 6 + 5] = cnt[s]
        out[r, 18] = win / max(1.0, cnt[0])
    return out


@njit(cache=True, parallel=True)
def _pack(K, N):
    """key and net (in paise) in one int64 whose minimum is the combination's exit: the earliest (minute, priority),
    and among equal keys (resting stops filling in the same minute) the highest net."""
    out = np.empty(K.shape, dtype=np.int64)
    for r in prange(K.shape[0]):
        for i in range(K.shape[1]):
            cents = np.int64(round(float(N[r, i]) * 100.0))
            out[r, i] = (np.int64(K[r, i]) << 32) | ((2 ** 31 - 1) - (cents + 2 ** 30))
    return out


@njit(cache=True, parallel=True)
def _eval_tr(C, KN, tr, s1, out):
    """Fast training-scope metrics (net, PF, Sharpe, Sortino, max drawdown; nets to the paisa) per combination."""
    nrow, nf = C.shape
    n_tr = KN.shape[1]
    for r in prange(nrow):
        tot = 0.0
        gw = 0.0
        gl = 0.0
        sq = 0.0
        dn = 0.0
        cum = 0.0
        pk = 0.0
        dd = 0.0
        for i in range(n_tr):
            if not tr[i]:
                continue
            b = KN[0, i]
            for f in range(nf):
                x = KN[C[r, f], i]
                if x < b:
                    b = x
            v = ((2 ** 31 - 1) - (b & 0xFFFFFFFF) - 2 ** 30) * 0.01
            tot += v
            sq += v * v
            if v > 0:
                gw += v
            else:
                gl -= v
                dn += v * v
            cum += v
            if cum > pk:
                pk = cum
            elif cum - pk < dd:
                dd = cum - pk
        mu = tot / s1
        var = sq / s1 - mu * mu
        sd = math.sqrt(var) if var > 0 else 1e-9
        dv = math.sqrt(dn / s1) if dn > 0 else 1e-9
        out[r, 0] = tot
        out[r, 1] = gw / max(1e-9, gl)
        out[r, 2] = mu / sd * math.sqrt(252.0)
        out[r, 3] = mu / dv * math.sqrt(252.0)
        out[r, 4] = dd
    return out


FAST = ["net", "pf", "sharpe", "sortino", "dd"]


MET = [f"{s}_{m}" for s in ("all", "tr", "te") for m in ("net", "pf", "sharpe", "sortino", "dd", "n")] + ["win"]
MI = {m: i for i, m in enumerate(MET)}


@njit(cache=True, parallel=True)
def _nets(C, K, N):
    nrow, nf = C.shape
    n_tr = K.shape[1]
    out = np.empty((nrow, n_tr), dtype=np.float64)
    why = np.empty((nrow, n_tr), dtype=np.int32)
    for r in prange(nrow):
        for i in range(n_tr):
            bk = K[0, i]
            bn = N[0, i]
            for f in range(nf):
                rr = C[r, f]
                kk = K[rr, i]
                if kk < bk:
                    bk = kk
                    bn = N[rr, i]
                elif kk == bk and (kk & 15) == 0:
                    if N[rr, i] > bn:
                        bn = N[rr, i]
            out[r, i] = bn
            why[r, i] = bk
    return out, why


class Tables:
    def __init__(self, D, fams=None, verbose=True, cache=None):
        import hashlib
        import time
        self.D = D
        self.fams = fams or families()
        self.names = list(self.fams)
        rows = [dict(OFF)]                 # row 0: everything off
        self.start = {}
        for n in self.names:
            self.start[n] = len(rows)
            rows.extend(self.fams[n])
        self.size = {n: len(self.fams[n]) for n in self.names}
        self.rows = rows
        Pm = np.array([family_vector(p) if i else E.default(**OFF) for i, p in enumerate(rows)])
        t0 = time.time()
        tag = None
        if cache:
            src = open(os.path.join(HERE, "v24_engine.py"), "rb").read() + Pm.tobytes() + D["entry"].tobytes()
            tag = os.path.join(cache, "v24_tables_" + hashlib.sha256(src).hexdigest()[:16])
        if tag and os.path.exists(tag + "_K.npy"):
            self.K, self.N = np.load(tag + "_K.npy"), np.load(tag + "_N.npy")
        else:
            self.K = np.empty((len(rows), len(D["entry"])), dtype=np.int32)
            self.N = np.empty((len(rows), len(D["entry"])), dtype=np.float32)
            step = 20000
            for a in range(0, len(rows), step):
                k, nn = _table(Pm[a:a + step], PRIO, *E.args(D))
                self.K[a:a + step], self.N[a:a + step] = k, nn
                if verbose:
                    print(f"  tables {min(len(rows), a + step):,}/{len(rows):,} rows  {time.time() - t0:.0f}s", flush=True)
            if tag:
                np.save(tag + "_K.npy", self.K)
                np.save(tag + "_N.npy", self.N)
        self.set_scope()
        self.nf = len(self.names)
        self.space = math.prod(self.size.values())

    def row(self, fam, params):
        """Global table row of `params` (a dict) in family `fam`."""
        want = family_vector(params)
        for j, p in enumerate(self.fams[fam]):
            if np.array_equal(family_vector(p), want):
                return self.start[fam] + j
        raise KeyError((fam, params))

    def combo(self, spec: dict) -> np.ndarray:
        return np.array([self.row(n, spec[n]) for n in self.names], dtype=np.int32)

    def base(self):
        """The v22 prospect final with the late take-profit as the live program runs it (a resting limit)."""
        return self.combo({k: dict(v) for k, v in BASE_ROW.items()})

    def params(self, c) -> dict:
        """The full parameter dict of a combination (for the engine and for reports)."""
        d = dict(OFF)
        for n, r in zip(self.names, c):
            d.update(self.rows[r])
        return d

    def describe(self, c) -> str:
        return "  ".join(f"{n}:{self.rows[r]}" for n, r in zip(self.names, c))

    def set_scope(self, train_from=None, train_to=None, test_from=None, test_to=None):
        """Training and test windows by trade date (from inclusive, to exclusive; None = open). Default P1 / P2."""
        if train_from is train_to is test_from is test_to is None:
            train_to, test_from = E.P1_END, E.P1_END
        d = self.D["d"]
        inw = lambda x, a, b: (a is None or x >= a) and (b is None or x < b)  # noqa: E731
        self.scope = np.array([1 if inw(x, train_from, train_to) else (2 if test_from is not None and inw(x, test_from, test_to) else 0)
                               for x in d], dtype=np.int8)
        self.s1 = float(sessions_between(train_from, train_to))
        self.s2 = float(sessions_between(test_from, test_to)) if test_from is not None else 1.0
        return self

    def fast(self, C) -> np.ndarray:
        """Training-scope metrics only (FAST columns), from the packed table: for the search."""
        if not hasattr(self, "KN"):
            self.KN = _pack(self.K, self.N)
        C = np.ascontiguousarray(np.atleast_2d(C), dtype=np.int32)
        out = np.empty((C.shape[0], len(FAST)))
        return _eval_tr(C, self.KN, self.scope == 1, self.s1, out)

    def evaluate(self, C) -> np.ndarray:
        C = np.ascontiguousarray(np.atleast_2d(C), dtype=np.int32)
        out = np.empty((C.shape[0], len(MET)))
        return _eval(C, self.K, self.N, self.scope, self.s1, self.s2, out)

    def nets(self, C):
        C = np.ascontiguousarray(np.atleast_2d(C), dtype=np.int32)
        return _nets(C, self.K, self.N)

    def random(self, n, rng, keep_base=None, base=None):
        """n random combinations: uniform over each family's settings; with keep_base=q each family keeps the
        base's setting with probability q (a cloud around the base)."""
        C = np.empty((n, self.nf), dtype=np.int32)
        for j, nm in enumerate(self.names):
            C[:, j] = self.start[nm] + rng.integers(0, self.size[nm], n)
            if keep_base is not None:
                m = rng.random(n) < keep_base
                C[m, j] = base[j]
        return C


_DAYS: list | None = None


def sessions_between(a=None, b=None) -> int:
    """NSE sessions in the trade window (2021-05-24 .. 2026-05-27) with a <= day < b (as v22g.sessions())."""
    global _DAYS
    if _DAYS is None:
        import pickle
        days = sorted(str(x)[:10] for x in pickle.load(open(os.path.join(HERE, "v20_pdlevels.pkl"), "rb")))
        _DAYS = [x for x in days if "2021-05-24" <= x <= "2026-05-27"]
    return sum(1 for x in _DAYS if (a is None or x >= a) and (b is None or x < b))


def check(T, n=300, seed=1):
    """Factorised combinations vs the full engine on n random combinations (trade by trade nets)."""
    rng = np.random.default_rng(seed)
    C = T.random(n, rng, keep_base=0.5, base=T.base())
    C[0] = T.base()
    got, _ = T.nets(C)
    Pm = np.array([vector(T.params(c)) for c in C])
    ref = E.trade_nets(T.D, Pm)
    err = np.abs(got - ref).max(axis=1)
    return int((err > 0.02).sum()), float(err.max())
