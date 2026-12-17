"""v22 study: profit-side exits only (Dec 2026). Entries, sizing, the -30% stop and the loser exits (REVERSE_BRK,
FAILED_BRK, PDAY_LOST) are v21's and are not touched. A v22 rule only ever ADDS a resting floor at or above the entry
price once a trade is in profit, so it can only tighten a stop, never loosen one, and it can never turn a trade into a
loss by itself.

    import sys; sys.path.insert(0, LAB); import lab, v22
    base = v22.V21(); cand = v22.PeakLock(g=0.10)
    rows = v22.audit(lab.load(), lab.run(lab.load(), base))     # per-trade MFE vs realised

Terms (all on the option premium, one lot, before charges unless stated):
  * MFE price  = the highest price the held contract traded at while the trade was open (minute highs), up to the
                 moment of exit. "Known" MFE excludes the high of the exit minute when the exit was a resting stop
                 filled inside that minute (the order of the high and the low inside one minute is unknowable from
                 1-minute bars); "worst-case" MFE includes it.
  * giveback   = 1 - exit / MFE price: how far below its peak the trade was sold. The owner's ceiling is 10%.
  * captured   = (exit - entry) / (MFE price - entry): the share of the best unrealised gain that was banked.
  * in profit  = MFE at least +11.1% (1/0.9 - 1): the first point at which a 10% giveback ceiling sits at or above
                 the entry price. Below it, a 10%-from-peak exit would be a stop-loss, and the stop-losses are locked.

v21 changed only sizing and the drawdown halt, so per lot its exits are v20's: V21 is v20.V20.
"""
from __future__ import annotations

import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v20  # noqa: E402

CEIL = 0.10                      # the owner's hard ceiling: never more than 10% below the peak once in profit
IN_PROFIT = 1 / (1 - CEIL) - 1   # +11.1%: from here a 10% giveback floor is at or above the entry price
STOP_REASONS = {"STOP", "BE", "TRAIL", "PEAK_LOCK"}


class V21(v20.V20):
    name = "v21 (exits = v20)"


# --------------------------------------------------------------------------------------------------------------------
# v22 candidates
# --------------------------------------------------------------------------------------------------------------------
class PeakLock(V21):
    """v21 + a resting peak-lock floor once the trade is in profit.

    floor = peak x (1 - g), armed when the peak is at least `arm` above entry, never below entry, never above the last
    traded price at the moment it is set (the floor rests at the exchange for the coming minute). g, the allowed
    giveback, is never above CEIL and tightens with:
      * profit  : g falls linearly from g_hi at the arm point to g_lo at +ramp (ratchet as the gain grows)
      * stall   : after `stall_n` minutes without a new high, g becomes min(g, stall_g)
      * thrust  : if the premium rose by at least `thrust_x` over the last `thrust_n` minutes, g = min(g, thrust_g)
                  (tighten into a parabolic run)
      * time    : g falls by `time_k` per hour held after arming (time decay of an option that is not moving)
      * vol     : g = clip(atr_k x ATR(atr_n) / peak, g_floor, g) - a chandelier sized by the contract's own minute
                  ranges, but never wider than the ceiling
      * tp      : a resting sell limit at +tp (sell into strength; the giveback at that moment is ~0)
      * exhaust : on a closed minute that printed a new high and closed in the bottom `wick` share of its range, with
                  volume at least `vol_x` x the median volume since entry, g = min(g, exh_g)
    """

    def __init__(self, g_hi=0.10, g_lo=None, arm=None, ramp=1.0, stall_n=None, stall_g=None, thrust_n=None,
                 thrust_x=None, thrust_g=None, time_k=None, atr_k=None, atr_n=10, g_floor=0.03, wick=None,
                 vol_x=None, exh_g=None, late_tp=True, tick=False, tp=None, clock=None, clock_g=None, ceil=CEIL,
                 name=None):
        super().__init__()
        self.ceil = ceil                 # research only: a ceiling above CEIL maps the cost of the owner's target
        self.clock, self.clock_g = clock, clock_g
        assert g_hi <= ceil + 1e-12
        self.g_hi, self.g_lo = g_hi, (g_hi if g_lo is None else g_lo)
        self.arm = (1 / (1 - g_hi) - 1) if arm is None else arm
        self.ramp = ramp
        self.stall_n, self.stall_g = stall_n, stall_g
        self.thrust_n, self.thrust_x, self.thrust_g = thrust_n, thrust_x, thrust_g
        self.time_k = time_k
        self.atr_k, self.atr_n, self.g_floor = atr_k, atr_n, g_floor
        self.wick, self.vol_x, self.exh_g = wick, vol_x, exh_g
        self.late_tp, self.tick, self.tp = late_tp, tick, tp
        self.name = name or self._auto_name()

    def _auto_name(self):
        parts = [f"g{self.g_hi:.3f}"]
        if self.g_lo != self.g_hi:
            parts.append(f"->{self.g_lo:.3f}@{self.ramp:.2f}")
        parts.append(f"arm{self.arm:.3f}")
        if self.stall_n:
            parts.append(f"stall{self.stall_n}:{self.stall_g}")
        if self.thrust_n:
            parts.append(f"thr{self.thrust_n}:{self.thrust_x}:{self.thrust_g}")
        if self.time_k:
            parts.append(f"time{self.time_k}")
        if self.atr_k:
            parts.append(f"atr{self.atr_k}x{self.atr_n}")
        if self.wick:
            parts.append(f"exh{self.wick}:{self.vol_x}:{self.exh_g}")
        if not self.late_tp:
            parts.append("noLTP")
        if self.tick:
            parts.append("tick")
        if self.tp:
            parts.append(f"tp{self.tp}")
        if self.clock:
            parts.append(f"after{self.clock}:{self.clock_g}")
        if self.ceil != CEIL:
            parts.append(f"CEIL{self.ceil}")
        return "PeakLock " + " ".join(parts)

    # state ----------------------------------------------------------------------------------------------------------
    def start(self, t, mem):
        super().start(t, mem)
        mem.update(hi=float(t["entry"]), hi_k=-1, arm_k=None, closes=[], trs=[], vols=[], exh=False, last_c=None)

    def on_close(self, s):
        m = s.mem
        prev_hi = m["hi"]
        new_high = s.h > prev_hi + 1e-9
        if new_high:
            m["hi"], m["hi_k"] = s.h, s.k
        if m["arm_k"] is None and m["hi"] >= s.entry * (1 + self.arm) - 1e-9:
            m["arm_k"] = s.k
        pc = m["last_c"] if m["last_c"] is not None else s.entry
        m["trs"].append(max(s.h, pc) - min(s.l, pc))
        m["closes"].append(s.c)
        vol = float(s.t["vol"][s.k]) if not s.filled else 0.0
        if self.wick and m["arm_k"] is not None and new_high and s.h > s.l:
            med = statistics.median(m["vols"]) if m["vols"] else 0.0
            if (s.c - s.l) / (s.h - s.l) <= self.wick and (self.vol_x is None or (med > 0 and vol >= self.vol_x * med)):
                m["exh"] = True
        m["vols"].append(vol)
        m["last_c"] = s.c
        if self.tp is not None and s.h >= s.entry * (1 + self.tp):
            # a resting sell limit at +tp: filled at the level, or at the open if the minute opened above it
            return ("TP", max(s.entry * (1 + self.tp), s.o))
        if self.tick and m["arm_k"] is not None and new_high:
            # The close is the minute's last trade, so it came after the high: if it closed below the floor measured
            # from that high, a tick-level floor was crossed inside this minute. Booked at the floor (no jump assumed).
            fl = max(s.entry, s.h * (1 - self.giveback(s)))
            if s.c <= fl:
                return ("PEAK_LOCK", fl)
        if not self.late_tp:
            return self._signals_only(s)
        return super().on_close(s)

    def _signals_only(self, s):
        """v21's exits on a closed minute without the late take-profit (REVERSE_BRK, FAILED_BRK, PDAY_LOST)."""
        if s.hm < "15:09" and lab.reverse_breakout(s, self.RB_R):
            return "REVBRK"
        if s.hm < "15:09" and self.SIG_K is not None and lab.failed_breakout_sigma(s, self.SIG_K):
            return "SIGBRK"
        return self.pday(s)

    # the floor ------------------------------------------------------------------------------------------------------
    def giveback(self, p):
        """Allowed giveback for the coming minute, from what was known at the previous minute's close."""
        m = p.mem
        peak = max(p.peak, m.get("hi", p.peak))
        pg = peak / p.entry - 1
        span = max(1e-9, self.ramp - self.arm)
        g = self.g_hi + (self.g_lo - self.g_hi) * min(1.0, max(0.0, (pg - self.arm) / span))
        if self.stall_n and p.k - m.get("hi_k", -1) >= self.stall_n:
            g = min(g, self.stall_g)
        cl = m.get("closes", [])
        if self.thrust_n and len(cl) > self.thrust_n and cl[-1] / cl[-1 - self.thrust_n] - 1 >= self.thrust_x:
            g = min(g, self.thrust_g)
        if self.time_k and m.get("arm_k") is not None:
            g -= self.time_k * max(0, p.k - m["arm_k"]) / 60.0
        if self.atr_k:
            tr = m.get("trs", [])[-self.atr_n:]
            if tr:
                g = min(g, self.atr_k * (sum(tr) / len(tr)) / peak)
        if self.exh_g is not None and m.get("exh"):
            g = min(g, self.exh_g)
        if self.clock and p.hm >= self.clock:
            g = min(g, self.clock_g)
        return min(self.ceil, max(self.g_floor if (self.atr_k or self.time_k) else 0.0, g))

    def stop_level(self, p):
        base = super().stop_level(p)
        if p.peak < p.entry * (1 + self.arm) - 1e-9:
            return base
        floor = max(p.entry, p.peak * (1 - self.giveback(p)))
        if p.c is not None:
            floor = min(floor, p.c)    # a resting sell stop above the last price would sell at once: cap at the price
        if floor > base + 1e-9:
            p.mem["lock_binds"] = True
            return floor
        p.mem["lock_binds"] = False
        return base

    def stop_reason(self, p, lv):
        if p.mem.get("lock_binds"):
            return "PEAK_LOCK"
        return super().stop_reason(p, lv)


# --------------------------------------------------------------------------------------------------------------------
# audit
# --------------------------------------------------------------------------------------------------------------------
def mfe(t, r, slip=0.0):
    """(known MFE price, worst-case MFE price, raw exit price) for one simulated trade."""
    entry = float(t["entry"])
    k, why = r["k"], r["why"]
    hs = [float(x) for x in t["h"]]
    x = r["exit"] + slip
    if k < 0:
        return entry, entry, x
    known = max([entry] + hs[:k])
    if why in STOP_REASONS:
        known = max(known, float(t["o"][k]))
        worst = max(known, hs[k])
    else:
        known = max(known, hs[k])
        worst = known
    return known, worst, x


def audit(trades, res, slip=0.0):
    rows = []
    for t, r in zip(trades, res):
        known, worst, x = mfe(t, r, slip)
        e = float(t["entry"])
        rows.append(dict(d=str(t["d"]), right=t["right"], ehm=t["ehm"], xhm=r["xhm"], why=r["why"], entry=e, exit=x,
                         mfe=known / e - 1, mfe_worst=worst / e - 1, real=x / e - 1, net=r["net"],
                         giveback=1 - x / known, giveback_worst=1 - x / worst,
                         captured=((x - e) / (known - e)) if known > e + 1e-9 else float("nan")))
    return rows


def giveback_summary(rows, thr=IN_PROFIT):
    """Giveback over the trades that were in profit (MFE >= thr), and capture over the winners."""
    inp = [r for r in rows if r["mfe"] >= thr - 1e-12]
    win = [r for r in rows if r["net"] > 0]
    cap_win = [r["captured"] for r in win if r["captured"] == r["captured"]]
    cap_inp = [r["captured"] for r in inp if r["captured"] == r["captured"]]
    gb = sorted((r["giveback"] for r in inp), reverse=True)
    gbw = sorted((r["giveback_worst"] for r in inp), reverse=True)
    return dict(n_inprofit=len(inp), n_win=len(win),
                worst_gb=gb[0] if gb else 0.0, worst_gb_wc=gbw[0] if gbw else 0.0,
                breach=sum(1 for v in gb if v > CEIL + 1e-9), breach_wc=sum(1 for v in gbw if v > CEIL + 1e-9),
                mean_gb=sum(gb) / max(1, len(gb)), p95_gb=gb[int(0.05 * len(gb))] if gb else 0.0,
                cap_win=sum(cap_win) / max(1, len(cap_win)), cap_inp=sum(cap_inp) / max(1, len(cap_inp)),
                med_cap_win=statistics.median(cap_win) if cap_win else float("nan"))


def fmt_pct(v):
    return "n/a" if v != v else f"{v:+.1%}"


if __name__ == "__main__":
    tr = lab.load()
    for rule in (V21(), PeakLock()):
        res = lab.run(tr, rule)
        s = giveback_summary(audit(tr, res))
        print(rule.name, {k: (round(v, 4) if isinstance(v, float) else v) for k, v in s.items()},
              f"net {sum(r['net'] for r in res):,.0f}", math.nan)
