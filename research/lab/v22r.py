"""v22 round 4 (Dec 2026): a rupee profit floor, asked for by the owner.

The ask: "if the trade is crossing 5k or something like that, I don't lose money on it or end up earning only 1k".
So the rule is in rupees on the position, not in premium percent:

  once the best open profit of the trade, (best price - entry) x quantity, reaches `T` rupees, a resting stop keeps
  at least  max(`f` x T, `ratchet` x best open profit)  rupees NET of charges.

Everything else is v21's (`v22g.Green()` == v21): entries, sizing, the -30% stop, break-even at +20%, the v18 trail,
the runner lock, LATE_TP and the loser exits. The floor only ever RAISES v21's stop, so it can only touch trades that
were already in profit by at least `T`. Per lot (65 units): with N lots on, the same rupee rule on the position is
this rule with T, the floor and the ratchet divided by N.

`ProfitFloor(T=None)` == v21 on every trade.

Also here: `pain()`, which counts the trades the owner means (best open profit >= X, final net < Y), and
`scale()` / `book()` for the multi-lot variant that books part of the position at +T rupees per lot.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v22g  # noqa: E402
import v22h  # noqa: E402

LOT = lab.LOT


class ProfitFloor(v22g.Green):
    def __init__(self, T=None, f=0.5, ratchet=0.0, step=None, from_hm=None, min_held=None, mode="stop", touch_after=None,
                 close_keep=None, confirm=1, close_grace=None, atr_q=None, atr_n=10, iv_max=None, name=None, **kw):
        """T: rupees of best open profit (per lot) that arm the floor. f: floor as a share of T.
        ratchet: the share of the best open profit kept. step: optional list of (open profit, kept) pairs,
        a staircase that replaces f and ratchet (e.g. [(3000, 1500), (5000, 3000), (8000, 5500)]).
        from_hm: the floor acts only from this time of day ("14:00"); min_held: only after this many minutes held.
        Attributes are prefixed fl_: v20 / Green already use k, f and clock for other things.
        mode: "stop" rests a stop at the floor; "close" sells at the next open after a minute CLOSES below it.
        touch_after: the floor acts only on trades whose open profit FIRST reached T at or after this time of day
        (known at that minute's close, so no hindsight); earlier touches are left to v21.
        close_keep / confirm / close_grace: a second, close-confirmed tier - once armed, sell at the next open after
        `confirm` closes in a row below `close_keep` rupees net (per lot), not before `close_grace` minutes held. With
        f=0 the resting tier is a plain break-even backstop (entry + charges): the trade can no longer end in a loss.
        atr_q / atr_n: noise guard - the resting floor acts only while the gap between the best price and the floor is
        at least atr_q x the mean one-minute true range of the option over its last atr_n minutes. iv_max: no floor
        on trades whose entry IV is above this."""
        super().__init__(**kw)
        self.fl_T, self.fl_f, self.fl_ratchet, self.fl_step = T, f, ratchet, step
        self.fl_from, self.fl_held, self.fl_mode, self.fl_touch = from_hm, min_held, mode, touch_after
        self.fl_ckeep, self.fl_conf, self.fl_cgrace = close_keep, confirm, close_grace
        self.fl_atrq, self.fl_atrn, self.fl_ivmax = atr_q, atr_n, iv_max
        self.name = name or (f"floor T{T} f{f} r{ratchet}" if T else "v21")

    def keep(self, peak_rs):
        """Net rupees the floor keeps for a best open profit of `peak_rs` (per lot); None when not armed."""
        if self.fl_step:
            got = [kept for at, kept in self.fl_step if peak_rs >= at]
            return max(got) if got else None
        if self.fl_T is None or peak_rs < self.fl_T:
            return None
        return max(self.fl_f * self.fl_T, self.fl_ratchet * peak_rs)

    def floor_price(self, v, peak):
        """The floor's price for the view `v` with best price `peak`, or None when the floor is not acting."""
        if (self.fl_from and v.hm < self.fl_from) or (self.fl_held and v.held < self.fl_held):
            return None
        if self.fl_touch and not (v.mem.get("fl_touch") or "") >= self.fl_touch:
            return None
        keep = self.keep((peak - v.entry) * LOT)
        if keep is None:
            return None
        x = v.entry + keep / LOT
        x += lab.charges(v.entry, x) / LOT            # keep is net of charges
        if self.fl_ivmax is not None and (v.t["entry_iv"] or 0) > self.fl_ivmax:
            return None
        if self.fl_atrq is not None:
            tr = v.mem.get("otr", [])[-self.fl_atrn:]
            if tr and peak - x < self.fl_atrq * sum(tr) / len(tr):
                return None                            # the floor would sit inside the option's own minute noise
        return min(x, peak)                            # never above the best price already seen

    def stop_level(self, p):
        lv = super().stop_level(p)
        x = self.floor_price(p, p.peak) if self.fl_mode == "stop" else None
        return lv if x is None else max(lv, x)

    def on_close(self, s):
        arm = self.fl_T if self.fl_T is not None else (min(a for a, _ in self.fl_step) if self.fl_step else None)
        if arm is not None and "fl_touch" not in s.mem and (max(s.peak, s.h) - s.entry) * LOT >= arm:
            s.mem["fl_touch"] = s.hm                   # the minute the trade first reached T
        d = super().on_close(s)
        if d is not None or s.hm >= "15:09":
            return d
        if self.fl_mode == "close":
            x = self.floor_price(s, max(s.peak, s.h))
            if x is not None and s.c < x:
                return "FLOOR_C"
        if self.fl_ckeep is not None and arm is not None and (max(s.peak, s.h) - s.entry) * LOT >= arm \
                and not (self.fl_cgrace and s.held < self.fl_cgrace):
            x = s.entry + self.fl_ckeep / LOT
            x += lab.charges(s.entry, x) / LOT
            n = s.mem.get("fl_below", 0) + 1 if s.c < x else 0
            s.mem["fl_below"] = n
            if n >= self.fl_conf:
                return "FLOOR_C"
        return None

    def stop_reason(self, p, lv):
        base = super().stop_level(p)
        return "FLOOR" if lv > base + 1e-9 else super().stop_reason(p, lv)


def peak_seen(t, r):
    """Best open profit (Rs, per lot, before charges) the trader saw while the trade was on, up to its exit minute."""
    e = float(t["entry"])
    k = r["k"]
    hs = [float(h) for h in t["h"][:max(0, k) + 1]] if k >= 0 else []
    return (max([e] + hs) - e) * LOT


def pain(trades, res, at=3000, below=1000):
    """Trades whose open profit reached `at` (per lot) and ended below `below` net."""
    return [r for t, r in zip(trades, res) if peak_seen(t, r) >= at and r["net"] < below]


def book(t, T, slip=0.0):
    """One lot that books at +T rupees open profit with a resting limit (fills at the level or a better open), else
    None (did not reach it before v21 exits; the caller then uses the riding leg's result)."""
    e = float(t["entry"]) + slip
    lvl = e + T / LOT
    for k, hm in enumerate(t["hm"]):
        if hm > "15:09":
            break
        if float(t["h"][k]) >= lvl:
            px = max(lvl, float(t["o"][k]))
            return {**_res(t, e, px - slip, "BOOK", hm, k)}
    return None


def _res(t, e, x, why, hm, k):
    return {"d": t["d"], "right": t["right"], "dte": t["dte"], "entry": round(e, 2), "exit": round(x, 2),
            "net": (x - e) * LOT - lab.charges(e, x), "why": why, "xhm": hm, "k": k}


def scale(trades, ride, T, share=0.5, slip=0.0):
    """Per-lot result of a position that books `share` of its lots at +T rupees per lot and lets the rest ride on
    `ride` (a list of per-trade results of the riding rule). The booking leg only books if the trade reaches +T
    before the riding leg's own exit; otherwise it exits with the riding leg."""
    out = []
    for t, r in zip(trades, ride):
        b = book(t, T, slip)
        # same minute as the riding leg's exit: count the booking only if that minute opened at or above the level
        # (otherwise the order of the high and the stop inside the minute is unknown: assume the stop came first)
        if b is None or (r["k"] >= 0 and (b["k"] > r["k"] or (b["k"] == r["k"] and b["exit"] > float(t["o"][b["k"]]) - slip))):
            out.append(dict(r))
            continue
        out.append({**r, "net": share * b["net"] + (1 - share) * r["net"], "why": r["why"] + "+BOOK"})
    return out

class RupeeArm(ProfitFloor):
    """v21's break-even and trail switched on by rupees as well as percent: they arm at a peak gain of
    min(+20%, `arm_rs` rupees per lot). Only options dearer than arm_rs / (0.20 x 65) are affected (Rs 192 for
    Rs 2,500); for them v21's ladder simply starts earlier. `late` = (clock, net keep per lot): from that time of
    day the ProfitFloor resting tier keeps that much (the floor arguments T / f still apply before it)."""

    def __init__(self, arm_rs=2500, late=None, **kw):
        super().__init__(**kw)
        self.ra_rs, self.ra_late = arm_rs, late
        self.name = kw.get("name") or f"rupee arm {arm_rs}"

    def stop_level(self, p):
        lv = super().stop_level(p)
        if self.ra_rs is not None and (p.peak - p.entry) * LOT >= self.ra_rs and p.peak / p.entry - 1 < v22g.BE:
            pg = p.peak / p.entry - 1                  # below v21's +20%: apply v21's ladder from break-even
            lv = max(lv, p.entry * (1 + max(0.0, pg - self.width(p))))
        if self.ra_late and p.hm >= self.ra_late[0] and (p.peak - p.entry) * LOT >= (self.fl_T or self.ra_rs or 0):
            x = p.entry + self.ra_late[1] / LOT
            x += lab.charges(p.entry, x) / LOT
            lv = max(lv, min(x, p.peak))
        return lv


class Package(ProfitFloor, v22h.Trigger):
    """Round-4 candidate (Dec 2026) = v21 + IV_GAIN (v22h.IVGain) + an IV-filtered rupee floor. Specification for
    the program, per lot (multiply the rupee amounts by the lots held); everything else v21's:

      1. IV_GAIN exactly as v22h.IVGain (first touch of +25%, IV 4+ points above entry IV: sell at the next open).
      2. Rupee floor: on trades whose entry IV (v19's Black-Scholes entry IV) is 0.20 or less, once the best price
         since entry is Rs 2,500 per lot above the entry price ((best - entry) x 65 >= 2,500), keep a resting stop at
         entry + (625 + that lot's round-trip charges at that price) / 65 - never above the best price seen - and
         use the higher of it and v21's own stop. Exit reason FLOOR. No floor when the entry IV is above 0.20.
    Why the IV filter: on high-IV days a Rs 2,500 move is the option's own noise (4 June 2024: Rs 5,000 on two lots
    came and went within two minutes of entry, then the trade made Rs 19,551).
    Fails the owner's drawdown rule by Rs 1,684 per lot (one floor sale, 14 July 2023). The IV filter adds nothing
    on 2021-24 alone (placebo p 0.91); its value is on 2024-26. Not adopted: the owner decides.
    """

    def __init__(self):
        super().__init__(T=2500, f=0.25, iv_max=0.20, iv_x=0.25, iv_d=0.04, iv_mode="first",
                         name="v22 candidate (IV_GAIN + IV-filtered floor)")


class PackageRisk(Package):
    """Package with the loss side varied (research only; these are live risk parameters, the owner decides):
    `stop`: the hard stop below entry (v21: 0.30) before break-even is armed. `tstop` = (minutes, reach, below): after
    `minutes` held, a trade whose best price never reached +`reach` and that closes below entry x (1 - `below`) is sold
    at the next open (exit reason TSTOP)."""

    def __init__(self, stop=0.30, tstop=None):
        super().__init__()
        self.rk_stop, self.rk_t = stop, tstop
        self.name = f"package stop {stop} tstop {tstop}"

    def stop_level(self, p):
        lv = super().stop_level(p)
        if self.rk_stop != v22g.STOP and lv <= p.entry * (1 - v22g.STOP) + 1e-9:
            lv = p.entry * (1 - self.rk_stop)          # only the hard stop moves; break-even and trails untouched
        return lv

    def on_close(self, s):
        d = super().on_close(s)
        if d is not None or self.rk_t is None or s.hm >= "15:09":
            return d
        mins, reach, below = self.rk_t
        if s.held >= mins and max(s.peak, s.h) < s.entry * (1 + reach) and s.c < s.entry * (1 - below):
            return "TSTOP"
        return None
