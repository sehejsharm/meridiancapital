"""Deep dive on the v22 candidate (the volume-confirmed blow-off exit): is the signal real, or ten lucky trades?

    MERIDIAN_LAB_DATA=<data> python -I v22_dive.py <lab dir> [event|placebo|surface|stress|jackknife|all]

  event     : every closed minute of every trade while v21 still holds it that prints a new high above +G, classed as
              a climax (bottom-third close on >= 2x the median volume) or an ordinary new high. For each: selling at the
              next open versus holding to v21's own exit (rupees per lot), and the next 15/30/60 minutes' best price.
  placebo   : the same 10 trades sold at a random other new-high minute above +50% (timing), and 10 random trades of
              the 76 that reach +50% sold at a random new-high minute (selection + timing); 5,000 draws each.
  surface   : the gain over v21 for arm 30-80%, wick 15-50%, volume 1.5-4x, P1 and P2 apart.
  stress    : extra slippage on the blow-off sale only, a fill at the next minute's low, a one-minute delay.
  jackknife : drop each changed trade in turn; drop the best two.
"""
from __future__ import annotations

import os
import random
import statistics as st
import sys

HERE = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v22g  # noqa: E402
import w7_metrics as M  # noqa: E402

LOT = lab.LOT
P1_END = M.P1_END
WICK, VOLX, ARM = 0.33, 2.0, 0.50


def held_bars(t, r):
    """Indices of the bars whose close the trade was still holding through under v21 (a sale at the next open is
    possible), and v21's raw exit price."""
    # A stop exit happens inside bar k; an on-close exit (signal, LATE_TP, EOD) decides on bar k and a sale at
    # k+1's open is v21's own exit. Either way the bars that can differ are 0 .. k-1.
    return range(0, max(0, r["k"])), r["exit"]


def events(trades, base, arm=0.20, wick=WICK, volx=VOLX):
    out = []
    for t, r in zip(trades, base):
        e = float(t["entry"])
        hi = e
        vols = []
        bars, x21 = held_bars(t, r)
        n = len(t["hm"])
        for j in bars:
            if j + 1 >= n or t["hm"][j] >= "15:09":
                break
            h, lo, c = float(t["h"][j]), float(t["l"][j]), float(t["c"][j])
            v = 0.0 if t["filled"][j] else float(t["vol"][j])
            new = h > hi + 1e-9
            hi = max(hi, h)
            if new and hi >= e * (1 + arm) and h > lo:
                med = st.median(vols) if vols else 0.0
                climax = (c - lo) / (h - lo) <= wick and med > 0 and v >= volx * med
                o1 = float(t["o"][j + 1])
                fwd = {m: max(float(x) for x in t["h"][j + 1:j + 1 + m]) / o1 - 1 for m in (15, 30, 60)}
                c30 = float(t["c"][min(n - 1, j + 30)]) / o1 - 1
                out.append(dict(d=str(t["d"]), j=j, gain=hi / e - 1, climax=climax, first=None,
                                sell_vs_hold=(o1 - x21) * LOT, fwd=fwd, c30=c30, wickpos=(c - lo) / (h - lo),
                                vrel=v / med if med else float("nan")))
            vols.append(v)
    seen = set()
    for ev in out:
        key = (ev["d"], ev["climax"])
        ev["first"] = key not in seen
        seen.add(key)
    return out


def mean_ci(xs):
    if len(xs) < 2:
        return (xs[0] if xs else float("nan")), float("nan")
    m = st.mean(xs)
    return m, 1.96 * st.stdev(xs) / len(xs) ** 0.5


def report_events(trades, base, label):
    for arm in (0.2, 0.3, 0.5):
        ev = events(trades, base, arm)
        for first in (False, True):
            sel = [x for x in ev if x["first"]] if first else ev
            cl = [x for x in sel if x["climax"]]
            ot = [x for x in sel if not x["climax"]]
            if not cl:
                continue
            m1, c1 = mean_ci([x["sell_vs_hold"] for x in cl])
            m0, c0 = mean_ci([x["sell_vs_hold"] for x in ot])
            f1 = st.mean(x["fwd"][30] for x in cl)
            f0 = st.mean(x["fwd"][30] for x in ot)
            w1 = sum(x["sell_vs_hold"] > 0 for x in cl) / len(cl)
            w0 = sum(x["sell_vs_hold"] > 0 for x in ot) / len(ot)
            print(f"{label} arm +{arm:.0%} {'first per trade' if first else 'all bars      '}: "
                  f"climax n={len(cl):4} sell-vs-hold {m1:+7.0f} +/-{c1:5.0f} (sell better {w1:.0%}) next-30m best {f1:+.1%} | "
                  f"other new highs n={len(ot):5} {m0:+7.0f} +/-{c0:5.0f} ({w0:.0%}) next-30m best {f0:+.1%}")


def changed(base, cand):
    return [i for i, (a, b) in enumerate(zip(base, cand)) if abs(a["net"] - b["net"]) > 1e-6]


def placebo(trades, base, cand, draws=5000, seed=7):
    rng = random.Random(seed)
    ch = changed(base, cand)
    actual = sum(cand[i]["net"] - base[i]["net"] for i in ch)
    # new-high bars above +50% for every trade, with the sale value at the next open vs v21
    nh = {}
    for i, (t, r) in enumerate(zip(trades, base)):
        e, hi, bars = float(t["entry"]), float(t["entry"]), []
        rng_bars, x21 = held_bars(t, r)
        for j in rng_bars:
            if j + 1 >= len(t["hm"]) or t["hm"][j] >= "15:09":
                break
            h = float(t["h"][j])
            if h > hi + 1e-9 and h >= e * (1 + ARM):
                bars.append((float(t["o"][j + 1]) - x21) * LOT)
            hi = max(hi, h)
        if bars:
            nh[i] = bars
    timing = []
    for _ in range(draws):
        timing.append(sum(rng.choice(nh[i]) for i in ch if i in nh))
    pool = list(nh)
    sel = []
    for _ in range(draws):
        sel.append(sum(rng.choice(nh[i]) for i in rng.sample(pool, len(ch))))
    p_t = sum(x >= actual for x in timing) / draws
    p_s = sum(x >= actual for x in sel) / draws
    print(f"actual gain over v21 on the {len(ch)} changed trades: Rs {actual:+,.0f} (charges are equal either way)")
    print(f"  placebo A (same trades, random new-high minute above +50%): mean {st.mean(timing):+,.0f}, "
          f"95th pct {sorted(timing)[int(.95 * draws)]:+,.0f}; P(placebo >= actual) = {p_t:.3f}")
    print(f"  placebo B ({len(ch)} random trades of the {len(pool)} reaching +50%, random new-high minute): mean "
          f"{st.mean(sel):+,.0f}, 95th pct {sorted(sel)[int(.95 * draws)]:+,.0f}; P(placebo >= actual) = {p_s:.3f}")


def surface(trades, base):
    rows = []
    for at in (0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 0.8):
        for wk in (0.15, 0.2, 0.25, 0.33, 0.4, 0.5):
            for vx in (1.5, 2.0, 2.5, 3.0, 4.0):
                r = lab.run(trades, v22g.Green(late_at=at, late_w=1.0, late_wick=wk, late_vol=vx))
                d1 = sum(b["net"] - a["net"] for a, b in zip(base, r) if str(a["d"]) < P1_END)
                d2 = sum(b["net"] - a["net"] for a, b in zip(base, r) if str(a["d"]) >= P1_END)
                rows.append((at, wk, vx, d1, d2, len(changed(base, r))))
    pos = sum(1 for x in rows if x[3] + x[4] > 0)
    both = sum(1 for x in rows if x[3] > 0 and x[4] > 0)
    print(f"{len(rows)} settings: total gain > 0 in {pos}, gain in both P1 and P2 in {both}")
    for vx in (1.5, 2.0, 2.5, 3.0, 4.0):
        print(f"\nvolume >= {vx}x median: total gain over v21 (Rs, per lot), rows = arm, columns = close position in range")
        print("  arm   " + "".join(f"{w:>10.0%}" for w in (0.15, 0.2, 0.25, 0.33, 0.4, 0.5)))
        for at in (0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.7, 0.8):
            cells = [x for x in rows if x[0] == at and x[2] == vx]
            print(f"  +{at:.0%} " + "".join(f"{x[3] + x[4]:>+10,.0f}" for x in cells))
    return rows


class Delayed(v22g.V22):
    """The blow-off sale one minute late (the program needs the bar's volume, which may arrive late)."""

    def on_close(self, s):
        if s.mem.get("blow_pending"):
            return "BLOWOFF"
        d = super().on_close(s)
        if d == "BLOWOFF":
            s.mem["blow_pending"] = True
            return None
        return d


def stress(trades, base):
    v = lab.run(trades, v22g.V22())
    ch = changed(base, v)
    gain = sum(v[i]["net"] - base[i]["net"] for i in ch)
    print(f"v22 gain over v21: Rs {gain:+,.0f} on {len(ch)} trades")
    for extra in (1, 2, 3, 5):
        g = sum(v[i]["net"] - extra * LOT - base[i]["net"] for i in ch)
        print(f"  extra Rs {extra} slippage on each blow-off sale only: {g:+,.0f}")
    worst = 0.0
    for i in ch:
        t, r = trades[i], v[i]
        k = r["k"] + 1
        lo = float(t["l"][k]) if k < len(t["l"]) else r["exit"]
        worst += (lo - r["exit"]) * LOT
    print(f"  every blow-off sale filled at the next minute's LOW instead of its open: {gain + worst:+,.0f}")
    dl = lab.run(trades, Delayed())
    print(f"  sale one minute late (at the open of the minute after next): "
          f"{sum(b['net'] - a['net'] for a, b in zip(base, dl)):+,.0f}")


def jackknife(base, cand):
    ch = changed(base, cand)
    d = sorted(((cand[i]["net"] - base[i]["net"], str(base[i]["d"])) for i in ch), reverse=True)
    tot = sum(x for x, _ in d)
    print("per changed trade (best first):", ", ".join(f"{dd} {x:+,.0f}" for x, dd in d))
    print(f"total {tot:+,.0f}; without the best one {tot - d[0][0]:+,.0f}; without the best two {tot - d[0][0] - d[1][0]:+,.0f}; "
          f"min over drop-one {min(tot - x for x, _ in d):+,.0f}")


if __name__ == "__main__":
    what = sys.argv[2] if len(sys.argv) > 2 else "all"
    T = lab.load()
    base = lab.run(T, v22g.Green())
    cand = lab.run(T, v22g.V22())
    label = os.environ.get("MARKET", "NIFTY")
    if what in ("event", "all"):
        report_events(T, base, label)
    if what in ("placebo", "all"):
        placebo(T, base, cand)
    if what in ("jackknife", "all"):
        jackknife(base, cand)
    if what in ("stress", "all"):
        stress(T, base)
    if what in ("surface", "all"):
        surface(T, base)
