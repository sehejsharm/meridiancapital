"""v23 study, regime family (Dec 2026): exit settings chosen per regime known AT ENTRY, and in-trade volatility-path
exits, on top of "v22 prospect final" (`v23.Base` = v22r.Package). Research only; entries, sizing and the lot ladder
are untouched.

Pieces
------
`PBase(**over)`   v22 prospect final with every exit setting a per-trade parameter (dict `DEF`). `PBase()` is
                  `v23.Base()` trade for trade (checked in v23_regime_study.py). `params(t)` returns the overrides for
                  one trade; the default returns `over` for every trade.
                  Settings: stop (hard stop below entry before break-even), be (break-even trigger), w0 / w1 / wT
                  (trail width at entry / after wT minutes held), run_at / run_gap (runner lock), ltp / ltp_min (late
                  take-profit level and holding time), rb_r (REVERSE_BRK fraction of the channel), sig_k (FAILED_BRK
                  sigma multiple), pd_k (PDAY_LOST buffer x 60-minute expected move), iv_x / iv_d (IV_GAIN first touch
                  and IV rise; iv_d None = off), fl_T / fl_f / fl_iv (rupee floor arm per lot, kept share of it, entry IV
                  ceiling; fl_iv -1 = no floor, 9 = floor on every trade).
`features(t)`     the regime variables of one trade, all known at entry (see its docstring).
`Regime(var, cut, lo, hi)`  PBase with overrides `lo` when features(t)[var] <= cut and `hi` above it (a trade whose
                  feature is unknown keeps the base settings).
`VolPath(...)`    PBase + an exit for trades that are not working, from the volatility path since entry (the
                  expected carry of a long option, 0.5 gamma S^2 (realised var - implied var), is negative when NIFTY's
                  realised volatility since entry is well under the contract's implied volatility).

Multi-day features read the NIFTY minute file (`MERIDIAN_LAB_DATA/index_NIFTY.parquet`) for sessions BEFORE the
trade's day only; when it is missing (other markets) they are None and those trades keep the base settings.
"""
from __future__ import annotations

import bisect
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v22r  # noqa: E402
import v23  # noqa: E402

LOT = lab.LOT
ANN = math.sqrt(252 * 375)        # minutes in a year, square root (per-minute vol -> annual)

DEF = dict(stop=0.30, be=0.20, w0=0.275, w1=0.20, wT=180, run_at=0.90, run_gap=0.10, ltp=0.40, ltp_min=180,
           rb_r=1.0, sig_k=1.0, pd_k=0.2, iv_x=0.25, iv_d=0.04, fl_T=2500, fl_f=0.25, fl_iv=0.20)


class PBase(v23.Base):
    def __init__(self, name=None, **over):
        super().__init__(name=name or ("PBase " + " ".join(f"{k}={v}" for k, v in sorted(over.items()))))
        bad = set(over) - set(DEF)
        if bad:
            raise ValueError(bad)
        self.over = dict(over)

    def params(self, t):
        return self.over

    def start(self, t, mem):
        P = dict(DEF)
        P.update(self.params(t))
        # inherited code reads these attributes; trades are simulated one at a time, start() runs before each
        self.ltp_level, self.ltp_min = P["ltp"], P["ltp_min"]
        self.RB_R, self.SIG_K = P["rb_r"], P["sig_k"]
        self.iv_x, self.iv_d = P["iv_x"], P["iv_d"]
        self.fl_T, self.fl_f, self.fl_ivmax = P["fl_T"], P["fl_f"], P["fl_iv"]
        self.k = P["pd_k"]
        super().start(t, mem)
        mem["P"] = P

    def width(self, p):
        P = p.mem["P"]
        return P["w0"] + (P["w1"] - P["w0"]) * min(1.0, p.held / P["wT"])

    def _lv(self, p):
        """The v21 ladder (hard stop, break-even, trail, runner lock) with this trade's settings, no floor."""
        P = p.mem["P"]
        pg = p.peak / p.entry - 1
        if pg < P["be"] - 1e-12:
            return p.entry * (1 - P["stop"])
        w = self.width(p)
        tl = pg - w
        if pg >= P["run_at"]:
            tl = max(tl, pg - min(P["run_gap"], w))
        return p.entry * (1 + max(0.0, tl))

    def stop_level(self, p):
        lv = self._lv(p)
        x = self.floor_price(p, p.peak)
        return lv if x is None else max(lv, x)

    def stop_reason(self, p, lv):
        if lv > self._lv(p) + 1e-9:
            return "FLOOR"
        return lab.Rule.stop_reason(self, p, lv)


# ------------------------------------------------------------------------------------------------------------------
# regime features (known at entry)
# ------------------------------------------------------------------------------------------------------------------
_DAYS: dict | None = None


def _daily():
    """Per session from the NIFTY minute file: (open 09:15, close 15:29/last, high, low, minute realised variance)."""
    global _DAYS
    if _DAYS is not None:
        return _DAYS
    path = os.path.join(os.environ.get("MERIDIAN_LAB_DATA", os.path.join(os.path.dirname(HERE), "hf")),
                        "index_NIFTY.parquet")
    _DAYS = {}
    if not os.path.exists(path):
        return _DAYS
    import numpy as np
    import pandas as pd
    x = pd.read_parquet(path, columns=["timestamp", "open", "high", "low", "close", "trading_day"])
    x["hm"] = x.timestamp.dt.strftime("%H:%M")
    x = x[(x.hm >= "09:15") & (x.hm <= "15:29")].drop_duplicates(["trading_day", "hm"], keep="last")
    for d, g in x.groupby("trading_day"):
        g = g.sort_values("hm")
        if len(g) < 300:
            continue
        c = g.close.to_numpy(float)
        r = np.diff(np.log(c))
        _DAYS[str(d)[:10]] = (float(g.open.iloc[0]), float(c[-1]), float(g.high.max()), float(g.low.min()),
                              float((r * r).sum()), len(r))
    return _DAYS


_IVHIST: list | None = None


def _ivhist():
    global _IVHIST
    if _IVHIST is None:
        _IVHIST = sorted((str(t["d"])[:10], float(t["entry_iv"])) for t in v23.trades() if t["entry_iv"] == t["entry_iv"])
    return _IVHIST


_FEAT: dict = {}


def features(t):
    """Regime variables of one trade, all known at entry (None when not computable):
      iv      entry IV (Black-Scholes, the program's own)
      ivrel   entry IV / median entry IV of this strategy's trades in the previous 60 sessions (>= 8 of them)
      vrp60   NIFTY realised vol of the last 60 minutes before entry (1-minute log returns, annualised) / entry IV
      vrp20d  NIFTY realised vol over the previous 20 sessions (1-minute returns, intraday only) / entry IV
      brk     channel height / (spot x entry IV per minute x sqrt(90)): breakout channel in sigma units
      dte     days to expiry (2-6)
      tod     entry minute of the day (minutes after 09:15)
      gap     |today's 09:15 open / previous close - 1| / (entry IV / sqrt(252))
      trend   NIFTY's move from today's open to entry in the trade's direction / (spot x IV/min x sqrt(minutes))
      pdist   distance from entry spot to the previous session's high (CE) / low (PE) in the trade's direction,
              / (spot x IV per minute x sqrt(60)); negative = already past it
    """
    key = (str(t["d"])[:10], t["ehm"], t["right"], t["strike"])
    if key in _FEAT:
        return _FEAT[key]
    d = str(t["d"])[:10]
    iv = float(t["entry_iv"]) if t["entry_iv"] == t["entry_iv"] and t["entry_iv"] else 0.15
    es = float(t["entry_spot"])
    sm = iv / ANN                                  # per-minute vol
    ce = t["right"] == "CE"
    pre = [float(x) for x in t["pre_sc"]]
    f = dict(iv=iv, dte=float(t["dte"]), tod=float(lab.mins(t["ehm"]) - 555))
    f["brk"] = (t["channel_high"] - t["channel_low"]) / (es * sm * math.sqrt(90))
    w = pre[-61:]
    if len(w) >= 31:
        r = [math.log(b / a) for a, b in zip(w[:-1], w[1:])]
        f["vrp60"] = math.sqrt(sum(x * x for x in r) / len(r)) * ANN / iv
    else:
        f["vrp60"] = None
    days = _daily()
    keys = sorted(days)
    i = bisect.bisect_left(keys, d)               # sessions strictly before today
    prev = keys[max(0, i - 20):i]
    if len(prev) >= 10:
        rv = sum(days[k][4] for k in prev) / sum(days[k][5] for k in prev)
        f["vrp20d"] = math.sqrt(rv) * ANN / iv
    else:
        f["vrp20d"] = None
    if i >= 1 and pre:
        pc, ph, pl = days[keys[i - 1]][1], days[keys[i - 1]][2], days[keys[i - 1]][3]
        op = pre[0]                                # 09:15 close as today's open proxy (known at entry)
        f["gap"] = abs(op / pc - 1) / (iv / math.sqrt(252))
        f["pdist"] = ((ph - es) if ce else (es - pl)) / (es * sm * math.sqrt(60))
    else:
        f["gap"] = f["pdist"] = None
    if pre:
        n = max(1, len(pre))
        mv = (es - pre[0]) if ce else (pre[0] - es)
        f["trend"] = mv / (es * sm * math.sqrt(n))
    else:
        f["trend"] = None
    hist = _ivhist()
    j = bisect.bisect_left(hist, (d, -1.0))
    lo_day = keys[max(0, i - 60)] if keys and i > 0 else None
    past = [v for dd, v in hist[:j] if lo_day is not None and dd >= lo_day]
    if len(past) >= 8:
        past.sort()
        med = past[len(past) // 2] if len(past) % 2 else 0.5 * (past[len(past) // 2 - 1] + past[len(past) // 2])
        f["ivrel"] = iv / med
    else:
        f["ivrel"] = None
    _FEAT[key] = f
    return f


class Regime(PBase):
    """Two regimes on one entry-time variable: settings `lo` when features(t)[var] <= cut, `hi` when above,
    the base's settings when the feature is unknown."""

    def __init__(self, var, cut, lo=None, hi=None, name=None):
        super().__init__(name=name or f"regime {var}<={cut}: {lo or {}} | {hi or {}}")
        self.var, self.cut, self.lo, self.hi = var, cut, dict(lo or {}), dict(hi or {})

    def params(self, t):
        x = features(t).get(self.var)
        if x is None:
            return {}
        return self.lo if x <= self.cut else self.hi


class RegimeQ(Regime):
    """Regime with the cut at the `q` quantile of the feature over the loaded market's P1 trades (trades before
    v23.P1_END), for the cross-market check; on NIFTY with q=0.5 and var "iv" the cut is 0.1479."""

    def __init__(self, var, q=0.5, lo=None, hi=None, name=None):
        super().__init__(var, None, lo, hi, name=name or f"regime {var} q{q}: {lo or {}} | {hi or {}}")
        self.q = q

    def params(self, t):
        if self.cut is None:
            xs = sorted(features(x)[self.var] for x in v23.trades()
                        if str(x["d"]) < v23.P1_END and features(x)[self.var] is not None)
            self.cut = xs[int(self.q * len(xs))]
        return super().params(t)


class LowIVRevBrk(Regime):
    """The candidate of this study (post-hoc pick, see v23_regime_study.py stage D): v22 prospect final, except that
    on trades whose entry IV is 0.148 or less, REVERSE_BRK sells when NIFTY closes back 80% of the 90-minute channel
    height inside the channel from the breakout edge (CE: spot <= channel_high - 0.8 x (high - low); PE: spot >=
    channel_low + 0.8 x (high - low)), at the next minute's open, instead of 100% (the far edge). Above 0.148 the
    base's 100% stays. `cut`, `r` change the settings."""

    def __init__(self, cut=0.1479, r=0.8):
        super().__init__("iv", cut, dict(rb_r=r), {}, name=f"low-IV REVERSE_BRK {r} (entry IV <= {cut})")


# ------------------------------------------------------------------------------------------------------------------
# in-trade volatility path
# ------------------------------------------------------------------------------------------------------------------
class VolPath(PBase):
    """PBase + CARRY: on a closed minute (not 15:09) with at least `n_min` minutes held (and at most `n_max`, None =
    to 15:09), while the trade has not armed break-even (best price < +be), sell at the next open when
      * NIFTY's realised volatility over the last min(held, `win`) minutes (1-minute log returns of NIFTY closes,
        annualised) is below `rho` x the contract's IV at entry (the expected carry of the long option,
        0.5 gamma S^2 (sigma_real^2 - sigma_impl^2), is negative), and
      * NIFTY has made no progress in the trade's direction: signed (spot - entry spot) / (spot x IV/min x
        sqrt(held)) < `prog` (None = not required), and
      * optionally (`iv_drop`), the contract's IV now is at least `iv_drop` below its entry IV (vega loss).
    `once`: look only at the first closed minute with held >= n_min (a single check) instead of every minute.
    `regime`: optional (var, cut, side) - act only on trades whose features(t)[var] is <= cut (side "lo") or > cut."""

    def __init__(self, n_min=60, n_max=None, win=60, rho=0.7, prog=0.0, iv_drop=None, once=False, regime=None,
                 name=None, **over):
        super().__init__(name=name or f"carry n{n_min} w{win} rho{rho} prog{prog} ivd{iv_drop} once{once} {regime}",
                         **over)
        self.vp = dict(n_min=n_min, n_max=n_max, win=win, rho=rho, prog=prog, iv_drop=iv_drop, once=once)
        self.vp_regime = regime

    def start(self, t, mem):
        super().start(t, mem)
        act = True
        if self.vp_regime:
            var, cut, side = self.vp_regime
            x = features(t).get(var)
            act = x is not None and ((x <= cut) if side == "lo" else (x > cut))
        mem.update(vp_act=act, vp_sc=[float(t["entry_spot"])])

    def on_close(self, s):
        m = s.mem
        if "vp_sc" in m:
            m["vp_sc"].append(s.spot)
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09" or not m.get("vp_act"):
            return d
        V = self.vp
        if s.held < V["n_min"] or (V["n_max"] is not None and s.held > V["n_max"]):
            return None
        if V["once"] and m.get("vp_seen"):
            return None                       # `once`: only the first closed minute with held >= n_min is looked at
        m["vp_seen"] = True
        if max(s.peak, s.h) >= s.entry * (1 + m["P"]["be"]):
            return None
        iv0 = s.t["entry_iv"] if s.t["entry_iv"] == s.t["entry_iv"] and s.t["entry_iv"] else 0.15
        sc = m["vp_sc"][-(V["win"] + 1):]
        if len(sc) < 11:
            return None
        r = [math.log(b / a) for a, b in zip(sc[:-1], sc[1:])]
        rv = math.sqrt(sum(x * x for x in r) / len(r)) * ANN
        if rv >= V["rho"] * iv0:
            return None
        if V["prog"] is not None:
            es = float(s.t["entry_spot"])
            sg = 1 if s.t["right"] == "CE" else -1
            z = sg * (s.spot - es) / (es * iv0 / ANN * math.sqrt(max(1, s.held)))
            if z >= V["prog"]:
                return None
        if V["iv_drop"] is not None and not (s.iv == s.iv and iv0 - s.iv >= V["iv_drop"]):
            return None
        return "CARRY"


def _phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


class ArmProb(PBase):
    """PBase + ARMPROB: on a closed minute (not 15:09) with at least `n_min` minutes held (and from `from_hm` when
    given), while the trade has not armed break-even (best price < +be), compute the driftless probability that the
    option still reaches +be before 15:09: NIFTY must move m = (entry x (1 + be) - close) / |delta| in the trade's
    direction within L = minutes to 15:09; with sigma = the contract's IV at this close per minute, by the reflection
    principle P = 2 (1 - Phi(m / (spot x sigma x sqrt(L)))). Sell at the next open when P < `p`."""

    def __init__(self, p=0.10, n_min=30, from_hm=None, name=None, **over):
        super().__init__(name=name or f"armprob p{p} n{n_min} from {from_hm}", **over)
        self.ap = (p, n_min, from_hm)

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09":
            return d
        p, n_min, frm = self.ap
        if s.held < n_min or (frm and s.hm < frm):
            return None
        be = s.mem["P"]["be"]
        tgt = s.entry * (1 + be)
        if max(s.peak, s.h) >= tgt:
            return None
        dl = s.absdelta
        iv = s.iv if s.iv == s.iv and s.iv and s.iv > 0 else s.t["entry_iv"]
        if not dl or not iv or iv != iv:
            return None
        L = lab.mins("15:09") - lab.mins(s.hm)
        if L <= 0:
            return None
        z = (tgt - s.c) / dl / (s.spot * iv / ANN * math.sqrt(L))
        return "ARMPROB" if 2 * (1 - _phi(z)) < p else None


__all__ = ["DEF", "PBase", "Regime", "RegimeQ", "LowIVRevBrk", "VolPath", "ArmProb", "features", "v22r"]
