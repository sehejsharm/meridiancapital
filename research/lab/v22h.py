"""v22 green-exit study, round 3 (Dec 2026): change what TRIGGERS v21's trail, not where it sits.

v21's trail is a resting order: any one-minute wick that touches it sells, and its distance is measured from the best
minute HIGH, which a single print can set. Round 3 keeps v21's trail level and asks whether the trigger is the noise:

  A. `conf`      : the trail sells only when a `conf`-minute bar (clock-aligned from 09:15) CLOSES at or below it,
                   at the next open. A resting safety floor stays underneath: entry (`buffer=None`) or `buffer` entry
                   units below the trail, never below entry.
  B. `peak_ref`  : "close" measures the trail from the best minute close instead of the best high. Break-even still
                   arms on the best high, as in v21.
  C. `spot_conf` : a close below the trail counts only if NIFTY has also come back at least `spot_conf` one-minute
                   ATRs from its own best since entry (a premium dip with NIFTY still at its highs is IV or spread).
  D. `ctx`       : the trail width x (feature / its P1 median) ** `ctx_beta`, clipped to 0.6-1.6x, the feature known at
                   entry: "chan" (the 90-minute channel's height / spot), "iv" (entry IV), "mrange" (NIFTY's range
                   from 09:15 to entry / spot).
  E. `mm_x`      : once NIFTY has run `mm_x` channel heights past the breakout level, the width is at most `mm_w`.
  F. `oi_n`      : open interest (NSE updates it every 3 minutes): with the trade's peak at `oi_arm` or more and the
                   option still green, sell at the next open when the held strike's OI has risen at least `oi_x`
                   over the last `oi_n` updates while its price fell (writers adding against the position).
  G. `side_m`    : the trail width x a factor per side, e.g. {"PE": 0.85} (puts spike on fear and give back faster).
  H. `be_off`    : once break-even arms (+20%), the floor sits `be_off` above entry instead of at it.
  I. `iv_d`      : an IV-driven gain: once the best price is `iv_x` or more above entry and the option is green, sell at
                   the next open when the contract's implied volatility is at least `iv_d` (absolute, 0.03 = 3 vol
                   points) above its entry IV. `iv_mode` "first": looked at only on the minute the trade first reaches
                   `iv_x`; "any": on every closed minute after.

`Trigger()` with no settings is v21 (checked trade by trade). Everything else - entries, sizing, the -30% stop,
break-even at +20%, the runner lock, the late take-profit, the loser exits - is v21's.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
from v22g import BE, RUN_AT, RUN_GAP, STOP, Green  # noqa: E402


def ctx_feature(t, which):
    es = t["entry_spot"]
    if which == "chan":
        return (t["channel_high"] - t["channel_low"]) / es
    if which == "iv":
        iv = t["entry_iv"]
        return iv if iv == iv and iv else 0.15
    if which == "mrange":
        pre = [float(x) for x in t["pre_sc"]]
        return (max(pre) - min(pre)) / es if pre else 0.0
    raise ValueError(which)


class Trigger(Green):
    def __init__(self, *, conf=None, peak_ref="high", buffer=None, spot_conf=None, ctx=None, ctx_beta=0.0,
                 ctx_med=None, mm_x=None, mm_w=0.15, oi_n=None, oi_x=0.05, oi_arm=0.3, side_m=None, be_off=0.0,
                 iv_x=0.3, iv_d=None, iv_mode="first", name=None, **green):
        super().__init__(**green)
        self.conf, self.peak_ref, self.buffer, self.spot_conf = conf, peak_ref, buffer, spot_conf
        self.ctx, self.ctx_beta, self.ctx_med = ctx, ctx_beta, ctx_med
        self.mm_x, self.mm_w = mm_x, mm_w
        self.oi_n, self.oi_x, self.oi_arm = oi_n, oi_x, oi_arm
        self.side_m, self.be_off = side_m or {}, be_off
        self.iv_x, self.iv_d, self.iv_mode = iv_x, iv_d, iv_mode
        self.name = name or "Trigger"

    def start(self, t, mem):
        super().start(t, mem)
        m = 1.0
        if self.ctx:
            f = ctx_feature(t, self.ctx)
            m = min(1.6, max(0.6, (max(f, 1e-9) / self.ctx_med) ** self.ctx_beta))
        mem.update(ctx_m=m * self.side_m.get(t["right"], 1.0), mm=False, ois=[], ocs=[], iv_armed=False)

    def width(self, p):
        w = super().width(p) * p.mem.get("ctx_m", 1.0)
        if self.mm_x is not None and p.mem.get("mm"):
            w = min(w, self.mm_w)
        return w

    def trail_lv(self, pg_ref, p):
        """v21's trail in entry units for a peak gain `pg_ref` (break-even and the -30% stop handled by the caller)."""
        w = self.width(p)
        lv = pg_ref - w
        if pg_ref >= RUN_AT:
            lv = max(lv, pg_ref - min(RUN_GAP, w))
        return lv

    def stop_level(self, p):
        pg_hi = p.peak / p.entry - 1
        if pg_hi < BE:
            return p.entry * (1 - STOP)
        ref = p.peak if self.peak_ref == "high" else p.peak_close
        tl = self.trail_lv(ref / p.entry - 1, p)
        if self.conf is None and self.spot_conf is None:
            return p.entry * (1 + max(self.be_off, tl))
        floor = self.be_off if self.buffer is None else max(self.be_off, tl - self.buffer)
        return p.entry * (1 + floor)

    def on_close(self, s):
        d = super().on_close(s)          # v21's late take-profit and loser exits (and Green's tracking)
        if d is not None:
            return d
        m = s.mem
        if self.mm_x is not None and not m["mm"]:
            hi, lo = s.t["channel_high"], s.t["channel_low"]
            run = (m["best"] - hi) if m["ce"] else (lo - m["best"])
            m["mm"] = run >= self.mm_x * (hi - lo)
        if self.oi_n is not None and s.hm < "15:09":
            m["ois"].append(float(s.t["oi"][s.k]))
            m["ocs"].append(s.c)
            back = 3 * self.oi_n
            if (len(m["ois"]) > back and max(s.peak, s.h) >= s.entry * (1 + self.oi_arm) and s.c > s.entry
                    and m["ois"][-1 - back] > 0 and m["ois"][-1] / m["ois"][-1 - back] - 1 >= self.oi_x
                    and s.c < m["ocs"][-1 - back]):
                return "OI_BUILD"
        if self.iv_d is not None and s.hm < "15:09" and not m["iv_armed"] and max(s.peak, s.h) >= s.entry * (1 + self.iv_x):
            first = True
            m["iv_armed"] = True
        else:
            first = False
        if self.iv_d is not None and m["iv_armed"] and s.hm < "15:09" and (first or self.iv_mode == "any"):
            iv0, iv = s.t["entry_iv"], s.iv
            if iv0 == iv0 and iv == iv and s.c > s.entry and iv - iv0 >= self.iv_d:
                return "IV_GAIN"
        if (self.conf is None and self.spot_conf is None) or s.hm >= "15:09":
            return None
        if self.conf and self.conf > 1 and (lab.mins(s.hm) - 555 + 1) % self.conf != 0:
            return None
        pk_hi = max(s.peak, s.h)
        if pk_hi < s.entry * (1 + BE) - 1e-9:
            return None
        ref = pk_hi if self.peak_ref == "high" else max(s.peak_close, s.c)
        tl = max(0.0, self.trail_lv(ref / s.entry - 1, s))
        if s.c > s.entry * (1 + tl) + 1e-9:
            return None
        if self.spot_conf is not None:
            back = (m["best"] - s.spot) if m["ce"] else (s.spot - m["best"])
            if back < self.spot_conf * m["satr"]:
                return None
        return "TRAIL_C"


class IVGain(Trigger):
    """Round-3 candidate = v21 + IV_GAIN. Specification for the program, everything else v21's:

    On the closed one-minute bar in which the option's best price since entry FIRST reaches +25% above the entry price
    (not on the 15:09 bar), if the bar closes above entry and the option's implied volatility at that close (Black-
    Scholes from the option's close and NIFTY's close, as engine/greeks.py and v19's entry IV) is at least 4 vol points
    above the entry IV, sell at the next minute's open (exit reason IV_GAIN). Looked at once per trade; otherwise v21.
    Why: when much of a +25% gain is volatility rather than NIFTY's move, the gain is fragile - intraday IV spikes fade.
    """

    def __init__(self):
        super().__init__(iv_x=0.25, iv_d=0.04, iv_mode="first", name="v22 candidate (IV_GAIN)")
