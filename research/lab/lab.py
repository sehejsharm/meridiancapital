"""Exit lab (rebuilt 14 Dec 2026 after the research container was lost): one simulator for every exit rule on the
v16 backtest's real entries (737 trades, May 2021 - May 2026, real NSE 1-minute data). Only the exit changes.

RULES FOR A RULE:
  * stop_level(p) is the price of an order resting at the exchange for the coming minute. It sees only what was known
    when that minute began (p = the previous minute's close state). The minute's low touching it fills it at the stop,
    or at the open if the minute opened below it (gap).
  * on_close(s) is a decision on a minute's close. Returning a reason sells at the NEXT minute's open (default), minus
    slippage. Returning (reason, price) sells at that price.
  * Everything still open sells at the 15:09 close ("EOD").
Slippage `slip` is charged on entry (+slip) and exit (-slip) per unit.
"""
from __future__ import annotations

import math
import os
import pickle
from dataclasses import dataclass, field

HERE = os.path.dirname(os.path.abspath(__file__))
LOT = 65
STOP, BE, TRAIL, RUN_AT, RUN_GAP, LATE_MIN, LATE = 0.45, 0.20, 0.20, 0.90, 0.10, 180, 0.40
# The tax on the option's sale. Every trade is charged today's rate (0.15% since 1 April 2026), as the question is
# what a rule would earn from now on. Totals published before 22 Dec 2026 used 0.10%: LAB_STT=0.001 gives them back.
STT = float(os.environ.get("LAB_STT", "0.0015"))


def charges(e: float, x: float, q: int = LOT) -> float:
    """Angel's charges on one round trip (Rs 20 an order, exchange, SEBI, stamp, STT, GST)."""
    b, s = e * q, x * q
    br = 40.0
    ex = (b + s) * 0.0003503
    sb = (b + s) * 1e-6
    return br + ex + sb + b * 0.00003 + s * STT + 0.18 * (br + ex + sb)


def mins(hm: str) -> int:
    return int(hm[:2]) * 60 + int(hm[3:5])


_cache: dict = {}


def load(which: str = "all") -> list[dict]:
    path = os.path.join(HERE, "trades_all.pkl")
    if path not in _cache:
        with open(path, "rb") as fh:
            _cache[path] = sorted(pickle.load(fh), key=lambda t: t["d"])
    return list(_cache[path])


@dataclass
class State:
    t: dict
    k: int
    hm: str
    held: int
    entry: float
    peak: float
    peak_close: float
    peak_delta: float
    o: float | None = None
    h: float | None = None
    l: float | None = None
    c: float | None = None
    spot: float | None = None
    spot_h: float | None = None
    spot_l: float | None = None
    iv: float | None = None
    delta: float | None = None
    gamma: float | None = None
    theta: float | None = None
    vega: float | None = None
    T: float | None = None
    filled: bool = False
    mem: dict = field(default_factory=dict)

    @property
    def gain(self):
        return None if self.c is None else self.c / self.entry - 1

    @property
    def absdelta(self):
        return None if self.delta is None or self.delta != self.delta else abs(self.delta)


class Rule:
    name = "rule"

    def start(self, t, mem):
        pass

    def stop_level(self, p):
        return None

    def stop_reason(self, p, lv):
        return "STOP" if lv < p.entry - 1e-9 else ("BE" if lv <= p.entry + 1e-9 else "TRAIL")

    def on_close(self, s):
        return None


def _view(t, k, entry, peak, peak_close, peak_delta, mem, full, realistic):
    hm = t["hm"][k]
    s = State(t=t, k=k, hm=hm, held=mins(hm) - mins(t["ehm"]), entry=entry, peak=peak, peak_close=peak_close,
              peak_delta=peak_delta, mem=mem)
    if full:
        c = float(t["c"][k])
        o, h, l = (float(t["o"][k]), float(t["h"][k]), float(t["l"][k])) if realistic else (c, c, c)
        s.o, s.h, s.l, s.c = o, h, l, c
        s.spot, s.spot_h, s.spot_l = float(t["sc"][k]), float(t["sh"][k]), float(t["sl"][k])
        s.iv, s.delta, s.gamma, s.theta, s.vega, s.T = (float(t[x][k]) for x in ("iv", "delta", "gamma", "theta", "vega", "T"))
        s.filled = bool(t["filled"][k])
    return s


def _prev_view(t, k, entry, peak, peak_close, peak_delta, mem, realistic):
    if k == 0:
        s = State(t=t, k=-1, hm=t["ehm"], held=0, entry=entry, peak=peak, peak_close=peak_close,
                  peak_delta=peak_delta, mem=mem)
        s.o = s.h = s.l = s.c = entry
        s.spot = t["entry_spot"]
        s.iv, s.delta, s.gamma, s.theta, s.vega, s.T = (t["entry_iv"], t["entry_delta"], t["entry_gamma"],
                                                         t["entry_theta"], t["entry_vega"], t["entry_T"])
        return s
    return _view(t, k - 1, entry, peak, peak_close, peak_delta, mem, True, realistic)


def _result(t, x, reason, hm, k, slip):
    e = float(t["entry"]) + slip
    net = (x - e) * LOT - charges(e, x)
    return {"d": t["d"], "right": t["right"], "dte": t["dte"], "entry": round(e, 2), "exit": round(x, 2),
            "net": net, "why": reason, "xhm": hm, "k": k}


def simulate(t, rule, realistic=True, slip=0.0, exit_fill="next_open"):
    entry = float(t["entry"])
    mem: dict = {}
    rule.start(t, mem)
    peak = peak_close = entry
    pd0 = t.get("entry_delta")
    peak_delta = abs(pd0) if pd0 is not None and pd0 == pd0 else 0.0
    n = len(t["hm"])
    last = None
    for k in range(n):
        hm = t["hm"][k]
        if hm > "15:09":
            break
        p = _prev_view(t, k, entry, peak, peak_close, peak_delta, mem, realistic)
        lv = rule.stop_level(p)
        s = _view(t, k, entry, peak, peak_close, peak_delta, mem, True, realistic)
        if lv is not None and s.l <= lv:
            px = min(lv, s.o) if s.o < lv else lv
            return _result(t, px - slip, rule.stop_reason(p, lv), hm, k, slip)
        d = rule.on_close(s)
        if d is not None:
            if isinstance(d, tuple):
                reason, px = d
            else:
                reason = d
                if exit_fill == "close" or k + 1 >= n:
                    px = s.c
                else:
                    nxt = t["hm"][k + 1]
                    px = float(t["o"][k + 1]) if realistic else float(t["c"][k + 1])
                    hm = nxt
            return _result(t, px - slip, reason, hm, k, slip)
        peak = max(peak, s.h)
        peak_close = max(peak_close, s.c)
        if s.absdelta is not None:
            peak_delta = max(peak_delta, s.absdelta)
        last = (hm, s.c, k)
    if last is None:
        return _result(t, entry - slip, "NONE", t["ehm"], -1, slip)
    return _result(t, last[1] - slip, "EOD", last[0], last[2], slip)


def run(trades, rule, realistic=True, slip=0.0, exit_fill="next_open"):
    return [simulate(t, rule, realistic, slip, exit_fill) for t in trades]


def v16_level(peak_gain):
    lv = -STOP
    if peak_gain >= BE:
        lv = max(lv, 0.0, peak_gain - TRAIL)
    if peak_gain >= RUN_AT:
        lv = max(lv, peak_gain - min(RUN_GAP, TRAIL))
    return lv


class Baseline(Rule):
    """v16: stop -45%; at +20% the stop goes to entry and trails 20% of entry behind the best price; from +90% it trails
    10%; from 180 minutes held it sells at +40% (booked at +40%, or at the close if already above when it switched on)."""
    name = "v16 baseline"

    def start(self, t, mem):
        mem["prev_on"], mem["prev_g"] = False, 0.0

    def stop_level(self, p):
        return p.entry * (1 + v16_level(p.peak / p.entry - 1))

    def on_close(self, s):
        on = s.held >= LATE_MIN
        g = s.c / s.entry - 1
        if on and not s.mem["prev_on"] and s.mem["prev_g"] >= LATE:
            return ("LATE_TP", s.c)
        if on and g >= LATE:
            return ("LATE_TP", s.entry * (1 + LATE))
        s.mem["prev_on"], s.mem["prev_g"] = on, g
        return None


class V17(Baseline):
    name = "v17 baseline (stop -30%)"

    def stop_level(self, p):
        pg = p.peak / p.entry - 1
        lv = -0.30
        if pg >= BE:
            lv = max(lv, 0.0, pg - TRAIL)
        if pg >= RUN_AT:
            lv = max(lv, pg - min(RUN_GAP, TRAIL))
        return p.entry * (1 + lv)


class V18(V17):
    name = "v18 baseline (trail 27.5% -> 20% over 180 min)"

    def stop_level(self, p):
        pg = p.peak / p.entry - 1
        lv = -0.30
        if pg >= BE:
            w = 0.275 + (0.20 - 0.275) * min(1.0, p.held / 180)
            lv = max(lv, 0.0, pg - w)
            if pg >= RUN_AT:
                lv = max(lv, pg - min(RUN_GAP, w))
        return p.entry * (1 + lv)


def reverse_breakout(s, r=1.0):
    hi, lo = s.t["channel_high"], s.t["channel_low"]
    if s.t["right"] == "CE":
        return s.spot <= hi - r * (hi - lo)
    return s.spot >= lo + r * (hi - lo)


def failed_breakout_sigma(s, k=1.0, default_iv=0.15):
    iv = s.t["entry_iv"]
    iv = iv if iv == iv and iv else default_iv
    sigma = iv / math.sqrt(252 * 375)
    held = max(1.0, float(s.held))
    hi, lo = s.t["channel_high"], s.t["channel_low"]
    wrong = (1 - s.spot / hi) if s.t["right"] == "CE" else (s.spot / lo - 1)
    return wrong >= k * sigma * math.sqrt(held)


class V19(V18):
    """v19 = v18 + REVBRK (NIFTY closes back past the channel's far edge) + SIGBRK (1 sigma x sqrt(min) against)."""
    name = "v19"

    def __init__(self, sig_k=1.0, rb_r=1.0):
        self.SIG_K, self.RB_R = sig_k, rb_r

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None:
            return d
        if s.hm < "15:09" and reverse_breakout(s, self.RB_R):
            return "REVBRK"
        if s.hm < "15:09" and self.SIG_K is not None and failed_breakout_sigma(s, self.SIG_K):
            return "SIGBRK"
        return None
