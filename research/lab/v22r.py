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

LOT = lab.LOT


class ProfitFloor(v22g.Green):
    def __init__(self, T=None, f=0.5, ratchet=0.0, step=None, from_hm=None, min_held=None, mode="stop", touch_after=None,
                 name=None, **kw):
        """T: rupees of best open profit (per lot) that arm the floor. f: floor as a share of T.
        ratchet: the share of the best open profit kept. step: optional list of (open profit, kept) pairs,
        a staircase that replaces f and ratchet (e.g. [(3000, 1500), (5000, 3000), (8000, 5500)]).
        from_hm: the floor acts only from this time of day ("14:00"); min_held: only after this many minutes held.
        Attributes are prefixed fl_: v20 / Green already use k, f and clock for other things.
        mode: "stop" rests a stop at the floor; "close" sells at the next open after a minute CLOSES below it.
        touch_after: the floor acts only on trades whose open profit FIRST reached T at or after this time of day
        (known at that minute's close, so no hindsight); earlier touches are left to v21."""
        super().__init__(**kw)
        self.fl_T, self.fl_f, self.fl_ratchet, self.fl_step = T, f, ratchet, step
        self.fl_from, self.fl_held, self.fl_mode, self.fl_touch = from_hm, min_held, mode, touch_after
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
        if d is not None or self.fl_mode != "close" or s.hm >= "15:09":
            return d
        x = self.floor_price(s, max(s.peak, s.h))
        return "FLOOR_C" if x is not None and s.c < x else None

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
