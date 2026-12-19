"""v23 study, DRAWDOWN family (Dec 2026): excursion statistics and trade-sequence probability, on the exits of
"v22 prospect final" (`v23.Base` = `v22r.Package`). Research only; every rule here is a `lab.Rule` scored with v23.

Notation, per trade: e = entry premium, d0 = |entry delta| (0.6 if missing), S0 = NIFTY at entry, iv0 = the entry IV
(0.15 if missing), sm = iv0 / sqrt(252 x 375) (NIFTY's one-minute sigma), and the option's expected move over t
minutes EM(t) = d0 x S0 x sm x sqrt(t) (rupees of premium). held = minutes since the entry minute; g = close / e - 1;
mfe = best high since entry / e - 1 (this minute included); zn = (e - close) / EM(held), clipped to [-3, 3].

Rules (each adds one exit to the base and leaves every base exit in place; reasons in capitals):

  DeadState(p_star, min_held, mode="p")   DEAD: on a closed minute (not 15:09) with held >= min_held and the close
      below entry, sell at the next open when the conditional probability that the trade ends profitable, from a
      logistic model fitted on 2021-24 states of the base ONLY, is below p_star:
          logit P = 0.1491 + 0.0708 ln(held) - 34.9281 g + 1.3814 mfe - 2.4054 zn - 0.3656 [call] + 8.4133 g ln(held)
      mode="ev": instead sell when the fitted expected value of holding minus selling now (OLS on the same features,
      2021-24 underwater states) is below -c rupees per lot.
  OptSigmaStop(m, t_min)   OSTOP: a starting stop m expected moves below entry that widens with the square root of
      time, entry - m x EM(max(held, t_min)), used only while it is above the base's stop (so never below -30%,
      never after break-even arms). Resting, like the base's stop.
  AfternoonDead(from_hm, mfe_max, below)   DEAD_PM: from that clock time, a trade whose best price never reached
      +mfe_max and whose close is at or below -below is sold at the next open.
  SeqTight(trigger, action)   exits that depend on the trader's own recent results (known before entry): trigger
      ("losses", k) = the last k trades all lost; ("dd", x) = the per-lot equity of this rule's own past trades is
      at least x rupees below its peak. action ("stop", s) = hard stop at -s instead of -30%; ("sig", k) =
      FAILED_BRK at k sigma instead of 1. Needs `run_seq` (the rule must see its own past results).
  DayTight(flag, action)   the same actions on days flagged at entry: ("iv_lo", x) entry IV <= x; ("pr_lo", x)
      previous session's range / close <= x; ("chan_lo", x) the 90-minute channel's height / spot <= x;
      ("late", "11:30") entry at or after that time; ("dte", 2); ("side", "CE"); actions as SeqTight plus
      ("rb", r) = REVERSE_BRK at r channel heights.

Results (Dec 2026, 65 pre-registered variants, chosen on 2021-24 only; ratios only, the repository holds no rupees):
  * No variant passes v23.gate. 16 of 65 were eligible on 2021-24; the five shortlisted (four AfternoonDead, one
    DeadState "ev") all lose on 2024-26. The 2021-24 best, AfternoonDead("13:00", 0.10, 0.10): about +12% on
    2021-24, about -7% on 2024-26 (all of it 2026), placebo (random trades of the same kind) p 0.42; worse on SENSEX.
  * Holding beats selling in every state class with enough trades: the value of holding an under-water trade is
    positive in every holding-time band in both halves. P(ends profitable) can fall to 0.1-0.2 while holding stays
    worth more than selling (the -30% stop caps the loss, the rare recoveries are large). P(win)-based "dead
    trade" exits (DeadState mode "p") cost money at every threshold above 0.10.
  * No serial dependence to trade on: 2021-24 shows alternation (more runs than chance, P(win | loss) above
    P(win | win), p 0.03), 2024-26 none (p 0.68); no clustering of losses by week or month; monthly P&L
    uncorrelated. Exits that tighten after losses or in drawdown (SeqTight) lose; P(win) after 4 losses in a row is
    about 0.85 in both halves (few cases).
  * Day conditions at entry (IV, previous range, channel height, entry time, DTE, side) do not mark days where tighter
    loser exits pay; on high-volatility days tighter exits cost the most.
  * The worst bootstrap drawdown window is made of the same exits as all losses (STOP about 40% of all losses and of
    the losses inside the window): the trades are close to independent, so the drawdown is set by the per-trade mean
    and spread, not by a trade type that exits could remove.
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v23  # noqa: E402

# P1-only fits (v23_drawdown_study.py stage "fit"); frozen so the rule is the same on P2 and in the program.
LOGIT = dict(const=0.1491, lh=0.0708, g=-34.9281, mfe=1.3814, zn=-2.4054, ce=-0.3656, g_lh=8.4133)
OLS = dict(const=731.8, lh=-32.0, g=-31904.1, mfe=1352.6, zn=-1947.0, ce=-301.6, g_lh=5899.2)


def em_unit(t):
    """The option's one-minute expected move in premium rupees: |entry delta| x spot x NIFTY's one-minute sigma."""
    iv0 = t["entry_iv"] if (t["entry_iv"] == t["entry_iv"] and t["entry_iv"]) else 0.15
    d0 = abs(t["entry_delta"]) if t["entry_delta"] == t["entry_delta"] else 0.6
    return d0 * t["entry_spot"] * iv0 / math.sqrt(252 * 375)


def state_x(t, held, c, best, entry):
    """Feature vector of the state model (see the module docstring)."""
    lh = math.log(max(1, held))
    g = c / entry - 1
    zn = max(-3.0, min(3.0, (entry - c) / (em_unit(t) * math.sqrt(max(1, held)))))
    return dict(const=1.0, lh=lh, g=g, mfe=best / entry - 1, zn=zn, ce=1.0 if t["right"] == "CE" else 0.0, g_lh=g * lh)


def p_win(x, coef=LOGIT):
    z = sum(coef[k] * x[k] for k in coef)
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, z))))


def ev_hold(x, coef=OLS):
    return sum(coef[k] * x[k] for k in coef)


class _Tight(v23.Base):
    """Base plus a per-trade tightening (`mem["tight"]`) of the hard stop / FAILED_BRK / REVERSE_BRK."""

    def __init__(self, action, name):
        super().__init__(name=name)
        self.act = action

    def flag(self, t):
        return False

    def start(self, t, mem):
        super().start(t, mem)
        on = bool(self.flag(t))
        mem["tight"] = on
        kind, v = self.act
        self.SIG_K = v if (on and kind == "sig") else 1.0
        self.RB_R = v if (on and kind == "rb") else 1.0

    def _base_lv(self, p):
        return super().stop_level(p)

    def stop_level(self, p):
        lv = super().stop_level(p)
        if p.mem.get("tight") and self.act[0] == "stop":
            lv = max(lv, p.entry * (1 - self.act[1]))
        return lv

    def stop_reason(self, p, lv):
        if p.mem.get("tight") and self.act[0] == "stop" and lv > v23.Base.stop_level(self, p) + 1e-9:
            return "TSTOP"
        return super().stop_reason(p, lv)


class DayTight(_Tight):
    def __init__(self, flag=("iv_lo", 0.1261), action=("stop", 0.25)):
        super().__init__(action, f"daytight {flag} {action}")
        self.fl = flag

    def flag(self, t):
        kind, v = self.fl
        if kind == "iv_lo":
            iv0 = t["entry_iv"]
            return iv0 == iv0 and iv0 <= v
        if kind == "pr_lo":
            L = self._pd.get(t["d"])
            return L is not None and (L[0] - L[1]) / L[2] <= v
        if kind == "chan_lo":
            return (t["channel_high"] - t["channel_low"]) / t["entry_spot"] <= v
        if kind == "late":
            return t["ehm"] >= v
        if kind == "dte":
            return t["dte"] == v
        if kind == "side":
            return t["right"] == v
        raise ValueError(kind)


class SeqTight(_Tight):
    """`hist` (this rule's own per-lot results of the trades before this one, oldest first) is set by `run_seq`."""

    def __init__(self, trigger=("losses", 2), action=("stop", 0.25)):
        super().__init__(action, f"seqtight {trigger} {action}")
        self.trig = trigger
        self.hist: list = []

    def flag(self, t):
        kind, v = self.trig
        h = self.hist
        if kind == "losses":
            return len(h) >= v and all(x <= 0 for x in h[-v:])
        if kind == "dd":
            c = pk = 0.0
            for x in h:
                c += x
                pk = max(pk, c)
            return pk - c >= v
        raise ValueError(kind)


def run_seq(rule, slip=0.0, trades=None):
    """lab.run for rules that read their own past results (SeqTight): trades in date order, `rule.hist` updated."""
    out = []
    rule.hist = []
    for t in (trades or v23.trades()):
        r = lab.simulate(t, rule, slip=slip)
        out.append(r)
        rule.hist.append(r["net"])
    return out


class DeadState(v23.Base):
    def __init__(self, p_star=0.10, min_held=60, mode="p", c=0.0, side=None):
        super().__init__(name=f"dead {mode} {p_star if mode == 'p' else c} held>={min_held} {side or ''}")
        self.p_star, self.min_held, self.mode, self.c, self.side = p_star, min_held, mode, c, side

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09" or s.held < self.min_held or s.c >= s.entry:
            return d
        if self.side and s.t["right"] != self.side:
            return None
        x = state_x(s.t, s.held, s.c, max(s.peak, s.h), s.entry)
        if self.mode == "p":
            return "DEAD" if p_win(x) < self.p_star else None
        return "DEAD" if ev_hold(x) < -self.c else None


class OptSigmaStop(v23.Base):
    def __init__(self, m=1.5, t_min=5):
        super().__init__(name=f"optsigma m{m} tmin{t_min}")
        self.m, self.t_min = m, t_min

    def start(self, t, mem):
        super().start(t, mem)
        mem["emu"] = em_unit(t)

    def stop_level(self, p):
        lv = super().stop_level(p)
        x = p.entry - self.m * p.mem["emu"] * math.sqrt(max(p.held, self.t_min))
        return max(lv, x)

    def stop_reason(self, p, lv):
        if lv > v23.Base.stop_level(self, p) + 1e-9:
            return "OSTOP"
        return super().stop_reason(p, lv)


class AfternoonDead(v23.Base):
    def __init__(self, from_hm="13:30", mfe_max=0.10, below=0.10):
        super().__init__(name=f"pmdead {from_hm} mfe<{mfe_max} below {below}")
        self.from_hm, self.mfe_max, self.below = from_hm, mfe_max, below

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09" or s.hm < self.from_hm:
            return d
        if max(s.peak, s.h) < s.entry * (1 + self.mfe_max) and s.c <= s.entry * (1 - self.below):
            return "DEAD_PM"
        return None
