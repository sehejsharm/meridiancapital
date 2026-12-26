"""The live program's rules (v23.2 = v20's entries and exits) on the store, compiled, with every setting a parameter.
With RULE=v25 in the environment the settings are program v25's: its trend-day entry (TK, TN), the same exits.

`check.py` shows it gives the research lab's own trades: same day, contract, entry, exit minute, reason and price.
Research only: nothing here is imported by the backend, the dashboard or the trading program.
"""
from __future__ import annotations

import math
import os
from datetime import date

import numpy as np
from numba import njit, prange

STT, SLIP = 0.0015, 0.30
LOT = {"NIFTY": 65, "BANKNIFTY": 30, "SENSEX": 20}
NAMES = ["LB", "START", "CUT", "ITM", "DMIN", "DMAX", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP",
         "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N", "EOD", "DIN", "DOUT", "WORST", "TK", "TN"]
LIVE = dict(LB=90, START=615, CUT=840, ITM=2, DMIN=2, DMAX=6, PMAX=600, STOP=.30, BE=.20, W0=.275, W1=.20, WT=180,
            RUN_AT=.90, RUN_GAP=.10, LTP_LV=.40, LTP_MIN=180, RB_R=1, SIG_K=1, PD_K=.2, PD_N=5, EOD=909,
            DIN=0,      # minutes after the signal's close at which the buy fills (0: at that close, as the lab; d: open of minute d)
            DOUT=0,     # minutes by which every exit is late
            WORST=-1,   # 0..n: a stop fills at the lowest price of its minute and of the next n (-1: at the stop, as the lab)
            TK=0,       # v25: buy once the move since the previous close is TK times its usual size (0: the breakout entry)
            TN=14)      # ... usual: its average size at that minute over the last TN sessions
V25 = dict(START=704, CUT=839, TK=1.75, TN=14)       # its first candle is 11:44's, which closes at 11:45; its last 13:58's
TREND = os.environ.get("RULE") == "v25"
if TREND:
    LIVE.update(V25)
IX = {n: i for i, n in enumerate(NAMES)}
OFF = dict(STOP=.99, BE=99, RUN_AT=99, LTP_LV=99, RB_R=-1, SIG_K=-1, PD_K=-1)      # the value that switches a part off
WHY = ["STOP", "BE", "TRAIL", "LATE_TP", "REVBRK", "SIGBRK", "PDH", "EOD", "NONE"]
FAIL = ["trade", "no breakout", "no expiry 2-6 days away", "strike not in the data", "contract did not trade that minute",
        "premium over the limit", "under 5 minutes of prices left"]
FIRST_TUNED, LAST_TUNED = date(2021, 5, 24).toordinal(), date(2026, 5, 27).toordinal()


def cfg(**kw):
    bad = set(kw) - set(NAMES)
    if bad:
        raise KeyError(bad)
    d = {**LIVE, **kw}
    return np.array([float(d[n]) for n in NAMES])


class Store:
    def __init__(self, folder, sym="NIFTY"):
        z = np.load(os.path.join(folder, sym + ".npz"))
        self.sym, self.lot, self.step, self.band = sym, LOT[sym], int(z["step"]), int(z["band"])
        self.days, self.dord, self.blocks = z["days"], z["dord"], z["blocks"]
        rows = z["m"] < 930                                 # signals use 09:15-15:29, as the lab
        self.day, self.m, self.x = z["day"][rows], z["m"][rows], z["ohlc"][rows]
        nd = len(self.days)
        self.lo, self.hi, cnt = np.full(nd, 2**31 - 1), np.zeros(nd, dtype=np.int64), np.zeros(nd, dtype=np.int64)
        np.minimum.at(self.lo, z["day"], z["ohlc"][:, 2])   # the day's range includes the 15:30 row
        np.maximum.at(self.hi, z["day"], z["ohlc"][:, 1])
        np.add.at(cnt, z["day"], 1)
        self.ph, self.pl = np.full(nd, np.nan), np.full(nd, np.nan)
        ok = cnt[:-1] >= 300
        self.ph[1:][ok], self.pl[1:][ok] = self.hi[:-1][ok] / 100, self.lo[:-1][ok] / 100
        self.d0 = np.searchsorted(self.day, np.arange(nd + 1))
        self.b0 = np.searchsorted(self.blocks[:, 0], np.arange(nd + 1))
        self.p = np.load(os.path.join(folder, sym + "_p.npy"))
        self.v = np.load(os.path.join(folder, sym + "_v.npy"), mmap_mode="r")
        self.has = self.b0[1:] > self.b0[:-1]               # days with option prices
        self.unseen = (self.dord < FIRST_TUNED) | (self.dord > LAST_TUNED)

    def args(self):
        return (self.x, self.m, self.d0, self.b0, self.blocks, self.p, self.lo, self.hi, self.ph, self.pl,
                self.step, self.band)


@njit(cache=True)
def ncdf(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


@njit(cache=True)
def bs(s, k, t, v, call, r=0.065):
    q = v * math.sqrt(t)
    d1 = (math.log(s / k) + (r + 0.5 * v * v) * t) / q
    d2 = d1 - q
    if call:
        return s * ncdf(d1) - k * math.exp(-r * t) * ncdf(d2)
    return k * math.exp(-r * t) * ncdf(-d2) - s * ncdf(-d1)


@njit(cache=True)
def implied(p, s, k, t, call):
    lo, hi = 1e-4, 5.0
    if not p > 0 or p < bs(s, k, t, lo, call) - 1e-6 or p > bs(s, k, t, hi, call):
        return math.nan
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if bs(s, k, t, mid, call) > p:
            hi = mid
        else:
            lo = mid
    return 0.5 * (lo + hi)


@njit(cache=True)
def charges(e, x, q, stt):
    b, s = e * q, x * q
    ex, sb = (b + s) * 0.0003503, (b + s) * 1e-6
    return 40.0 + ex + sb + b * 0.00003 + s * stt + 0.18 * (40.0 + ex + sb)


@njit(cache=True)
def signal(P, x, m, a, b):
    """First close outside the channel of the LB closes before it. (row, +1 call / -1 put, channel high, low)."""
    lb = int(P[0])
    for i in range(max(a, lb), b):
        if m[i] < P[1] or m[i] >= P[2]:
            continue
        hi, lo = x[i - lb, 3], x[i - lb, 3]
        for j in range(i - lb + 1, i):
            hi = max(hi, x[j, 3])
            lo = min(lo, x[j, 3])
        if x[i, 3] > hi:
            return i, 1, hi / 100.0, lo / 100.0
        if x[i, 3] < lo:
            return i, -1, hi / 100.0, lo / 100.0
    return -1, 0, 0.0, 0.0


@njit(cache=True)
def at_minute(m, d0, q, t):
    """The row of session q's last candle that started at or before minute t (-1: none yet)."""
    a, b = d0[q], d0[q + 1]
    j = min(b - 1, a + max(0, t - 555))
    while j >= a and m[j] > t:
        j -= 1
    while a <= j < b - 1 and m[j + 1] <= t:
        j += 1
    return j if j >= a else -1


@njit(cache=True)
def trend_signal(P, x, m, d0, d, least=10):
    """v25's entry: the first closed minute of the window at which the index stands TK times its usual distance or more from the
    previous session's last close. Usual: the mean distance at that minute over the last TN sessions, each from its own previous
    close; a session without a price by that minute does not count, and `least` must. Same tuple as signal()."""
    tn = int(P[25])
    if d < tn + 1:
        return -1, 0, 0.0, 0.0
    prev = float(x[d0[d] - 1, 3])
    for i in range(d0[d], d0[d + 1]):
        if m[i] < P[1] or m[i] >= P[2]:
            continue
        s, n = 0.0, 0
        for q in range(d - tn, d):
            j = at_minute(m, d0, q, m[i])
            if j >= 0:
                s += abs(x[j, 3] / x[d0[q] - 1, 3] - 1.0)
                n += 1
        if n < min(least, tn) or s <= 0:
            continue
        z = (x[i, 3] / prev - 1.0) / (s / n)
        if abs(z) >= P[24]:
            hi, lo = 0, 2**31 - 1                    # the channel the exits read: the LB closes before this one
            for j in range(max(0, i - int(P[0])), i):
                hi, lo = max(hi, x[j, 3]), min(lo, x[j, 3])
            return i, (1 if z > 0 else -1), hi / 100.0, lo / 100.0
    return -1, 0, 0.0, 0.0


@njit(cache=True)
def entry(P, x, m, d0, d):
    return trend_signal(P, x, m, d0, d) if P[24] > 0 else signal(P, x, m, d0[d], d0[d + 1])


@njit(cache=True)
def trade(P, i, b, sg, c, k, dte, chh, chl, lv, x, m, p):
    """One trade from its signal row i to its sale, once the contract c (strike k) is known. b: the session's end, lv: the previous
    session's high (call) or low (put). Same result tuple as one_day."""
    no = (0.0, 0.0, 8, -1, -1, 0, -1, 0.0, -1, math.nan)
    spot = x[i, 3] / 100.0
    if p[c, m[i] - 555, 3] <= 0:
        return (4,) + no
    e = p[c, m[i] - 555, 3] / 100.0
    if e > P[6]:
        return (5,) + no
    left = 0
    for j in range(i + 1, b):
        left += m[j] <= 924
    if left < 5:
        return (6,) + no
    t = max((dte * 1440 + 930 - m[i]) / 525600.0, 1.0 / 525600.0)
    iv = implied(e, spot, k, t, sg > 0)
    ivd = iv if iv == iv else 0.15
    sig = ivd / math.sqrt(252.0 * 375.0)
    if not (lv == lv and ((chl < lv < spot) if sg > 0 else (spot < lv < chh))):
        lv = math.nan
    buf = P[18] * ivd * spot * math.sqrt(60.0 / 375.0 / 252.0)
    first, em = i + 1, m[i]
    lastc = e
    if P[21] > 0:                                    # a late buy: at the open of the DIN-th minute after the signal
        for j in range(i + 1, min(b, i + int(P[21]) + 1)):
            r = p[c, m[j] - 555]
            if j == i + int(P[21]):
                e = (r[0] / 100.0) if r[0] >= 0 else lastc
                first, em = j, m[j]
            elif r[3] >= 0:
                lastc = r[3] / 100.0
        if first == i + 1 and int(P[21]) > 1:
            return (6,) + no
    peak, prev_on, prev_g, held_p, last = e, False, 0.0, 0, -1
    c_prev = lastc
    px, why, xr = 0.0, -1, -1
    for j in range(first, b):
        if m[j] > P[20]:
            break
        r = p[c, m[j] - 555]
        if r[3] >= 0:
            o, h, l, cc = r[0] / 100.0, r[1] / 100.0, r[2] / 100.0, r[3] / 100.0
        else:
            o = h = l = cc = c_prev
        held = m[j] - em
        pg = peak / e - 1.0                          # the resting stop knows only the minute before
        sl = -P[7]
        if pg >= P[8]:
            w = P[9] + (P[10] - P[9]) * min(1.0, held_p / P[11])
            sl = max(sl, 0.0, pg - w)
            if pg >= P[12]:
                sl = max(sl, pg - min(P[13], w))
        lvl = e * (1.0 + sl)
        if l <= lvl:
            px = o if o < lvl else lvl
            why = 0 if lvl < e - 1e-9 else (1 if lvl <= e + 1e-9 else 2)
            if P[23] >= 0:
                n = 0
                for g in range(j, b):
                    u = p[c, m[g] - 555, 2]
                    if u >= 0:
                        px = min(px, u / 100.0)
                    if n >= P[23]:
                        break
                    n += 1
            xr = j
            break
        g = cc / e - 1.0
        on = held >= P[15]
        if on and not prev_on and prev_g >= P[14]:
            px, why, xr = cc, 3, j
            break
        if on and g >= P[14]:
            px, why, xr = e * (1.0 + P[14]), 3, j
            break
        prev_on, prev_g = on, g
        if m[j] < P[20]:
            s_ = x[j, 3] / 100.0
            if P[16] >= 0 and ((s_ <= chh - P[16] * (chh - chl)) if sg > 0 else (s_ >= chl + P[16] * (chh - chl))):
                why = 4
            if why < 0 and P[17] >= 0:
                # from the channel's edge, or from the entry's own close for a v25 trade bought inside the channel
                top, low = (min(chh, spot), max(chl, spot)) if P[24] > 0 else (chh, chl)
                wrong = (1.0 - s_ / top) if sg > 0 else (s_ / low - 1.0)
                if wrong >= P[17] * sig * math.sqrt(max(1.0, float(held))):
                    why = 5
            if why < 0 and P[18] >= 0 and lv == lv and held >= P[19] and sg * (s_ - (lv + sg * buf)) <= 0:
                why = 6
            if why >= 0:
                xr = j
                px = cc
                if j + 1 < b and m[j + 1] <= 924:
                    u = p[c, m[j + 1] - 555, 0]
                    px = u / 100.0 if u >= 0 else cc
                    xr = j + 1
                break
        peak = max(peak, h)
        c_prev, held_p, last = cc, held, j
    if why < 0:
        if last < 0:
            return (6,) + no
        px, why, xr = c_prev, 7, last
    if P[22] > 0:                                    # a late sale: the last price DOUT minutes later (15:29 at the latest)
        g = min(b - 1, xr + int(P[22]))
        while g > xr and p[c, m[g] - 555, 3] < 0:
            g -= 1
        if g > xr:
            px, xr = p[c, m[g] - 555, 3] / 100.0, g
    return 0, e, px, why, i, xr, sg, c, peak / e - 1.0, dte, iv


@njit(cache=True)
def one_day(P, d, x, m, d0, b0, blocks, p, lo, hi, ph, pl, step, band, fi, fs):
    """One session. fi/fs: a forced entry row and side (fi < 0: the program's own signal).
    -> (fail code, entry, exit, reason, entry row, exit row, side, contract, peak gain, days to expiry, entry IV)"""
    no = (0.0, 0.0, 8, -1, -1, 0, -1, 0.0, -1, math.nan)
    a, b = d0[d], d0[d + 1]
    if fi >= 0:
        i, sg = fi, fs
        ch = cl = x[i, 3] if P[24] <= 0 else x[max(0, i - 1), 3]       # v25 leaves the entry's own close out of its channel
        for j in range(max(0, i - int(P[0])), i):
            ch, cl = max(ch, x[j, 3]), min(cl, x[j, 3])
        chh, chl = ch / 100.0, cl / 100.0
    else:
        i, sg, chh, chl = entry(P, x, m, d0, d)
    if i < 0:
        return (1,) + no
    best = -1
    for q in range(b0[d], b0[d + 1]):
        if P[4] <= blocks[q, 2] <= P[5] and (best < 0 or blocks[q, 2] < blocks[best, 2]):
            best = q
    if best < 0:
        return (2,) + no
    spot = x[i, 3] / 100.0
    k = int(math.floor(spot / step + 0.5) * step) - sg * int(P[3]) * step
    if not (lo[d] / 100.0 - band <= k <= hi[d] / 100.0 + band):
        return (3,) + no
    s = (k - blocks[best, 3]) // step
    if s < 0 or s >= blocks[best, 4]:
        return (3,) + no
    c = blocks[best, 5] + 2 * s + (0 if sg > 0 else 1)
    dte = blocks[best, 2]
    return trade(P, i, b, sg, c, float(k), dte, chh, chl, ph[d] if sg > 0 else pl[d], x, m, p)


@njit(cache=True)
def _run(P, days, fi, fs, x, m, d0, b0, blocks, p, lo, hi, ph, pl, step, band):
    out = np.zeros((len(days), 12))
    for n in range(len(days)):
        r = one_day(P, days[n], x, m, d0, b0, blocks, p, lo, hi, ph, pl, step, band, fi[n], fs[n])
        out[n, 0] = days[n]
        out[n, 1], out[n, 2], out[n, 3], out[n, 4], out[n, 5] = r[0], r[1], r[2], r[3], r[4]
        out[n, 6], out[n, 7], out[n, 8], out[n, 9], out[n, 10], out[n, 11] = r[5], r[6], r[7], r[8], r[9], r[10]
    return out


@njit(cache=True, parallel=True)
def _many(Pm, days, slip, q, stt, x, m, d0, b0, blocks, p, lo, hi, ph, pl, step, band):
    out = np.zeros((len(Pm), len(days)), dtype=np.float32)
    for r in prange(len(Pm)):
        for n in range(len(days)):
            z = one_day(Pm[r], days[n], x, m, d0, b0, blocks, p, lo, hi, ph, pl, step, band, -1, 0)
            if z[0] == 0:
                e, s = z[1] + slip, z[2] - slip
                out[r, n] = (s - e) * q - charges(e, s, q, stt)
    return out


@njit(cache=True, parallel=True)
def _forced(P, days, F, S, slip, q, stt, x, m, d0, b0, blocks, p, lo, hi, ph, pl, step, band):
    out = np.zeros(F.shape, dtype=np.float32)
    for r in prange(len(F)):
        for n in range(len(days)):
            z = one_day(P, days[n], x, m, d0, b0, blocks, p, lo, hi, ph, pl, step, band, F[r, n], S[r, n])
            if z[0] == 0:
                e, s = z[1] + slip, z[2] - slip
                out[r, n] = (s - e) * q - charges(e, s, q, stt)
    return out


COLS = ["day", "fail", "entry", "exit", "why", "i", "xi", "side", "c", "peak", "dte", "iv"]


def run(S, P=None, days=None, fi=None, fs=None):
    """Every day's outcome as a dict of columns (all days with option prices unless given)."""
    P = cfg() if P is None else P
    days = np.flatnonzero(S.has) if days is None else np.asarray(days)
    z = np.zeros(len(days), dtype=np.int64)
    o = _run(P, days, z - 1 if fi is None else np.asarray(fi), z if fs is None else np.asarray(fs), *S.args())
    r = {c: o[:, j] if c in ("entry", "exit", "peak", "iv") else o[:, j].astype(np.int64) for j, c in enumerate(COLS)}
    return r


def trades(S, P=None, slip=SLIP, lots=1, stt=STT, **kw):
    r = run(S, P, **kw)
    ok = r["fail"] == 0
    r = {k: v[ok] for k, v in r.items()}
    r["net"] = net(r["entry"], r["exit"], slip, S.lot * lots, stt) / lots
    r["ret"] = r["net"] / (r["entry"] * S.lot)          # share of the premium paid
    r["unseen"] = S.unseen[r["day"]]
    r["date"] = S.days[r["day"]]
    return r


def net(e, x, slip, q, stt=STT):
    e, s = np.asarray(e) + slip, np.asarray(x) - slip
    ex, sb = (e + s) * q * 0.0003503, (e + s) * q * 1e-6
    return (s - e) * q - (40 + ex + sb + e * q * 0.00003 + s * q * stt + 0.18 * (40 + ex + sb))


def many(S, Pm, days=None, slip=SLIP, stt=STT):
    """Rupees per day (one lot, 0 on a day without a trade) for each row of settings: (settings, days)."""
    days = np.flatnonzero(S.has) if days is None else np.asarray(days)
    return _many(np.ascontiguousarray(np.atleast_2d(Pm)), days, slip, float(S.lot), stt, *S.args())


def forced(S, F, Sd, P=None, days=None, slip=SLIP, stt=STT):
    days = np.flatnonzero(S.has) if days is None else np.asarray(days)
    return _forced(cfg() if P is None else P, days, F, Sd, slip, float(S.lot), stt, *S.args())


def pf(n):
    n = np.asarray(n)
    return float(n[n > 0].sum() / max(1e-9, -n[n <= 0].sum()))


def sharpe(daily):
    d = np.asarray(daily, dtype=np.float64)
    return float(d.mean() / max(d.std(), 1e-12) * math.sqrt(252))
