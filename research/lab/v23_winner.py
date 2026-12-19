"""v23 study, winners family (Dec 2026): optimal stopping and change-point detection for trades in profit.

Every rule here is `v23.Base` (= v22 prospect final, `v22r.Package`) plus ONE extra exit for trades that are already
"armed" (best price since entry >= entry x (1 + `arm`)). Entries, sizing, the -30% stop, break-even, the v18 trail,
the runner lock, LATE_TP, the loser exits, IV_GAIN and the rupee floor are the base's and run first. Each rule's
`action` is either
    "sell"      : sell at the next minute's open (exit reason in capitals, below), only while the option closes above
                  entry x (1 + `min_gain`);
    a number w  : from the alarm on, a resting stop w (entry units) behind the best price, never below entry, never
                  above the best price, and never lower than the base's own stop (exit reason CP_TRAIL).
The alarm is computed on a closed minute and acts from the next minute (stop) or at the next open (sell): no
look-ahead. Not on the 15:09 minute.

NIFTY minute returns are measured in the trade's favour (calls +, puts -) and in units of the minute volatility
    sig = SIG_SCALE x entry IV / sqrt(252 x 375),   SIG_SCALE = 0.6
(on 2021-24 only, the realised standard deviation of post-entry NIFTY minute returns was 0.58 x the entry-IV value:
the option's IV prices the overnight gap and a risk premium as well). z_k = favourable return of minute k / sig.

Rules (all live-implementable: NIFTY minute closes, the option's minute bars, its IV / delta at each close):

  CusumExit(arm, kref, h, action)          Page's CUSUM for a fall in NIFTY's favourable drift. From the close of the
      minute the trade is armed: S = max(0, S + kref - z_k); alarm when S >= h. kref = (mu0 + mu1) / 2 in sigma units
      for a change from drift mu0 > 0 to mu1 (kref = 0: plain drawdown of the drift-free path; kref > 0 also
      accumulates evidence while NIFTY stalls). Exit reason CUSUM.

  BocpdExit(lam, c, arm, action, s0)       Adams & MacKay's Bayesian online change-point detection on z from 09:15 (the
      morning's NIFTY closes before entry included), Gaussian segments with unit variance and an N(0, s0^2) prior on
      each segment's mean, constant hazard 1/lam, run lengths truncated at 375. The predictive drift
      m = sum_r P(r | data) x E[mu | last r minutes]; alarm when the trade is armed and m <= -c. Exit reason BOCPD.

  TouchTrail(zq, N, mode)                  Probability-of-touch trail. Under a driftless Brownian model for the option
      price with volatility |delta| x NIFTY x sig (delta and NIFTY at the previous close), a level D below the best
      price is touched within tau minutes with probability 2 (1 - Phi(D / (vol sqrt(tau)))). D = zq x vol x
      sqrt(tau), tau = min(N, minutes left to 15:09) (N None: minutes left). mode "tighten": the stop is the higher of
      the base's and best - D (only once break-even is armed, never below entry); "replace": D / entry replaces the
      v18 width (27.5% -> 20%) inside the base trail (break-even, runner lock, floor and the -30% stop unchanged).
      Exit reason CP_TRAIL.

  RangeExit(q, measure, action, arm)       Exhaustion: today's NIFTY range so far (09:15 to now; "range") or the
      favourable move from today's 09:15 close ("move"), divided by entry IV x spot / sqrt(252), against the q-quantile
      of the same full-day statistic on 2021-24 trade days (`range_quantiles`, P1 only). Alarm when the trade is armed
      and the statistic is beyond that quantile. Exit reason RANGE.

  LateHold(c, lam, lag)                    LATE_TP made conditional on the change-point posterior: when the base would
      book LATE_TP (+40% after 180 minutes), hold instead while BOCPD's predictive drift m >= c (the trend is still
      on); the base trail keeps working. lag=1 is the live-implementable form (see the class). Exit reason LATE_TP.

  LateTick(c=None)                         The same LATE_TP executed as a resting +40% limit (robustness check, and a
      side finding in its own right).

Results (Dec 2026; chosen on 2021-24, 220 variants there, 7 looked at on 2024-26; `v23_winner_study.py`):
  * CUSUM, BOCPD sells / tightening, range exhaustion: every variant acting on more than a handful of trades is worse
    on 2021-24, most by 5-50% of that period's net. They sell more trades well than badly (e.g. 94 better, 48 worse)
    and still lose: the few winners they cut early are worth more than all the giveback they save.
  * TouchTrail(1.5, None, "tighten"): +1.0% net, 2024-26 +0.2%, fails the gate (3 of 6 years, deeper worst run in
    2024-26); neighbours on 2021-24 between -0.7% and +2.2%.
  * LateHold(0.1, 30, lag=1) passes v23.gate (+2.1% net, worst drawdown per lot about 12% shallower) but is an
    artefact of the lab's LATE_TP booking (a close at or above +40% books exactly +40%, so declining it gains whatever
    the close was above +40%): against the base executed the same way, a market sale at the next open makes it
    +0.1% (2024-26 negative) and a resting +40% limit -1.9%; worse on SENSEX, flat on BANKNIFTY. lag=0 is not
    implementable. Not a candidate.
  * LateTick(None): the base's own +40% late take-profit as a resting limit is +3.6% net (+2.1% if the high must
    trade 2 rupees through), better in both halves and on BANKNIFTY and SENSEX, but the worst drawdown is slightly
    deeper (fails the gate). It measures how much the lab's close-based booking understates a tick-executed LATE_TP.
"""
from __future__ import annotations

import math
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v23  # noqa: E402

SIG_SCALE = 0.6
_FEAT: dict = {}


def sig_minute(t):
    iv = t["entry_iv"]
    iv = iv if (iv == iv and iv and iv > 0) else 0.15
    return SIG_SCALE * iv / math.sqrt(252 * 375)


def zpath(t):
    """Favourable NIFTY minute returns in sigma units: (pre-entry z from 09:15, post-entry z per trade minute)."""
    key = ("z", t["d"])
    if key not in _FEAT:
        sg = 1.0 if t["right"] == "CE" else -1.0
        sm = sig_minute(t)
        pre = np.asarray(t["pre_sc"], float)
        zpre = sg * np.diff(pre) / pre[:-1] / sm if len(pre) > 1 else np.zeros(0)
        sc = np.concatenate([[t["entry_spot"]], np.asarray(t["sc"], float)])
        zpost = sg * np.diff(sc) / sc[:-1] / sm
        _FEAT[key] = (zpre, zpost)
    return _FEAT[key]


def bocpd_full(t, lam, s0=0.3, rmax=375):
    """Adams & MacKay's recursion over the day's NIFTY minutes from 09:15: (clock times, predictive favourable drift
    in sigma units per minute after each minute's close), pre-entry minutes first, then the trade's minutes."""
    key = ("bocpd", t["d"], lam, s0)
    if key in _FEAT:
        return _FEAT[key]
    zpre, zpost = zpath(t)
    z = np.concatenate([zpre, zpost])
    H = 1.0 / lam
    k0 = 1.0 / (s0 * s0)                      # prior precision in observation units
    p = np.array([1.0])                       # run-length probabilities
    s = np.array([0.0])                       # sum of the last r observations
    n = np.array([0.0])                       # r
    out = np.empty(len(z))
    for i, x in enumerate(z):
        mu = s / (n + k0)
        var = 1.0 + 1.0 / (n + k0)
        lik = np.exp(-0.5 * (x - mu) ** 2 / var) / np.sqrt(var)
        g = p * lik
        cp = g.sum() * H
        p = np.concatenate([[cp], g * (1 - H)])
        s = np.concatenate([[0.0], s + x])
        n = np.concatenate([[0.0], n + 1])
        if len(p) > rmax:
            p, s, n = p[:rmax], s[:rmax], n[:rmax]
        p = p / p.sum()
        out[i] = float((p * (s / (n + k0))).sum())
    hms = list(np.asarray(t["pre_hm"])[1:]) + list(np.asarray(t["hm"]))
    _FEAT[key] = (hms, out)
    return _FEAT[key]


def bocpd_drift(t, lam, s0=0.3):
    """Predictive favourable drift after each post-entry minute's close (array indexed like the trade's minutes)."""
    _hms, out = bocpd_full(t, lam, s0)
    return out[len(out) - len(t["hm"]):]


def _arm_hit(s, arm):
    return max(s.peak, s.h) >= s.entry * (1 + arm) - 1e-9


class WinBase(v23.Base):
    """Base + one alarm-driven exit for armed trades (see the module docstring). Subclasses set `alarm(s)`."""
    reason = "CP"

    def __init__(self, arm=0.20, action="sell", min_gain=0.0, name=None):
        super().__init__(name=name)
        self.w_arm, self.w_action, self.w_mingain = arm, action, min_gain

    def start(self, t, mem):
        super().start(t, mem)
        mem["w_on"] = False                 # trade armed
        mem["w_alarm"] = False

    def alarm(self, s):
        raise NotImplementedError

    def stop_level(self, p):
        lv = super().stop_level(p)
        if self.w_action != "sell" and p.mem.get("w_alarm"):
            x = p.entry * (1 + max(0.0, p.peak / p.entry - 1 - float(self.w_action)))
            lv = max(lv, min(x, p.peak))
        return lv

    def stop_reason(self, p, lv):
        if lv > v23.Base.stop_level(self, p) + 1e-9:
            return "CP_TRAIL"
        return super().stop_reason(p, lv)

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None:
            return d
        if not s.mem["w_on"] and _arm_hit(s, self.w_arm):
            s.mem["w_on"] = True
            self.on_arm(s)
        a = self.alarm(s) if s.mem["w_on"] else False
        if s.hm >= "15:09":
            return None
        if a:
            if self.w_action == "sell":
                if s.c > s.entry * (1 + self.w_mingain):
                    return self.reason
            else:
                s.mem["w_alarm"] = True
        return None

    def on_arm(self, s):
        pass


class CusumExit(WinBase):
    reason = "CUSUM"

    def __init__(self, arm=0.20, kref=0.0, h=4.0, action="sell", **kw):
        super().__init__(arm=arm, action=action, name=kw.pop("name", None) or f"cusum a{arm} k{kref} h{h} {action}",
                         **kw)
        self.cs_kref, self.cs_h = kref, h

    def on_arm(self, s):
        s.mem["cs"] = 0.0
        s.mem["cs_k"] = s.k                    # the arming minute's own return is not counted

    def alarm(self, s):
        if s.k == s.mem["cs_k"]:
            return False
        z = zpath(s.t)[1][s.k]
        s.mem["cs"] = max(0.0, s.mem["cs"] + self.cs_kref - z)
        return s.mem["cs"] >= self.cs_h


class BocpdExit(WinBase):
    reason = "BOCPD"

    def __init__(self, lam=60, c=0.05, arm=0.20, action="sell", s0=0.3, **kw):
        super().__init__(arm=arm, action=action, name=kw.pop("name", None) or f"bocpd l{lam} c{c} a{arm} {action}",
                         **kw)
        self.cp_lam, self.cp_c, self.cp_s0 = lam, c, s0

    def alarm(self, s):
        return bocpd_drift(s.t, self.cp_lam, self.cp_s0)[s.k] <= -self.cp_c


class TouchTrail(v23.Base):
    def __init__(self, zq=2.0, N=None, mode="tighten", name=None):
        super().__init__(name=name or f"touch z{zq} N{N} {mode}")
        self.tp_z, self.tp_N, self.tp_mode = zq, N, mode

    def dist(self, p):
        """D in price units for the coming minute, from the previous close's delta, NIFTY and clock."""
        dl = p.absdelta if p.absdelta is not None else 0.6
        vol = dl * p.spot * sig_minute(p.t)
        rem = max(1.0, lab.mins("15:09") - lab.mins(p.hm))
        tau = rem if self.tp_N is None else min(self.tp_N, rem)
        return self.tp_z * vol * math.sqrt(tau)

    def width(self, p):
        if self.tp_mode == "replace":
            return self.dist(p) / p.entry
        return super().width(p)

    def stop_level(self, p):
        lv = super().stop_level(p)
        if self.tp_mode == "tighten" and p.peak >= p.entry * (1 + 0.20) - 1e-9:
            x = max(p.entry, p.peak - self.dist(p))
            lv = max(lv, min(x, p.peak))
        return lv

    def stop_reason(self, p, lv):
        if self.tp_mode == "tighten" and lv > v23.Base.stop_level(self, p) + 1e-9:
            return "CP_TRAIL"
        return super().stop_reason(p, lv)


_RQ: dict = {}


def day_stats(t):
    """(full-day range, full-day favourable move from 09:15 close) / (entry IV x spot / sqrt(252)), to 15:09."""
    pre = np.asarray(t["pre_sc"], float)
    keep = np.asarray(t["hm"]) <= "15:09"
    hi = max(pre.max(), np.asarray(t["sh"], float)[keep].max())
    lo = min(pre.min(), np.asarray(t["sl"], float)[keep].min())
    iv = t["entry_iv"] if (t["entry_iv"] == t["entry_iv"] and t["entry_iv"]) else 0.15
    unit = iv * t["entry_spot"] / math.sqrt(252)
    sg = 1.0 if t["right"] == "CE" else -1.0
    best = hi if sg > 0 else lo
    return (hi - lo) / unit, sg * (best - pre[0]) / unit


def range_quantiles(q):
    """q-quantiles of the full-day statistics over 2021-24 trade days only (P1)."""
    if q not in _RQ:
        rows = [day_stats(t) for t in v23.trades() if str(t["d"]) < v23.P1_END]
        a = np.array(rows)
        _RQ[q] = (float(np.quantile(a[:, 0], q)), float(np.quantile(a[:, 1], q)))
    return _RQ[q]


class RangeExit(WinBase):
    reason = "RANGE"

    def __init__(self, q=0.9, measure="range", action="sell", arm=0.20, **kw):
        super().__init__(arm=arm, action=action, name=kw.pop("name", None) or f"range q{q} {measure} a{arm} {action}",
                         **kw)
        self.rg_q, self.rg_measure = q, measure
        self.lim = range_quantiles(q)[0 if measure == "range" else 1]

    def start(self, t, mem):
        super().start(t, mem)
        pre = np.asarray(t["pre_sc"], float)
        iv = t["entry_iv"] if (t["entry_iv"] == t["entry_iv"] and t["entry_iv"]) else 0.15
        mem.update(r_hi=pre.max(), r_lo=pre.min(), r_open=pre[0], r_unit=iv * t["entry_spot"] / math.sqrt(252),
                   r_sg=1.0 if t["right"] == "CE" else -1.0)

    def on_close(self, s):
        m = s.mem
        m["r_hi"], m["r_lo"] = max(m["r_hi"], s.spot_h), min(m["r_lo"], s.spot_l)
        return super().on_close(s)

    def alarm(self, s):
        m = s.mem
        if self.rg_measure == "range":
            x = (m["r_hi"] - m["r_lo"]) / m["r_unit"]
        else:
            best = m["r_hi"] if m["r_sg"] > 0 else m["r_lo"]
            x = m["r_sg"] * (best - m["r_open"]) / m["r_unit"]
        return x >= self.lim


class LateHold(v23.Base):
    """LATE_TP held back while the BOCPD predictive drift is >= c.

    lag=1 (the live-implementable form): the base's late take-profit is a sale AT +40% inside the minute that reaches
    it (the lab books it at +40%), so whether to hold during minute k must be decided from what was known when minute
    k began: the drift after minute k-1's close. At the close of a minute in which the base books LATE_TP:
    drift(k-1) < c -> the base's booking stands; else the trade was held through the minute, and it is sold at the
    next open if drift(k) < c, held on otherwise (the base trail keeps working). lag=0 decides on drift(k), which
    sees the very minute whose +40% it declines: NOT implementable (kept to show the artefact)."""

    def __init__(self, c=0.0, lam=60, s0=0.3, lag=1, name=None):
        super().__init__(name=name or f"latehold c{c} l{lam} lag{lag}")
        self.lh_c, self.lh_lam, self.lh_s0, self.lh_lag = c, lam, s0, lag

    def drift(self, s, k):
        _hms, out = bocpd_full(s.t, self.lh_lam, self.lh_s0)
        return out[len(out) - len(s.t["hm"]) + k]          # k = -1: the last NIFTY minute before the first trade minute

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None and (d == "LATE_TP" or (isinstance(d, tuple) and d[0] == "LATE_TP")):
            eod = s.hm >= "15:09"                            # a trade held into 15:09 sells at its close, as EOD
            if self.lh_lag == 0:
                if not eod and self.drift(s, s.k) >= self.lh_c:
                    s.mem["lh_held"] = True
                    return None
                return ("LATE_TP", s.c) if (eod and s.mem.get("lh_held")) else ("LATE_TP" if s.mem.get("lh_held") else d)
            if self.drift(s, s.k - 1) < self.lh_c and not s.mem.get("lh_held_above"):
                return d                                     # not held during this minute: +40% as the base
            if eod:
                return ("LATE_TP", s.c)
            if self.drift(s, s.k) < self.lh_c:
                return "LATE_TP"                             # held through the minute; release at the next open
            s.mem["lh_held_above"] = True
            return None
        s.mem["lh_held_above"] = False
        return d


class LateHoldTouch(LateHold):
    """LateHold(c, lam) and TouchTrail(zq, N, "tighten") together."""

    def __init__(self, c=0.0, lam=60, zq=1.5, N=None, name=None):
        super().__init__(c=c, lam=lam, name=name or f"latehold c{c} l{lam} + touch z{zq} N{N}")
        self.tt = TouchTrail(zq=zq, N=N, mode="tighten")

    def stop_level(self, p):
        lv = super().stop_level(p)
        if p.peak >= p.entry * 1.20 - 1e-9:
            x = max(p.entry, p.peak - self.tt.dist(p))
            lv = max(lv, min(x, p.peak))
        return lv

    def stop_reason(self, p, lv):
        if lv > v23.Base.stop_level(self, p) + 1e-9:
            return "CP_TRAIL"
        return super().stop_reason(p, lv)


class LateTick(v23.Base):
    """Robustness check of LateHold under a different LATE_TP execution model: the late take-profit is a resting sell
    limit at +40% from 180 minutes held, filled inside the minute whose high reaches it, at max(+40%, the minute's
    open) (the base's own close-based LATE_TP is switched off). With c set, the limit rests during minute k only while
    the BOCPD predictive drift after minute k-1's close is below c. c=None: the limit always rests (the base under
    this execution model). As a candidate in its own right (c=None): the same +40% / 180-minute late take-profit,
    executed as a resting limit instead of a decision on the minute's close. Exit reason LATE_TP."""

    def __init__(self, c=None, lam=30, s0=0.3, through=0.0, name=None):
        super().__init__(name=name or f"late tick c{c} l{lam} through{through}")
        self.ltp_level = 9.0                                 # the base's close-based LATE_TP off
        self.lt_c, self.lt_lam, self.lt_s0, self.lt_thr = c, lam, s0, through

    def on_close(self, s):
        # `through`: rupees the minute's high must trade above the limit for it to count as filled (queue risk)
        if s.held >= 180 and s.h >= s.entry * 1.40 + self.lt_thr - 1e-9:
            _hms, out = bocpd_full(s.t, self.lt_lam, self.lt_s0)
            if self.lt_c is None or out[len(out) - len(s.t["hm"]) + s.k - 1] < self.lt_c:
                return ("LATE_TP", max(s.entry * 1.40, s.o))
        return super().on_close(s)


class LateTickTouch(LateTick):
    """Post-hoc check only (both parts were chosen before, and seen on 2024-26): LateTick(None) + TouchTrail(1.5, None)."""

    def __init__(self, zq=1.5, N=None, through=0.0, name=None):
        super().__init__(c=None, through=through, name=name or f"late tick + touch z{zq} N{N}")
        self.tt = TouchTrail(zq=zq, N=N, mode="tighten")

    def stop_level(self, p):
        lv = super().stop_level(p)
        if p.peak >= p.entry * 1.20 - 1e-9:
            lv = max(lv, min(max(p.entry, p.peak - self.tt.dist(p)), p.peak))
        return lv

    def stop_reason(self, p, lv):
        if lv > v23.Base.stop_level(self, p) + 1e-9:
            return "CP_TRAIL"
        return super().stop_reason(p, lv)
