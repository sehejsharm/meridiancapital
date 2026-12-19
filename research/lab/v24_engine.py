"""v24: a compiled (numba) exit engine for the v22 prospect final (v23.Base = v22r.Package) and a parameter space
around it, for large searches. It reproduces lab.simulate(t, v23.Base()) minute for minute (same exit minute,
reason and price on all 737 trades; checked by v24_check.py), and v23_winner.LateTick(None) with LTP_MODE=1.

    import v24_engine as E
    D = E.pack(lab.load())              # flattened trade arrays
    P = E.default()                     # the v22 prospect final's settings (a float64 vector, see NAMES)
    px, why, k = E.sim_all(D, P)        # per-trade exit price, reason code (E.REASONS), exit minute index
    M = E.batch(D, Pmat, slip)          # metrics per parameter row (parallel), see MET

Parameter vector (index: name, the base's value; "off" values switch a part off):
  ladder  STOP .30, BE .20, W0 .275, W1 .20, WT 180, RUN_AT .90, RUN_GAP .10, BE_OFF 0
  late TP LTP_LV .40 (>=9 off), LTP_MIN 180, LTP_MODE 0 (0: the lab's close decision, 1: a resting limit = live tick)
  losers  RB_R 1 (<0 off), SIG_K 1 (<0 off), PD_K .2 (<0 off), PD_N 5
  floor   FL_T 2500 (<=0 off), FL_KEEP 625, FL_IVMAX .20 (>=9 no filter), FL_RATCH 0 (share of best open profit kept)
  IV gain IV_X .25, IV_D .04 (>=9 off)
  extra (all off in the base): IVW_B (trail width x (entry IV/.15)^b, clamped .6-1.6), CLOCK / CLOCK_W (from that
  minute of day the trail width is at most CLOCK_W), TS_MIN / TS_REACH / TS_BELOW (time stop), FP_P / FP_MIN
  (first-passage exit: sell a losing trade when the zero-drift probability that NIFTY gets back to the option's
  entry before 15:09 falls below FP_P, from FP_MIN minutes held), TT_Z / TT_H / TT_ARM (touch trail: once the best
  price is TT_ARM above entry, rest a stop TT_Z option sigmas x sqrt(TT_H minutes) below the best price, never below
  entry; sigma from an EWMA of one-minute log returns), STOP2 (hard stop on 2-DTE trades),
  PM_AT / PM_STOP (from that minute of day a losing trade's hard stop is PM_STOP), LTP_END (the late take-profit
  level falls linearly from LTP_LV at LTP_MIN to LTP_END at 15:09), TP (a resting sell limit at +TP from entry,
  reason LATE_TP), EOD (the last minute held, minutes of day: 909 = 15:09, as the program; up to 924 = 15:24),
  FILL (1: close decisions fill at that minute's close instead of the next open - an upper bound on deciding faster).
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np
from numba import njit, prange

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

LOT = 65
NAMES = ["STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "BE_OFF",
         "LTP_LV", "LTP_MIN", "LTP_MODE",
         "RB_R", "SIG_K", "PD_K", "PD_N",
         "FL_T", "FL_KEEP", "FL_IVMAX", "FL_RATCH",
         "IV_X", "IV_D",
         "IVW_B", "CLOCK", "CLOCK_W", "TS_MIN", "TS_REACH", "TS_BELOW", "FP_P", "FP_MIN", "TT_Z", "TT_H",
         "STOP2", "PM_AT", "PM_STOP", "LTP_END", "TT_ARM", "TP", "EOD", "FILL"]
IX = {n: i for i, n in enumerate(NAMES)}
BASE = dict(STOP=0.30, BE=0.20, W0=0.275, W1=0.20, WT=180.0, RUN_AT=0.90, RUN_GAP=0.10, BE_OFF=0.0,
            LTP_LV=0.40, LTP_MIN=180.0, LTP_MODE=0.0,
            RB_R=1.0, SIG_K=1.0, PD_K=0.2, PD_N=5.0,
            FL_T=2500.0, FL_KEEP=625.0, FL_IVMAX=0.20, FL_RATCH=0.0,
            IV_X=0.25, IV_D=0.04,
            IVW_B=0.0, CLOCK=9999.0, CLOCK_W=0.15, TS_MIN=9999.0, TS_REACH=0.1, TS_BELOW=0.1, FP_P=0.0, FP_MIN=30.0,
            TT_Z=0.0, TT_H=10.0, STOP2=0.0, PM_AT=9999.0, PM_STOP=0.30, LTP_END=9.0, TT_ARM=0.20, TP=9.0, EOD=909.0, FILL=0.0)
REASONS = ["STOP", "BE", "TRAIL", "FLOOR", "LATE_TP", "REVBRK", "SIGBRK", "PDH", "IV_GAIN", "EOD", "NONE",
           "TSTOP", "FPASS", "TOUCH"]
# metrics batch() returns per row
MET = ["net", "p1", "p2", "pf", "sharpe", "sortino", "maxdd", "pf1", "sh1", "dd1", "pf2", "sh2", "dd2",
       "net_s1", "p1_s1", "p2_s1", "win", "nchg"]
P1_END = "2024-03-22"
END_HM = 909          # 15:09


def default(**over) -> np.ndarray:
    d = dict(BASE)
    bad = set(over) - set(d)
    if bad:
        raise KeyError(bad)
    d.update(over)
    return np.array([d[n] for n in NAMES], dtype=np.float64)


def _mins(hm: str) -> int:
    return int(hm[:2]) * 60 + int(hm[3:5])


def pack(trades) -> dict:
    """Flatten trades into arrays (all minutes kept: the minute after 15:09 is needed for next-open fills)."""
    import v20
    pdl = v20.pd_levels()
    n_tr = len(trades)
    lens = np.array([len(t["hm"]) for t in trades], dtype=np.int64)
    off = np.zeros(n_tr + 1, dtype=np.int64)
    off[1:] = np.cumsum(lens)
    cat = lambda key: np.concatenate([np.asarray(t[key], dtype=np.float64) for t in trades])  # noqa: E731
    o, h, l, c, sc, iv, dl = cat("o"), cat("h"), cat("l"), cat("c"), cat("sc"), cat("iv"), cat("delta")
    hmm = np.concatenate([np.array([_mins(x) for x in t["hm"]], dtype=np.int64) for t in trades])
    held = np.concatenate([np.array([_mins(x) - _mins(t["ehm"]) for x in t["hm"]], dtype=np.int64) for t in trades])
    entry = np.array([float(t["entry"]) for t in trades])
    eiv = np.array([float(t["entry_iv"]) for t in trades])
    espot = np.array([float(t["entry_spot"]) for t in trades])
    ce = np.array([t["right"] == "CE" for t in trades], dtype=np.bool_)
    hi = np.array([float(t["channel_high"]) for t in trades])
    lo = np.array([float(t["channel_low"]) for t in trades])
    ehm = np.array([_mins(t["ehm"]) for t in trades], dtype=np.int64)
    dte = np.array([int(t["dte"]) for t in trades], dtype=np.int64)
    pdlv = np.full(n_tr, np.nan)
    for i, t in enumerate(trades):
        L = t["_pdl"] if "_pdl" in t else pdl.get(t["d"])   # _pdl: another market's previous-session levels
        if L is not None:
            v = L[0] if ce[i] else L[1]
            es = espot[i]
            if (t["channel_low"] < v < es) if ce[i] else (es < v < t["channel_high"]):
                pdlv[i] = v
    p1 = np.array([str(t["d"]) < P1_END for t in trades], dtype=np.bool_)
    return dict(off=off, o=o, h=h, l=l, c=c, sc=sc, iv=iv, dl=dl, hmm=hmm, held=held, entry=entry, eiv=eiv,
                espot=espot, ce=ce, hi=hi, lo=lo, ehm=ehm, dte=dte, pdlv=pdlv, p1=p1,
                d=[t["d"] for t in trades])


def args(D):
    return (D["off"], D["o"], D["h"], D["l"], D["c"], D["sc"], D["iv"], D["dl"], D["hmm"], D["held"], D["entry"],
            D["eiv"], D["espot"], D["ce"], D["hi"], D["lo"], D["ehm"], D["dte"], D["pdlv"])


@njit(cache=True, fastmath=False)
def charges(e, x, q):
    b = e * q
    s = x * q
    br = 40.0
    ex = (b + s) * 0.0003503
    sb = (b + s) * 1e-6
    return br + ex + sb + b * 0.00003 + s * 0.001 + 0.18 * (br + ex + sb)


@njit(cache=True)
def _ncdf(x):
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


@njit(cache=True)
def _width(P, held, hmm, eiv):
    w = P[2] + (P[3] - P[2]) * min(1.0, held / P[4])
    if P[21] != 0.0:
        iv = eiv if (eiv == eiv and eiv > 0) else 0.15
        m = (iv / 0.15) ** P[21]
        w *= min(1.6, max(0.6, m))
    if hmm >= P[22]:
        w = min(w, P[23])
    return w


@njit(cache=True)
def sim_trade(i, P, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm, dte, pdlv):
    """One trade under parameters P. Returns (exit price, reason code, minute index k)."""
    a = off[i]
    n = off[i + 1] - a
    e = entry[i]
    iv0 = eiv[i]
    iv0b = iv0 if iv0 == iv0 else 0.15                 # v20's buffer IV
    iv0s = iv0 if (iv0 == iv0 and iv0 != 0.0) else 0.15  # failed_breakout_sigma's IV
    sig_min = iv0s / math.sqrt(252.0 * 375.0)
    sg = 1.0 if ce[i] else -1.0
    pd_bb = P[13] * iv0b * espot[i] * math.sqrt(60.0 / 375.0 / 252.0)
    stop = P[0]
    if P[31] > 0.0 and dte[i] == 2:
        stop = P[31]
    fl_ok = P[15] > 0.0 and not (iv0 > P[17])      # (entry_iv or 0) > iv_max: NaN never exceeds -> floor acts
    peak = e
    ltp_on = False
    ltp_g = 0.0
    iv_armed = False
    last = -1
    ev = 0.0          # EWMA of the option's squared one-minute log return (touch trail)
    nv = 0
    prev_c = e
    for k in range(n):
        j = a + k
        if hmm[j] > P[37]:
            break
        # ---- the resting stop, from the previous minute's state ------------------------------------------------
        if k == 0:
            held_p = 0
            hm_p = ehm[i]
        else:
            held_p = held[j - 1]
            hm_p = hmm[j - 1]
        pg = peak / e - 1.0
        if pg < P[1]:
            st = stop
            if hm_p >= P[32] and P[33] < st:
                st = P[33]
            lvl = e * (1.0 - st)
        else:
            w = _width(P, held_p, hm_p, iv0)
            tl = pg - w
            if pg >= P[5]:
                tl = max(tl, pg - min(P[6], w))
            lvl = e * (1.0 + max(P[7], tl))
        base_lvl = lvl
        kind = -1
        if fl_ok and (peak - e) * LOT >= P[15]:
            keep = max(P[16], P[18] * (peak - e) * LOT)
            x = e + keep / LOT
            x += charges(e, x, LOT) / LOT
            x = min(x, peak)
            if x > lvl:
                lvl = x
        fl_lvl = lvl
        if P[29] > 0.0 and pg >= P[35] and nv >= 5:
            dist = P[29] * math.sqrt(ev) * math.sqrt(P[30]) * peak
            x = min(max(e, peak - dist), peak)
            if x > lvl:
                lvl = x
                kind = 13
        if l[j] <= lvl:
            px = min(lvl, o[j])
            if kind == 13 and lvl > fl_lvl + 1e-9:
                return px, 13, k
            if lvl > base_lvl + 1e-9:
                return px, 3, k
            if lvl < e - 1e-9:
                return px, 0, k
            if lvl <= e + 1e-9:
                return px, 1, k
            return px, 2, k
        # ---- closed-minute decisions -----------------------------------------------------------------------------
        hk = held[j]
        mk = hmm[j]
        ck = c[j]
        why = -1
        if P[36] < 9.0 and h[j] >= e * (1.0 + P[36]) - 1e-9:
            return max(e * (1.0 + P[36]), o[j]), 4, k
        if P[10] == 1.0:
            lv_t = P[8]
            if P[34] < 9.0 and hk >= P[9]:
                span = max(1.0, END_HM - (ehm[i] + P[9]))
                lv_t = P[8] + (P[34] - P[8]) * min(1.0, (hk - P[9]) / span)
            if hk >= P[9] and h[j] >= e * (1.0 + lv_t) - 1e-9:
                return max(e * (1.0 + lv_t), o[j]), 4, k
        else:
            g = ck / e - 1.0
            lv_t = P[8]
            if P[34] < 9.0 and hk >= P[9]:
                span = max(1.0, END_HM - (ehm[i] + P[9]))
                lv_t = P[8] + (P[34] - P[8]) * min(1.0, (hk - P[9]) / span)
            on = hk >= P[9]
            if on and (not ltp_on) and ltp_g >= lv_t:
                return ck, 4, k
            if on and g >= lv_t:
                return e * (1.0 + lv_t), 4, k
            ltp_on = on
            ltp_g = g
        if mk < END_HM:
            s = sc[j]
            if P[11] >= 0.0:
                if ce[i]:
                    if s <= hi[i] - P[11] * (hi[i] - lo[i]):
                        why = 5
                else:
                    if s >= lo[i] + P[11] * (hi[i] - lo[i]):
                        why = 5
            if why < 0 and P[12] >= 0.0:
                hf = max(1.0, float(hk))
                wrong = (1.0 - s / hi[i]) if ce[i] else (s / lo[i] - 1.0)
                if wrong >= P[12] * sig_min * math.sqrt(hf):
                    why = 6
            if why < 0 and P[13] >= 0.0 and pdlv[i] == pdlv[i] and hk >= P[14]:
                if sg * (s - (pdlv[i] + sg * pd_bb)) <= 0.0:
                    why = 7
            if why < 0 and P[20] < 9.0 and not iv_armed and max(peak, h[j]) >= e * (1.0 + P[19]):
                iv_armed = True
                ivk = iv[j]
                if iv0 == iv0 and ivk == ivk and ck > e and ivk - iv0 >= P[20]:
                    why = 8
            if why < 0 and hk >= P[24] and max(peak, h[j]) < e * (1.0 + P[25]) and ck < e * (1.0 - P[26]):
                why = 11
            if why < 0 and P[27] > 0.0 and hk >= P[28] and ck < e:
                d = abs(dl[j])
                if d == d and d > 0.02:
                    rem = END_HM - mk
                    ivk = iv[j]
                    ivk = ivk if (ivk == ivk and ivk > 0) else iv0s
                    dS = (e - ck) / d
                    sd = ivk / math.sqrt(252.0 * 375.0) * s * math.sqrt(max(1.0, float(rem)))
                    pt = 2.0 * _ncdf(-dS / sd)
                    if pt < P[27]:
                        why = 12
        if why >= 0:
            if k + 1 < n and P[38] == 0.0:
                return o[j + 1], why, k
            return ck, why, k
        if h[j] > peak:
            peak = h[j]
        if ck > 0 and prev_c > 0:
            r = math.log(ck / prev_c)
            ev = r * r if nv == 0 else ev + (r * r - ev) * (2.0 / 21.0)
            nv += 1
        prev_c = ck
        last = k
    if last < 0:
        return e, 10, -1
    return c[a + last], 9, last


@njit(cache=True)
def _sim_all(P, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm, dte, pdlv):
    n_tr = len(entry)
    px = np.empty(n_tr)
    why = np.empty(n_tr, dtype=np.int64)
    kk = np.empty(n_tr, dtype=np.int64)
    for i in range(n_tr):
        a, b, cc = sim_trade(i, P, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm, dte, pdlv)
        px[i] = a
        why[i] = b
        kk[i] = cc
    return px, why, kk


def sim_all(D, P):
    return _sim_all(np.asarray(P, dtype=np.float64), *args(D))


@njit(cache=True)
def nets(px, entry, slip):
    out = np.empty(len(px))
    for i in range(len(px)):
        ee = entry[i] + slip
        x = px[i] - slip
        out[i] = (x - ee) * LOT - charges(ee, x, LOT)
    return out


@njit(cache=True)
def _stats(v, sess):
    """net, PF, Sharpe, Sortino (daily, sessions padded with zeros, x sqrt 252), max drawdown of trade sequence v."""
    tot = 0.0
    gw = 0.0
    gl = 0.0
    ss = 0.0
    dn = 0.0
    cum = 0.0
    pk = 0.0
    dd = 0.0
    for x in v:
        tot += x
        if x > 0:
            gw += x
        else:
            gl -= x
        cum += x
        pk = max(pk, cum)
        dd = min(dd, cum - pk)
    mu = tot / sess
    for x in v:
        ss += (x - mu) ** 2
        if x < 0:
            dn += x * x
    ss += (sess - len(v)) * mu * mu
    sd = math.sqrt(ss / sess)
    if sd == 0:
        sd = 1e-9
    dnv = math.sqrt(dn / sess)
    if dnv == 0:
        dnv = 1e-9
    return tot, gw / max(1e-9, gl), mu / sd * math.sqrt(252.0), mu / dnv * math.sqrt(252.0), dd


@njit(cache=True, parallel=True)
def _batch(Pm, slip, base_px, p1, s_all, s1, s2, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi,
           lo, ehm, dte, pdlv):
    nrow = Pm.shape[0]
    n_tr = len(entry)
    out = np.empty((nrow, 18))
    n1 = 0
    for i in range(n_tr):
        if p1[i]:
            n1 += 1
    for r in prange(nrow):
        P = Pm[r]
        px = np.empty(n_tr)
        nchg = 0
        win = 0
        for i in range(n_tr):
            a, _b, _c = sim_trade(i, P, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm,
                                  dte, pdlv)
            px[i] = a
            if abs(a - base_px[i]) > 1e-9:
                nchg += 1
        v = nets(px, entry, 0.0)
        v1 = nets(px, entry, slip)
        a1 = np.empty(n1)
        a2 = np.empty(n_tr - n1)
        q1 = 0.0
        q1s = 0.0
        qs = 0.0
        i1 = 0
        i2 = 0
        for i in range(n_tr):
            if v[i] > 0:
                win += 1
            qs += v1[i]
            if p1[i]:
                a1[i1] = v[i]
                i1 += 1
                q1s += v1[i]
            else:
                a2[i2] = v[i]
                i2 += 1
        tot, pf, sh, so, dd = _stats(v, s_all)
        t1, pf1, sh1, _so1, dd1 = _stats(a1, s1)
        t2, pf2, sh2, _so2, dd2 = _stats(a2, s2)
        q1 = t1
        out[r, 0] = tot
        out[r, 1] = q1
        out[r, 2] = t2
        out[r, 3] = pf
        out[r, 4] = sh
        out[r, 5] = so
        out[r, 6] = dd
        out[r, 7] = pf1
        out[r, 8] = sh1
        out[r, 9] = dd1
        out[r, 10] = pf2
        out[r, 11] = sh2
        out[r, 12] = dd2
        out[r, 13] = qs
        out[r, 14] = q1s
        out[r, 15] = qs - q1s
        out[r, 16] = win / n_tr
        out[r, 17] = nchg
    return out


def sessions():
    import v22g
    s1, s2 = v22g.sessions()
    return s1 + s2, s1, s2


def batch(D, Pm, slip=1.0, base_px=None):
    Pm = np.ascontiguousarray(np.atleast_2d(Pm), dtype=np.float64)
    if base_px is None:
        base_px = sim_all(D, default())[0]
    s, s1, s2 = sessions()
    return _batch(Pm, float(slip), base_px, D["p1"], float(s), float(s1), float(s2), *args(D))


@njit(cache=True, parallel=True)
def _block_nets(Pm, blk, nblk, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm, dte,
                pdlv):
    """Per row: sum and sum of squares of trade nets in each time block (for CSCV / PBO and bootstraps)."""
    nrow = Pm.shape[0]
    n_tr = len(entry)
    S = np.zeros((nrow, nblk))
    Q = np.zeros((nrow, nblk))
    for r in prange(nrow):
        P = Pm[r]
        for i in range(n_tr):
            a, _b, _c = sim_trade(i, P, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm,
                                  dte, pdlv)
            ee = entry[i]
            v = (a - ee) * LOT - charges(ee, a, LOT)
            S[r, blk[i]] += v
            Q[r, blk[i]] += v * v
    return S, Q


def block_nets(D, Pm, blk, nblk):
    Pm = np.ascontiguousarray(np.atleast_2d(Pm), dtype=np.float64)
    return _block_nets(Pm, np.asarray(blk, dtype=np.int64), int(nblk), *args(D))


@njit(cache=True, parallel=True)
def _trade_nets(Pm, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm, dte, pdlv):
    nrow = Pm.shape[0]
    n_tr = len(entry)
    out = np.empty((nrow, n_tr))
    for r in prange(nrow):
        P = Pm[r]
        for i in range(n_tr):
            a, _b, _c = sim_trade(i, P, off, o, h, l, c, sc, iv, dl, hmm, held, entry, eiv, espot, ce, hi, lo, ehm,
                                  dte, pdlv)
            ee = entry[i]
            out[r, i] = (a - ee) * LOT - charges(ee, a, LOT)
    return out


def trade_nets(D, Pm):
    Pm = np.ascontiguousarray(np.atleast_2d(Pm), dtype=np.float64)
    return _trade_nets(Pm, *args(D))


def results(D, P, slip=0.0):
    """lab-style result dicts (d, entry, exit, net, why, k) for comparison with lab.run."""
    px, why, kk = sim_all(D, P)
    v = nets(px, D["entry"], slip)
    return [{"d": D["d"][i], "entry": round(D["entry"][i] + slip, 2), "exit": round(float(px[i]) - slip, 2), "net": float(v[i]),
             "why": REASONS[why[i]], "k": int(kk[i])} for i in range(len(px))]


class EngineRule:
    """A lab.Rule that replays the engine's exits for parameters P, so the lab's own tools (v23.gate, v23.report,
    v23.boot_dd, v23.account, lab.run with slippage) score engine candidates unchanged. Exits are computed for the
    trades passed to lab.run (keyed by trade date: one trade a session)."""

    def __init__(self, P, name="engine rule"):
        self.P = np.asarray(P, dtype=np.float64)
        self.name = name
        self._x: dict = {}

    def start(self, t, mem):
        if t["d"] not in self._x:
            D = pack([t])
            px, why, k = sim_all(D, self.P)
            self._x[t["d"]] = (float(px[0]), int(why[0]), int(k[0]))
        mem["x"] = self._x[t["d"]]

    def stop_level(self, p):
        return None

    def stop_reason(self, p, lv):
        return "STOP"

    def on_close(self, s):
        px, why, k = s.mem["x"]
        if s.k == k and why not in (9, 10):
            return (REASONS[why], px)
        return None
