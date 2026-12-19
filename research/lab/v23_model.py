"""v23 study, model family (Dec 2026): a LEARNED probability of hold-vs-exit for open trades of "v22 prospect final".

At decision points of a trade the base (v23.Base = v22r.Package) still holds, a small model reads what is known at
that minute's close and estimates whether HOLDING (following the base's own exits from there) beats SELLING at the
next minute's open. `ModelExit` sells at the next open when the model says selling is better by a margin.

Pre-registered before anything was scored on 2024-26 (P2); selection on 2021-24 (P1) only:

  Decision points  every 5th minute held (held % 5 == 0, from 5 minutes), never on the 15:09 bar; the base's own
                   stops and exits act first and unchanged.
  Phases           "L" (losing, break-even not armed: best price < +20% and close below entry),
                   "E" (early: held <= 45 minutes, break-even not armed), "A" (all minutes before break-even arms),
                   "W" (break-even armed, best price >= +20%).
  Label            diff = (base's eventual exit price - next minute's open) / entry price (entry units; > 0: holding
                   was better). Classification target: diff > 0.
  Features (FEATS) g (gain now), pk (best gain so far, from minute highs), dd (pk - g), held, tod (minutes since
                   09:15), dte, iv0 (entry IV), div (IV now - entry IV), adelta (|delta| now), decay (-theta per day /
                   option price), vrp ((NIFTY 30-minute realized vol / IV now)^2: gamma income over theta cost),
                   z_brk (NIFTY past the breakout level in sigma x sqrt(minutes held) units, sigma from entry IV;
                   the base's FAILED_BRK fires at -1), z_ent (NIFTY's move since entry, same units), z_ext (NIFTY back
                   from its best since entry, same units, <= 0), s5 / s15 (NIFTY's last 5 / 15 minutes in sigma x
                   sqrt(n) units), o5 (the option's 5-minute return), msp (minutes since the option's best high),
                   z_pd (NIFTY's distance from the previous-session level the base watches, in sigma x sqrt(60) units,
                   +5 when there is none, clipped to +-5), chan_pos (NIFTY past the breakout level in channel heights),
                   stop_dist (gain now minus the base's resting stop for the next minute, entry units).
                   Every feature is in the trade's direction (CE: up is good; PE: down is good).
  Models           logistic regression (L2, C=0.1, standardized) for P(diff > 0); ridge regression (alpha=10) for
                   E[diff]; gradient boosting, depth 2, 100 trees, learning rate 0.05, min 200 rows a leaf, for both.
  Thresholds       classifiers: sell when P(hold better) < p*, p* in {0.30, 0.35, 0.40, 0.45};
                   regressors: sell when E[diff] < -c, c in {0, 0.02, 0.05, 0.10} entry units.
  Validation       leave-one-year-out inside P1 (2021 / 2022 / 2023-24Q1) to choose; at most 5 candidates trained on
                   all P1 and scored on P2; then expanding windows (train on years before Y, act on Y).

The model is embedded as a plain table (`kind` "logit" / "linear": means, scales, coefficients, intercept; "trees":
a list of (feature, threshold, left, right) nested tuples, the prediction is init + lr x the sum of the leaves), so
the live program needs no library. `ModelExit(model=None)` is the base trade for trade.

Result (Dec 2026): NO SKILL that pays; nothing passes v23.gate. Runner: v23_model_study.py.
  * P1 grid (64 variants, each P1 trade acted on by a model that never saw its year): 61 of 64 lose net in P1,
    none improves net, profit factor, Sharpe and drawdown together. Out-of-fold AUC for "holding beats selling":
    0.38-0.64 by phase and fold, unstable in sign across years; the regressors' out-of-fold correlation with the
    hold-minus-sell value is about zero or negative (losing phases -0.08 to -0.17). Armed winners: the sign is
    partly predictable (AUC 0.55-0.62; selling wins more often when NIFTY has moved little in sigma units), the size
    is not: acting on it sells more winners than it saves (e.g. logistic p* 0.30: P2 net -24%, Sharpe -0.31).
  * Why: at every pre-registered event (first touch of -10/-20/-25%, of +10/+15% before break-even, of +30/+50%,
    30/60/120-minute marks, NIFTY within 0.3 sigma of FAILED_BRK) holding on under the base beats selling at the
    next open ON AVERAGE in both halves, even where selling wins 60-80% of the time (near the -30% stop): the base's
    loss from there is capped, the recoveries are not. A sale the base does not already make costs money on average.
  * Hold-longer side: switching off the base's loser exits (SIGBRK/REVBRK/PDH) or the floor when they fire loses
    in both halves, and models of it have no skill (AUC about 0.5); a LATE_TP override model ranks P2 events
    (AUC 0.76 on 19 events) but changes too few trades to matter (P2 about +0.1% of net; its P1 stump loses on P2).
  * `WRidge` (below), the only candidate with a 2024-26 gain: +1.7% net, Sharpe +0.035, profit factor +0.010 over
    five years, but 2021-24 flat (-0.2%), 3 of 6 years better, account drawdown 0.2 points deeper (gate fails);
    no plateau (P2 change flips sign between c = 0.04 and 0.12); placebo p 0.33 (P2 only 0.11); BANKNIFTY better
    on 3 trades, SENSEX worse (2 trades). Acts on 14 of 737 trades. Not adopted.
"""
from __future__ import annotations

import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v23  # noqa: E402

FEATS = ("g", "pk", "dd", "held", "tod", "dte", "iv0", "div", "adelta", "decay", "vrp", "z_brk", "z_ent", "z_ext",
         "s5", "s15", "o5", "msp", "z_pd", "chan_pos", "stop_dist")
SIG_MIN = 1.0 / math.sqrt(252 * 375)


def _clip(x, lo=-10.0, hi=10.0):
    return lo if x < lo else hi if x > hi else x


class Track:
    """Per-trade running state for the features (kept in mem['mx'])."""

    def __init__(self, t):
        self.sg = 1.0 if t["right"] == "CE" else -1.0
        self.spots = [float(x) for x in t["pre_sc"]][-40:] or [float(t["entry_spot"])]
        self.spots.append(float(t["entry_spot"]))
        self.opts = [float(t["entry"])] * 6
        self.best = float(t["entry_spot"])
        self.ohi, self.ohi_held = float(t["entry"]), 0
        iv0 = t["entry_iv"]
        self.iv0 = iv0 if iv0 == iv0 and iv0 else 0.15
        self.sig = self.iv0 * SIG_MIN
        self.L = t["channel_high"] if self.sg > 0 else t["channel_low"]
        self.H = max(1e-9, t["channel_high"] - t["channel_low"])


def update(s):
    """Advance the running state with the closed minute `s` (call every minute)."""
    m = s.mem.get("mx")
    if m is None:
        m = s.mem["mx"] = Track(s.t)
    m.spots.append(s.spot)
    del m.spots[:-41]
    m.opts.append(s.c)
    del m.opts[:-6]
    m.best = max(m.best, s.spot_h) if m.sg > 0 else min(m.best, s.spot_l)
    if s.h > m.ohi + 1e-9:
        m.ohi, m.ohi_held = s.h, s.held
    return m


def features(rule, s, m):
    """The feature dict at the close of minute `s` (after update)."""
    t, e, sg = s.t, s.entry, m.sg
    held = max(1.0, float(s.held))
    g = s.c / e - 1
    pk = max(s.peak, s.h) / e - 1
    iv = s.iv if (s.iv == s.iv and s.iv) else m.iv0
    sp = m.spots
    rets = [math.log(b / a) for a, b in zip(sp[-31:-1], sp[-30:]) if a > 0 and b > 0]
    rv = math.sqrt(sum(r * r for r in rets) / len(rets) * 252 * 375) if rets else iv
    sig = m.sig
    es = t["entry_spot"]

    def zmove(a, b, n):
        return _clip(sg * (b / a - 1) / (sig * math.sqrt(max(1, n))))
    lv = s.mem.get("pd_lv")
    z_pd = 5.0 if lv is None else _clip(sg * (s.spot - lv) / (sig * math.sqrt(60) * s.spot), -5, 5)
    old = s.peak
    s.peak = max(s.peak, s.h)
    try:
        stop = super(ModelExit, rule).stop_level(s)
    finally:
        s.peak = old
    theta = s.theta if s.theta == s.theta else 0.0
    ad = s.absdelta
    return dict(
        g=g, pk=pk, dd=pk - g, held=held, tod=float(lab.mins(s.hm) - 555), dte=float(t["dte"]), iv0=m.iv0,
        div=iv - m.iv0, adelta=ad if ad is not None else 0.6, decay=-theta / max(1e-6, s.c),
        vrp=min(9.0, (rv / iv) ** 2),
        z_brk=_clip(sg * (s.spot - m.L) / m.L / (sig * math.sqrt(held))), z_ent=zmove(es, s.spot, held),
        z_ext=_clip(sg * (s.spot - m.best) / m.best / (sig * math.sqrt(held))),
        s5=zmove(sp[-6], sp[-1], 5), s15=zmove(sp[-16], sp[-1], 15), o5=m.opts[-1] / m.opts[0] - 1,
        msp=float(s.held - m.ohi_held), z_pd=z_pd, chan_pos=_clip(sg * (s.spot - m.L) / m.H),
        stop_dist=g - (stop / e - 1))


def in_phase(phase, f):
    if phase is None:
        return True
    armed = f["pk"] >= 0.20
    if phase == "L":
        return not armed and f["g"] < 0
    if phase == "E":
        return not armed and f["held"] <= 45
    if phase == "A":
        return not armed
    if phase == "W":
        return armed
    raise ValueError(phase)


def _tree(node, x):
    while isinstance(node, tuple):
        f, thr, left, right = node
        node = left if x[f] <= thr else right
    return node


def predict(model, f):
    """Model output for the feature dict f: P(hold better) for logit, E[diff] (entry units) for linear / trees."""
    kind = model["kind"]
    if kind in ("logit", "linear"):
        z = model["b"] + sum(w * (f[k] - mu) / sd for k, mu, sd, w in model["coef"])
        return 1 / (1 + math.exp(-_clip(z, -30, 30))) if kind == "logit" else z
    if kind in ("trees", "trees_logit"):
        z = model["init"] + model["lr"] * sum(_tree(tr, f) for tr in model["trees"])
        return 1 / (1 + math.exp(-_clip(z, -30, 30))) if kind == "trees_logit" else z
    raise ValueError(kind)


class ModelExit(v23.Base):
    """v22 prospect final + MODEL exit: at decision points (every `every` minutes held, from `every`), inside
    `phase`, sell at the next open when the model's P(hold better) < `thr` (classifiers) or E[hold - sell] < -`thr`
    (regressors, entry units). `record`: a list that receives (trade date, k, features) at every closed minute the
    base still holds (the model's training rows); `act=False` records without selling."""

    def __init__(self, model=None, thr=0.4, phase=None, every=5, record=None, act=True, name=None):
        super().__init__(name=name or "model exit")
        self.mx_model, self.mx_thr, self.mx_phase, self.mx_every = model, thr, phase, every
        self.mx_rec, self.mx_act = record, act

    def on_close(self, s):
        d = super().on_close(s)
        if self.mx_model is None and self.mx_rec is None:
            return d
        m = update(s)
        if d is not None or s.hm >= "15:09" or s.k + 1 >= len(s.t["hm"]):
            return d
        if self.mx_rec is None and not (s.held >= self.mx_every and s.held % self.mx_every == 0):
            return None
        f = features(self, s, m)
        if self.mx_rec is not None:
            self.mx_rec.append((s.t["d"], s.k, f))
        if not self.mx_act or self.mx_model is None or not in_phase(self.mx_phase, f):
            return None
        if not (s.held >= self.mx_every and s.held % self.mx_every == 0):
            return None
        y = predict(self.mx_model, f)
        sell = y < self.mx_thr if self.mx_model["kind"] in ("logit", "trees_logit") else y < -self.mx_thr
        return "MODEL" if sell else None


# ---- the one candidate that reached the full checks (trained on 2021-24 ONLY; acts only on armed trades) ---------
W_RIDGE_P1 = {"kind": "linear", "b": 0.047267, "coef": [
    ("g", 0.266173, 0.138225, -0.008926),
    ("pk", 0.337468, 0.129923, 0.011002),
    ("dd", 0.071294, 0.047489, 0.05608),
    ("held", 128.848143, 64.728931, 0.024912),
    ("tod", 227.057828, 63.049446, -0.025342),
    ("dte", 3.654913, 1.649708, -0.01037),
    ("iv0", 0.155932, 0.064451, 0.019782),
    ("div", 0.006469, 0.014099, 0.003226),
    ("adelta", 0.732446, 0.066925, 0.019014),
    ("decay", 0.068274, 0.032658, -0.014061),
    ("vrp", 0.305221, 0.213933, 0.004731),
    ("z_brk", 0.720976, 0.377891, -0.069802),
    ("z_ent", 0.682531, 0.369591, 0.096747),
    ("z_ext", -0.159805, 0.145104, -0.020215),
    ("s5", 0.132847, 0.600265, -0.007305),
    ("s15", 0.287281, 0.563142, 0.003232),
    ("o5", 0.010995, 0.047033, 0.013486),
    ("msp", 16.51716, 20.114261, 0.007313),
    ("z_pd", 4.123979, 1.413452, -0.000926),
    ("chan_pos", 0.944455, 0.683128, -0.01679),
    ("stop_dist", 0.1443, 0.050703, 0.062988),
]}


class WRidge(ModelExit):
    """Ridge E[hold - sell] on armed trades (best price >= +20%), trained on 2021-24 decision rows only; sells at the
    next open when the predicted hold-minus-sell is below -`c` entry units (pre-registered c = 0.10). NOT adopted:
    it fails v23.gate (2021-24 not better, 3 of 6 years, account drawdown) and its 2024-26 gain is not on a plateau."""

    def __init__(self, c=0.10):
        super().__init__(W_RIDGE_P1, c, "W", name=f"model exit W ridge c{c}")
