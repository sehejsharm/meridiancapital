"""v23 study, loser family (Dec 2026): exits for trades that are under water or have not got going, decided by a
probability of recovery. Every rule is `v23.Base` (v22 prospect final) with one loser exit added or replacing the
base's FAILED_BRK; entries, sizing, the -30% stop, break-even, trails, LATE_TP, REVERSE_BRK, PDAY_LOST, IV_GAIN and the
floor are the base's unless a rule says otherwise. Research only; real NSE minute data only (lab.py's fill rules).

Notation used by every rule (all known at the minute's close, no look-ahead):
  dir   +1 for a call, -1 for a put.
  t     minutes held, max(1, held) (as the base's FAILED_BRK).
  sigma NIFTY's volatility per minute. "entry252" = entry IV / sqrt(252 x 375) (the base's FAILED_BRK convention);
        "cal" = the contract's CURRENT Black-Scholes IV / sqrt(365 x 1440) (the time base of engine/greeks.py, whose
        IV and theta are per calendar year / day); "rv" = realized: sqrt((30 x cal^2 + sum r^2) / (30 + n)), r the
        NIFTY one-minute log returns since entry (a 30-minute prior at "cal").
  ref   "level" = the breakout level (channel high for a call, channel low for a put); "entry" = NIFTY at entry.
  y     dir x ln(NIFTY close / ref) / sigma: NIFTY's displacement in the trade's favour, in sigma units.

Why these are the same family as the base's FAILED_BRK: with NIFTY's drift per minute theta (in sigma units) and a
normal prior theta ~ N(a0 / n0, 1 / n0) (n0 = the prior's weight in minutes, a0 its pseudo-displacement), the
posterior after t minutes is N((a0 + y) / (n0 + t), 1 / (n0 + t)), so
      P(theta > 0 | data) < Phi(z)   <=>   (a0 + y) / sqrt(n0 + t) < z.
With ref = level, n0 = a0 = 0 and z = -1 this is FAILED_BRK (1 x sigma x sqrt(t) against the breakout level).

Rules:
  BayesBrk   replaces FAILED_BRK with the posterior rule above (exit reason BAYES_BRK; keep=True adds it beside
             FAILED_BRK). `rthet`: the drift must also beat the option's theta: P(theta > r | data) < Phi(z) with
             r = |theta per minute| / (|delta| x S x sigma). z = 0 with rthet is the expected-value rule: sell when the
             posterior mean drift no longer pays the option's theta (E[option change] = |delta| S sigma (mean - r) < 0).
  SPRT       Wald's sequential probability ratio test on y: H1 theta = th1 (the breakout continues) against H0 theta =
             th0; LLR_t = (th1 - th0) x (y - t (th1 + th0) / 2). Lower boundary A = ln(beta / (1 - alpha)): sell
             (SPRT_BRK). Upper boundary B = ln((1 - beta) / alpha): H1 accepted, the test stops for the trade.
             mode "replace" (instead of FAILED_BRK) or "add" (besides it); confirm=True: once H1 is accepted, the
             base's FAILED_BRK is switched off for the rest of the trade (lower_exit=False: only that).
  FirstPassage  while break-even is not armed (best price < +20%) and the option is below entry x (1 + x): the
             probability that NIFTY reaches the level that puts the option at entry x (1 + x) before the level that
             puts it at the -30% stop, and before 15:09, for a Brownian motion with drift nu and volatility sigma.
             Levels through the current |delta|: a = (entry (1 + x) - c) / (|delta| S sigma), b = (c - 0.7 entry) /
             (|delta| S sigma); nu = posterior mean (a0 + y_entry) / (n0 + t) (drift="post", ref entry) or 0 (drift=
             "zero"), minus theta's drift r (above), since theta moves both option levels away at the same rate. Sell
             (FP_LOW) when P < p, not before `min_held` minutes. Two-barrier formula: method of images (fp_two()).
  Survival   an empirical model fitted on 2021-24 only (v23_loser_study.py stage E): logistic P(the trade reaches
             break-even from here | g, t, y, IV change, minutes left); sell (SURV_LOW) when P < p.

RESULT (Dec 2026, v23_loser_study.py; 420 pre-registered variants chosen on 2021-24 only): NOTHING PASSES v23.gate.
  * Cutting under-water trades earlier costs money on 2021-24 in every family: FirstPassage (0 of 60 pass), MaxTest
    (0 of 24), Survival (1 of 6, a near no-op), the theta-adjusted expected-value rule (5 of 36, near no-ops whose
    neighbours lose), SPRT with linear boundaries (10 of 108, mostly no-ops). In the minutes before the base exits, with
    break-even not armed, holding beats selling at the next open on average in almost every cell of time held x NIFTY
    displacement x option loss x IV change: the base's loser exits already take the states where it does not.
  * FAILED_BRK is a sharp optimum of the Bayesian family on 2021-24: z = -1, no prior, from the breakout level; every
    other z, prior weight, offset, reference or volatility source is worse (BayesBrk, 2 of 158 pass: the base itself
    and a theta-adjusted copy that changes 3 trades).
  * NearStop on REVBRK + PDH (hold those signals within 12.5% of the -30% stop) is the one P1 plateau (delta 0.075 to
    0.15 all better on 2021-24, +5% to +12% of P1 net), with SPRT beside it +17% of P1 net; on 2024-26 every delta
    loses (-0.2% to -2.7% of P2 net), the random-hold placebo is not beaten on 2024-26 (p 0.39), and it loses on
    BANKNIFTY (-2% to -5% net) and SENSEX (-13% net). The SPRT part is a knife edge (its neighbours lose up to -6%).
  Rejected; kept so the result can be reproduced.
"""
from __future__ import annotations

import math
import os
import sys

from scipy.special import log_ndtr

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v23  # noqa: E402

S252 = math.sqrt(252 * 375)
SCAL = math.sqrt(365 * 1440)


# ------------------------------------------------------------------------------------------------------------------
# first passage of a Brownian motion with drift between two barriers, within a time limit
# ------------------------------------------------------------------------------------------------------------------
def _log_hit(c, nu, tau):
    """log P(T_c <= tau) for X_t = nu t + W_t from 0, c > 0: Phi((nu tau - c)/sqrt tau) + e^(2 nu c) Phi((-nu tau - c)/sqrt tau)."""
    st = math.sqrt(tau)
    l1 = log_ndtr((nu * tau - c) / st)
    l2 = 2 * nu * c + log_ndtr((-nu * tau - c) / st)
    m = max(l1, l2)
    return m + math.log(math.exp(l1 - m) + math.exp(l2 - m))


def fp_two(a, b, nu, tau, K=None):
    """P(X reaches +a before -b and before tau), X_t = nu t + W_t from 0 (unit variance per unit time), a, b > 0.
    Method of images: the density of hitting a before -b is e^(nu a - nu^2 s / 2) sum_k c_k / sqrt(2 pi s^3)
    e^(-c_k^2 / 2s), c_k = a + 2k(a + b); each term integrates in closed form (single-barrier hitting time with drift)."""
    if a <= 0:
        return 1.0
    if b <= 0 or tau <= 0:
        return 0.0
    w = a + b
    if K is None:                                # enough images that |c_K| >> sqrt(tau)
        K = int(math.ceil(4 * math.sqrt(tau) / (2 * w))) + 2
    tot = 0.0
    for k in range(-K, K + 1):
        c = a + 2 * k * w
        lg = nu * (a - c)
        if c > 0:
            tot += math.exp(lg + _log_hit(c, nu, tau))
        else:
            tot -= math.exp(lg + _log_hit(-c, -nu, tau))
    return min(1.0, max(0.0, tot))


def fp_inf(a, b, nu):
    """The tau -> infinity limit (scale function), for checking fp_two."""
    if abs(nu) < 1e-12:
        return b / (a + b)
    return (1 - math.exp(2 * nu * b)) / (math.exp(-2 * nu * a) - math.exp(2 * nu * b))


# ------------------------------------------------------------------------------------------------------------------
# common state
# ------------------------------------------------------------------------------------------------------------------
class _Loser(v23.Base):
    """v23.Base plus the per-minute NIFTY bookkeeping every loser rule needs."""

    def start(self, t, mem):
        super().start(t, mem)
        mem["lx_dir"] = 1 if t["right"] == "CE" else -1
        mem["lx_last"] = t["entry_spot"]
        mem["lx_ss"] = 0.0
        mem["lx_n"] = 0
        iv0 = t["entry_iv"]
        mem["lx_iv0"] = iv0 if (iv0 == iv0 and iv0 and iv0 > 0) else 0.15

    def _track_lx(self, s):
        m = s.mem
        if m.get("lx_k") == s.k:                 # once per minute (combined rules call it more than once)
            return
        m["lx_k"] = s.k
        r = math.log(s.spot / m["lx_last"])
        m["lx_ss"] += r * r
        m["lx_n"] += 1
        m["lx_last"] = s.spot

    def sigma(self, s, mode):
        m = s.mem
        if mode == "entry252":
            return m["lx_iv0"] / S252
        iv = s.iv if (s.iv is not None and s.iv == s.iv and s.iv > 0) else m["lx_iv0"]
        cal = iv / SCAL
        if mode == "cal":
            return cal
        if mode == "rv":
            return math.sqrt((30 * cal * cal + m["lx_ss"]) / (30 + m["lx_n"]))
        raise ValueError(mode)

    def disp(self, s, ref, sig):
        t = s.t
        if ref == "level":
            r = t["channel_high"] if s.mem["lx_dir"] == 1 else t["channel_low"]
        else:
            r = t["entry_spot"]
        return s.mem["lx_dir"] * math.log(s.spot / r) / sig

    def theta_drift(self, s, sig):
        """theta's drift against the trade in sigma units per minute: |theta per minute| / (|delta| S sigma)."""
        d, th = s.absdelta, s.theta
        if not d or th is None or th != th or d < 0.05:
            return 0.0
        return abs(th) / 1440.0 / (d * s.spot * sig)


# ------------------------------------------------------------------------------------------------------------------
class BayesBrk(_Loser):
    def __init__(self, z=-1.0, n0=0.0, a0=0.0, ref="level", vol="entry252", min_held=0, rthet=False, keep=False,
                 name=None):
        super().__init__()
        if not keep:
            self.SIG_K = None                    # the base's FAILED_BRK is replaced (keep=True: added beside it)
        self.bz, self.bn0, self.ba0, self.bref, self.bvol, self.bmin, self.brth = z, n0, a0, ref, vol, min_held, rthet
        self.name = name or f"BayesBrk z{z} n0{n0} a0{a0} {ref} {vol} m{min_held}{' th' if rthet else ''}{' keep' if keep else ''}"

    def on_close(self, s):
        self._track_lx(s)
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09" or s.held < self.bmin:
            return d
        sig = self.sigma(s, self.bvol)
        y = self.disp(s, self.bref, sig)
        t = max(1.0, float(s.held))
        r = self.theta_drift(s, sig) if self.brth else 0.0
        # posterior N((a0 + y) / (n0 + t), 1 / (n0 + t)); P(theta > r) < Phi(z)
        n = self.bn0 + t
        if ((self.ba0 + y) / n - r) * math.sqrt(n) < self.bz:
            return "BAYES_BRK"
        return None


class SPRT(_Loser):
    def __init__(self, th1=0.06, th0=-0.06, alpha=0.2, beta=0.2, ref="entry", vol="entry252", mode="replace",
                 confirm=False, lower_exit=True, name=None):
        super().__init__()
        # attributes prefixed sp_: Trigger already uses conf, Green / v20 other short names
        self.sp_th1, self.sp_th0, self.sp_ref, self.sp_vol = th1, th0, ref, vol
        self.sp_mode, self.sp_conf, self.sp_lower = mode, confirm, lower_exit
        self.sp_A, self.sp_B = math.log(beta / (1 - alpha)), math.log((1 - beta) / alpha)
        self.name = name or (f"SPRT h1 {th1} h0 {th0} a{alpha} b{beta} {ref} {mode}"
                             f"{' conf' if confirm else ''}{'' if lower_exit else ' noexit'}")

    def start(self, t, mem):
        super().start(t, mem)
        mem["sp_done"] = None                    # None: testing; "H1" / "H0" once decided

    def on_close(self, s):
        self._track_lx(s)
        m = s.mem
        llr = None
        if m["sp_done"] is None:
            sig = self.sigma(s, self.sp_vol)
            y = self.disp(s, self.sp_ref, sig)
            t = max(1.0, float(s.held))
            llr = (self.sp_th1 - self.sp_th0) * (y - t * (self.sp_th1 + self.sp_th0) / 2)
            if llr >= self.sp_B:
                m["sp_done"] = "H1"
        base_k = 1.0 if self.sp_mode == "add" else None
        self.SIG_K = None if (self.sp_conf and m["sp_done"] == "H1") else base_k
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09":
            return d
        if self.sp_lower and llr is not None and llr <= self.sp_A:
            m["sp_done"] = "H0"
            return "SPRT_BRK"
        return None


class FirstPassage(_Loser):
    def __init__(self, p=0.1, x=0.0, drift="zero", n0=30.0, a0=0.0, vol="cal", min_held=5, theta=True,
                 stop=0.30, replace=False, name=None):
        super().__init__()
        if replace:
            self.SIG_K = None
        self.fp_p, self.fp_x, self.fp_drift, self.fp_n0, self.fp_a0 = p, x, drift, n0, a0
        self.fp_vol, self.fp_min, self.fp_th, self.fp_stop = vol, min_held, theta, stop
        self.name = name or (f"FP p{p} x{x} {drift} n0{n0} {vol} m{min_held}{' th' if theta else ''}"
                             f"{' repl' if replace else ''}")

    def prob(self, s):
        e, c = s.entry, s.c
        d = s.absdelta
        if not d or d < 0.05:
            return None
        sig = self.sigma(s, self.fp_vol)
        unit = d * s.spot * sig                  # option rupees per sigma unit of NIFTY
        a = (e * (1 + self.fp_x) - c) / unit
        b = (c - (1 - self.fp_stop) * e) / unit
        tau = lab.mins("15:09") - lab.mins(s.hm)
        nu = 0.0
        if self.fp_drift == "post":
            t = max(1.0, float(s.held))
            nu = (self.fp_a0 + self.disp(s, "entry", sig)) / (self.fp_n0 + t)
        if self.fp_th:
            nu -= self.theta_drift(s, sig)
        return fp_two(a, b, nu, tau)

    def on_close(self, s):
        self._track_lx(s)
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09" or s.held < self.fp_min:
            return d
        if max(s.peak, s.h) >= s.entry * 1.20 or s.c >= s.entry * (1 + self.fp_x):
            return None
        pr = self.prob(s)
        if pr is not None and pr < self.fp_p:
            return "FP_LOW"
        return None


class Survival(_Loser):
    """Logistic model P(break-even reached from here) = 1 / (1 + exp(-(w . f))), f = (1, g, ln t, y_entry, y_level,
    dIV x 100, minutes left / 100), y in "entry252" sigma units; coefficients fitted on 2021-24 states only."""

    def __init__(self, w, p=0.1, min_held=5, name=None):
        super().__init__()
        self.sw, self.sp, self.smin = list(w), p, min_held
        self.name = name or f"Survival p{p} m{min_held}"

    def feats(self, s):
        sig = self.sigma(s, "entry252")
        t = max(1.0, float(s.held))
        div = (s.iv - s.mem["lx_iv0"]) * 100 if (s.iv is not None and s.iv == s.iv) else 0.0
        left = (lab.mins("15:09") - lab.mins(s.hm)) / 100
        return [1.0, s.c / s.entry - 1, math.log(t), self.disp(s, "entry", sig) / math.sqrt(t),
                self.disp(s, "level", sig) / math.sqrt(t), div, left]

    def on_close(self, s):
        self._track_lx(s)
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09" or s.held < self.smin:
            return d
        if max(s.peak, s.h) >= s.entry * 1.20 or s.c >= s.entry:
            return None
        z = sum(a * b for a, b in zip(self.sw, self.feats(s)))
        if 1 / (1 + math.exp(-z)) < self.sp:
            return "SURV_LOW"
        return None


class NearStop(_Loser):
    """The base's loser exits named in `which` (REVBRK, SIGBRK, PDH) are not taken on a minute whose close is within
    `delta` of the -30% stop, (c - 0.7 entry) / entry < delta, while break-even is not armed: the resting stop then
    decides. Why (expected value, not probability): with a resting stop at 0.7 entry the most a wrong-way drift can
    still cost is c - 0.7 entry (gaps aside), while a false alarm forfeits the trade's whole recovery; with drift nu
    E[X at min(tau, stop)] = nu E[min(tau, T_stop)], and for nu < 0 that is about -(distance to the stop) when the
    stop is near. Exit reasons unchanged."""

    def __init__(self, delta=0.10, which=("REVBRK", "SIGBRK", "PDH"), name=None):
        super().__init__()
        self.ns_d, self.ns_w = delta, tuple(which)
        self.ns_hold = False
        self.name = name or f"NearStop d{delta} {'+'.join(self.ns_w)}"

    def pday(self, s):
        if self.ns_hold and "PDH" in self.ns_w:
            return None
        return super().pday(s)

    def on_close(self, s):
        self._track_lx(s)
        hold = (s.c - 0.7 * s.entry) / s.entry < self.ns_d and max(s.peak, s.h) < s.entry * 1.20
        self.ns_hold = hold
        self.SIG_K = None if (hold and "SIGBRK" in self.ns_w) else 1.0
        self.RB_R = 99.0 if (hold and "REVBRK" in self.ns_w) else 1.0
        return super().on_close(s)


class MaxTest(_Loser):
    """Reflection principle on NIFTY's running maximum in the trade's favour since entry. Under H1 (the breakout
    continues: drift mu1 per minute in sigma units, mu1 = k / sqrt(60), i.e. k sigma sqrt(60) expected over an hour),
    the best favourable displacement M_t after t minutes satisfies
        P(M_t <= m) = Phi((m - mu1 t) / sqrt t) - exp(2 mu1 m) Phi((-m - mu1 t) / sqrt t).
    While break-even is not armed and the option is below entry, from `min_held` minutes: sell (MAX_LOW) when the
    observed M_t is so small that this probability is below alpha (H1 rejected at level alpha). sigma = `vol`."""

    def __init__(self, k=1.0, alpha=0.05, min_held=15, vol="rv", name=None):
        super().__init__()
        self.mx_mu, self.mx_a, self.mx_min, self.mx_vol = k / math.sqrt(60), alpha, min_held, vol
        self.name = name or f"MaxTest k{k} a{alpha} m{min_held} {vol}"

    def start(self, t, mem):
        super().start(t, mem)
        mem["mx_best"] = 0.0

    def on_close(self, s):
        self._track_lx(s)
        m = s.mem
        hi = s.spot_h if m["lx_dir"] == 1 else s.spot_l
        m["mx_best"] = max(m["mx_best"], m["lx_dir"] * math.log(hi / s.t["entry_spot"]))
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09" or s.held < self.mx_min:
            return d
        if max(s.peak, s.h) >= s.entry * 1.20 or s.c >= s.entry:
            return None
        sig = self.sigma(s, self.mx_vol)
        mm, t, mu = m["mx_best"] / sig, float(s.held), self.mx_mu
        st = math.sqrt(t)
        a = log_ndtr((mm - mu * t) / st)
        b = 2 * mu * mm + log_ndtr((-mm - mu * t) / st)
        p = math.exp(a) - math.exp(b)
        if p < self.mx_a:
            return "MAX_LOW"
        return None


class NearStopSPRT(NearStop, SPRT):
    """NearStop (REVBRK / PDH held near the stop) plus SPRT's lower-boundary exit beside FAILED_BRK (mode add)."""

    def __init__(self, delta=0.125, which=("REVBRK", "PDH"), th1=0.06, th0=0.0, alpha=0.3, beta=0.3, ref="entry",
                 name=None):
        SPRT.__init__(self, th1=th1, th0=th0, alpha=alpha, beta=beta, ref=ref, mode="add")
        self.ns_d, self.ns_w, self.ns_hold = delta, tuple(which), False
        self.name = name or f"NearStop d{delta} {'+'.join(self.ns_w)} + SPRT h1 {th1} h0 {th0} a{alpha} {ref}"
