"""v22 "green exits" study, round 2 (Dec 2026): profit-side exits that try to tell a real reversal from option noise.

Only the exits of trades that are in profit change. Entries, sizing, the -30% stop, break-even at +20% and the loser
exits (REVERSE_BRK, FAILED_BRK, PDAY_LOST) are v21's. `Green()` with no arguments IS v21 (checked trade by trade).

Four axes (each off by default):
  1. underlying : a green exit read on NIFTY, not on the option (swing break, spot chandelier, spot EMA cross, spot
                  giveback of its own favourable move). Active only while the option closes at least `green_arm` above
                  entry. `replace_from`: from that peak gain, the option trail is widened to `wide` (entry units) and
                  the spot exit does the work; the floor never goes below entry.
  2. late stage : v21's trail untouched below `late_at`; from there the trail is `late_w` (entry units) behind the
                  best price, and optionally a blow-off exit (new high, close in the bottom `late_wick` of the range,
                  volume >= `late_vol` x the median since entry). `blow_act`: "exit" sells at the next open; a number
                  tightens the trail to that many entry units behind the best price; "low" rests the stop at the
                  blow-off minute's low. `ltp_level` / `ltp_min` move v21's late take-profit.
  3. regime     : trail width scaled by the entry premium (`prem_ref`, `prem_beta`), by the contract's own minute
                  ranges (`atr_k`, bounded by `w_min` / `w_max`), after a clock time (`clock`, `clock_w`), or by days
                  to expiry (`dte2_w` for 2-day contracts). This strategy never holds an expiry-day contract (2-6 days).
     `div_k`    : momentum divergence - the option closes a minute at a new high (peak gain >= `div_arm`) while
                  NIFTY is at least `div_k` spot ATRs short of its own best since entry: sell at the next open.
  4. scale-out  : not a rule - `scale_out()` combines a leg that books at a milestone with a leg that rides, per lot.

Fill rules are lab.py's: a resting stop for the coming minute from what was known at the previous close; a signal on a
closed minute sells at the next minute's open.
"""
from __future__ import annotations

import math
import os
import pickle
import statistics
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v20  # noqa: E402
import w7_metrics as M  # noqa: E402

BE, RUN_AT, RUN_GAP, STOP = 0.20, 0.90, 0.10, 0.30


class Green(v20.V20):
    def __init__(self, *, spot=None, spot_n=10, spot_k=3.0, f=0.5, min_move=0.0015, ema=(9, 21), green_arm=0.0,
                 peak_arm=0.0, replace_from=None, wide=0.40,
                 late_at=None, late_w=0.15, late_wick=None, late_vol=None, ltp_level=0.40, ltp_min=180,
                 prem_ref=None, prem_beta=0.5, atr_k=None, atr_n=10, w_min=0.15, w_max=0.40, clock=None,
                 clock_w=0.15, dte2_w=None, tp=None, thrust=None, div_k=None, div_arm=0.3, blow_act="exit", name=None):
        super().__init__()
        self.spot, self.spot_n, self.spot_k, self.f, self.min_move, self.ema = spot, spot_n, spot_k, f, min_move, ema
        self.green_arm, self.peak_arm, self.replace_from, self.wide = green_arm, peak_arm, replace_from, wide
        self.late_at, self.late_w, self.late_wick, self.late_vol = late_at, late_w, late_wick, late_vol
        self.ltp_level, self.ltp_min = ltp_level, ltp_min
        self.prem_ref, self.prem_beta, self.atr_k, self.atr_n = prem_ref, prem_beta, atr_k, atr_n
        self.w_min, self.w_max, self.clock, self.clock_w, self.dte2_w = w_min, w_max, clock, clock_w, dte2_w
        self.tp, self.thrust = tp, thrust
        self.div_k, self.div_arm = div_k, div_arm
        self.blow_act = blow_act
        self.name = name or "Green"

    # ---- state -------------------------------------------------------------------------------------------------
    def start(self, t, mem):
        super().start(t, mem)
        ce = t["right"] == "CE"
        pre = [float(x) for x in t["pre_sc"]]
        a_f, a_s = 2 / (self.ema[0] + 1), 2 / (self.ema[1] + 1)
        ef = es = pre[0] if pre else t["entry_spot"]
        for x in pre:
            ef += a_f * (x - ef)
            es += a_s * (x - es)
        d = [abs(b - a) for a, b in zip(pre[-31:], pre[-30:])]
        mem.update(ce=ce, best=t["entry_spot"], ef=ef, es=es, ema_above=(ef > es) if ce else (ef < es),
                   sh=[x for x in pre[-60:]], sl=[x for x in pre[-60:]], last_sc=pre[-1] if pre else t["entry_spot"],
                   satr=(sum(d) / len(d) * 1.3) if d else 5.0, otr=[], last_oc=float(t["entry"]), vols=[],
                   ltp_on=False, ltp_g=0.0, closes=[], blow=False, ohi=float(t["entry"]))

    def _track(self, s):
        m = s.mem
        ce = m["ce"]
        prev_sh, prev_sl = list(m["sh"]), list(m["sl"])
        m["best"] = max(m["best"], s.spot_h) if ce else min(m["best"], s.spot_l)
        a_f, a_s = 2 / (self.ema[0] + 1), 2 / (self.ema[1] + 1)
        m["ef"] += a_f * (s.spot - m["ef"])
        m["es"] += a_s * (s.spot - m["es"])
        tr = max(s.spot_h, m["last_sc"]) - min(s.spot_l, m["last_sc"])
        m["satr"] += (tr - m["satr"]) / 14.0
        m["last_sc"] = s.spot
        m["sh"].append(s.spot_h)
        m["sl"].append(s.spot_l)
        del m["sh"][:-120], m["sl"][:-120]
        m["otr"].append(max(s.h, m["last_oc"]) - min(s.l, m["last_oc"]))
        m["last_oc"] = s.c
        m["closes"].append(s.c)
        new_high = s.h > m["ohi"] + 1e-9
        m["ohi"] = max(m["ohi"], s.h)
        vol = 0.0 if s.filled else float(s.t["vol"][s.k])
        if (self.late_wick is not None and new_high and s.h > s.l and self.late_at is not None
                and m["ohi"] >= s.entry * (1 + self.late_at)):
            med = statistics.median(m["vols"]) if m["vols"] else 0.0
            if (s.c - s.l) / (s.h - s.l) <= self.late_wick and (self.late_vol is None or (med > 0 and vol >= self.late_vol * med)):
                if not m["blow"]:
                    m["blow_low"] = s.l
                m["blow"] = True
        m["vols"].append(vol)
        m["div"] = False
        if self.div_k is not None and new_high and m["ohi"] >= s.entry * (1 + self.div_arm):
            lag = (m["best"] - s.spot) if m["ce"] else (s.spot - m["best"])
            m["div"] = lag >= self.div_k * m["satr"]     # the option's new high is not NIFTY's: IV, not direction
        return prev_sh, prev_sl

    # ---- the resting stop --------------------------------------------------------------------------------------
    def width(self, p):
        w = 0.275 + (0.20 - 0.275) * min(1.0, p.held / 180)
        m = p.mem
        if self.prem_ref:
            w = min(self.w_max, max(self.w_min, w * (self.prem_ref / p.entry) ** self.prem_beta))
        if self.atr_k and m.get("otr"):
            tr = m["otr"][-self.atr_n:]
            w = min(self.w_max, max(self.w_min, self.atr_k * (sum(tr) / len(tr)) / p.entry))
        if self.clock and p.hm >= self.clock:
            w = min(w, self.clock_w)
        if self.dte2_w is not None and p.t["dte"] == 2:
            w = self.dte2_w
        return w

    def stop_level(self, p):
        pg = p.peak / p.entry - 1
        lv = -STOP
        if pg >= BE:
            w = self.width(p)
            if self.replace_from is not None and pg >= self.replace_from:
                w = max(w, self.wide)
            lv = max(lv, 0.0, pg - w)
            if pg >= RUN_AT:
                lv = max(lv, pg - min(RUN_GAP, w))
            if self.late_at is not None and pg >= self.late_at:
                lv = max(lv, pg - self.late_w)
            if p.mem.get("blow") and self.blow_act != "exit":
                if self.blow_act == "low":
                    lv = max(lv, p.mem["blow_low"] / p.entry - 1)
                else:
                    lv = max(lv, pg - float(self.blow_act))
        return p.entry * (1 + lv)

    # ---- closed-minute exits -----------------------------------------------------------------------------------
    def on_close(self, s):
        m = s.mem
        prev_sh, prev_sl = self._track(s)
        g = s.c / s.entry - 1
        if self.tp is not None and s.h >= s.entry * (1 + self.tp):
            return ("TP", max(s.entry * (1 + self.tp), s.o))
        on = s.held >= self.ltp_min
        if on and not m["ltp_on"] and m["ltp_g"] >= self.ltp_level:
            return ("LATE_TP", s.c)
        if on and g >= self.ltp_level:
            return ("LATE_TP", s.entry * (1 + self.ltp_level))
        m["ltp_on"], m["ltp_g"] = on, g
        if s.hm < "15:09" and lab.reverse_breakout(s, self.RB_R):
            return "REVBRK"
        if s.hm < "15:09" and self.SIG_K is not None and lab.failed_breakout_sigma(s, self.SIG_K):
            return "SIGBRK"
        d = self.pday(s)
        if d is not None:
            return d
        if s.hm >= "15:09":
            return None
        if self.late_wick is not None and m["blow"] and self.blow_act == "exit":
            return "BLOWOFF"
        if m.get("div"):
            return "DIVERGE"
        if self.thrust is not None and g >= self.green_arm:
            nn, x = self.thrust
            cl = m["closes"]
            if len(cl) > nn and cl[-1] / cl[-1 - nn] - 1 >= x:
                return "THRUST"
        if self.spot is None or g < self.green_arm or m["ohi"] < s.entry * (1 + self.peak_arm):
            return None
        return self._spot_exit(s, prev_sh, prev_sl)

    def _spot_exit(self, s, prev_sh, prev_sl):
        m = s.mem
        ce = m["ce"]
        if self.spot == "swing":
            lo, hi = min(prev_sl[-self.spot_n:]), max(prev_sh[-self.spot_n:])
            return "SPOT_SWING" if (s.spot < lo if ce else s.spot > hi) else None
        if self.spot == "chand":
            lv = m["best"] - self.spot_k * m["satr"] if ce else m["best"] + self.spot_k * m["satr"]
            return "SPOT_CHAND" if (s.spot <= lv if ce else s.spot >= lv) else None
        if self.spot == "ema":
            above = (m["ef"] > m["es"]) if ce else (m["ef"] < m["es"])
            was, m["ema_above"] = m["ema_above"], above
            return "SPOT_EMA" if (was and not above) else None
        if self.spot == "retrace":
            es = s.t["entry_spot"]
            fav = (m["best"] - es) if ce else (es - m["best"])
            if fav < self.min_move * es:
                return None
            lv = m["best"] - self.f * fav if ce else m["best"] + self.f * fav
            return "SPOT_RETRACE" if (s.spot <= lv if ce else s.spot >= lv) else None
        raise ValueError(self.spot)


# --------------------------------------------------------------------------------------------------------------------
# scale-out: one leg books at a milestone, the rest rides; per lot
# --------------------------------------------------------------------------------------------------------------------
def scale_out(book, ride, share=0.5, lots=2):
    """Per-lot results of `lots` lots bought in one order, `share` of them sold by the `book` leg and the rest by the
    `ride` leg. Charged as the real orders would be: one buy, one sell per leg (Rs 20 each, +18% GST) instead of
    v21's one buy and one sell for all lots, i.e. Rs 20 x 1.18 / lots more per lot when the legs leave apart."""
    out = []
    for a, b in zip(book, ride):
        net = share * a["net"] + (1 - share) * b["net"]
        if a["xhm"] != b["xhm"] or a["exit"] != b["exit"]:
            net -= 20 * 1.18 / lots
        r = dict(b)
        r.update(net=net, why=f"{a['why']}+{b['why']}")
        out.append(r)
    return out


# --------------------------------------------------------------------------------------------------------------------
# scoring
# --------------------------------------------------------------------------------------------------------------------
P1_END = M.P1_END
_SESS = None


def sessions():
    """NSE sessions in P1 and P2 of the trade window, from the index data's trading days."""
    global _SESS
    if _SESS is None:
        days = sorted(str(d)[:10] for d in pickle.load(open(os.path.join(HERE, "v20_pdlevels.pkl"), "rb")))
        days = [d for d in days if "2021-05-24" <= d <= "2026-05-27"]
        _SESS = (sum(d < P1_END for d in days), sum(d >= P1_END for d in days))
    return _SESS


def pstats(res, period=None):
    """w7_metrics.stats over one period (P1 / P2) with that period's own session count."""
    if period is None:
        return M.stats(res)
    keep = [x for x in res if (str(x["d"]) < P1_END) == (period == "P1")]
    old = M.SESSIONS
    M.SESSIONS = sessions()[0 if period == "P1" else 1]
    try:
        return M.stats(keep)
    finally:
        M.SESSIONS = old


def kept(trades, res):
    """Share of the peak gain kept on winning trades (exit - entry) / (MFE price - entry), mean."""
    import v22
    a = v22.audit(trades, res)
    v = [x["captured"] for x in a if x["net"] > 0 and x["captured"] == x["captured"]]
    return sum(v) / max(1, len(v))


def gate(base, base1, cand, cand1):
    """The owner's hard gate (Dec 2026) plus the house pass test. Returns (ok, reasons it fails)."""
    b, c, b1, c1 = M.stats(base), M.stats(cand), M.stats(base1), M.stats(cand1)
    why = []
    if not c["net"] > b["net"]:
        why.append("net")
    if not c1["net"] > b1["net"]:
        why.append("net Rs1 slippage")
    for k in ("pf", "sharpe", "sortino"):
        if not c[k] > b[k]:
            why.append(k)
    if c["maxdd"] < b["maxdd"] - 1e-6:
        why.append("max drawdown")
    if not (c["p1"] > b["p1"] and c["p2"] > b["p2"]):
        why.append("P1 and P2")
    if not (c1["p1"] > b1["p1"] and c1["p2"] > b1["p2"]):
        why.append("P1 and P2 with Rs1 slippage")
    yrs = sum(c["years"].get(y, 0) > v for y, v in b["years"].items())
    if yrs < 4:
        why.append(f"years {yrs}/6")
    ok7, why7 = M.pass_test((base, base1), cand, cand1)
    why += [f"house {w}" for w in why7]
    return (not why), why


def paired_t(base, cand, period=None):
    d = [c["net"] - b["net"] for b, c in zip(base, cand)
         if period is None or (str(b["d"]) < P1_END) == (period == "P1")]
    if len(d) < 3:
        return 0.0
    sd = statistics.pstdev(d)
    return (sum(d) / len(d)) / (sd / math.sqrt(len(d))) if sd > 0 else 0.0


# --------------------------------------------------------------------------------------------------------------------
# the v22 candidate (round 2): v21 + a volume-confirmed blow-off exit above +50%
# --------------------------------------------------------------------------------------------------------------------
class V22(Green):
    """v22 candidate = v21 + BLOWOFF. Specification for the program, everything else v21's:

    On each closed one-minute bar of the held option, after v21's own checks (stop, trail, runner lock, late
    take-profit, REVERSE_BRK, FAILED_BRK, PDAY_LOST) and not on the 15:09 bar, sell at the next minute's open
    (exit reason BLOWOFF) when all of:
      1. the option's best price since entry is at least +50% above the entry price (including this bar's high);
      2. this bar's high is a new best price for the trade;
      3. the bar closes in the bottom third of its range: close <= low + 0.33 x (high - low), high > low;
      4. the bar's volume is at least 2 x the median one-minute volume of the bars since entry (before this one).
    Only trades at +50% or more are touched, and the rule never moves a stop.
    Chosen on 2021-24 only (P1), checked on 2024-26 (P2): see docs/PROGRAM_CHANGELOG.md, Studies.
    REJECTED after v22_dive.py: the minute it picks is no better than a random new high on the same trades, and the
    trades it picks are no better than chance; it loses on SENSEX. Kept here so the result can be reproduced.
    """

    def __init__(self):
        super().__init__(late_at=0.5, late_w=1.0, late_wick=0.33, late_vol=2.0, blow_act="exit", name="v22 (BLOWOFF)")
