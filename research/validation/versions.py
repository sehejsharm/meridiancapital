"""Every set of trading rules the program has had, on the same days, one lot each.   python -I versions.py <store> <raw> <out.json>

Rules rebuilt from docs/PROGRAM_CHANGELOG.md, the notes in the program and the retired built-in engine. Versions not listed changed
sizing, order handling or the display, not the trades: v8 = v7, v13-v16 = v12, v19.1 = v19, v21/v23/v23.1/v23.2 = v20.
Every version was written while looking at May 2021 - May 2026, so only the days outside it are a fair comparison."""
import json
import os
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402

NONE = dict(LTP_LV=99, RUN_AT=99, RB_R=-1, SIG_K=-1, PD_K=-1)
V7 = dict(NONE, STOP=.45, W0=.20, ITM=1, DMAX=8)
V9 = {**V7, "LTP_LV": .40}
V10 = {**V9, "RUN_AT": .90}
V11 = {**V10, "DMAX": 6}
V12 = {**V11, "ITM": 2}
V17 = {**V12, "STOP": .30}
V18 = {**V17, "W0": .275}
V19 = {**V18, "RB_R": 1, "SIG_K": 1}
RULES = {"before v7": dict(NONE, STOP=.45, BE=.25, W0=.35, W1=.35, ITM=1, DMAX=8), "v7-v8": V7, "v9": V9, "v10": V10, "v11": V11,
         "v12-v16": V12, "v17": V17, "v18": V18, "v19": V19, "v20-v23.2": {}, "v22": {}}


def extra(S, name, r, worst):
    """The exits engine.py does not have: the +90 point index target (before v7), v22's profit floor and IV_GAIN."""
    if name not in ("before v7", "v22"):
        return r
    for g in range(len(r["day"])):
        i, xi, c, e, sg = int(r["i"][g]), int(r["xi"][g]), int(r["c"][g]), float(r["entry"][g]), int(r["side"][g])
        first = i + 1 + r["late"]
        peak, hit, spot0, iv0 = e, False, S.x[i, 3], float(r["iv"][g])
        strike = strike_of(S, c)
        floor = e + 625 / S.lot
        floor += (E.charges(e, floor, S.lot, E.STT)) / S.lot
        arm, ok = e + 2500 / S.lot, not iv0 > .20
        for j in range(first, xi + 1):
            q = S.p[c, S.m[j] - 555]
            if q[3] < 0:
                continue
            o, h, lo, cl = q / 100.0
            if name == "before v7":
                if (S.x[j, 1] - spot0 if sg > 0 else spot0 - S.x[j, 2]) >= 9000 and j < xi:
                    r["exit"][g], r["xi"][g] = cl, j
                    break
                continue
            lvl = min(floor, peak)
            if ok and peak >= arm - 1e-6 and lo <= lvl and (j < xi or r["exit"][g] < lvl):
                r["exit"][g], r["xi"][g] = (lo if worst else min(o, lvl)), j
                break
            peak = max(peak, h)
            if not hit and peak >= 1.25 * e:
                hit = True
                if j < xi and S.m[j] < 909 and cl > e:
                    t = (r["dte"][g] * 1440 + 930 - S.m[j]) / 525600.0
                    if E.implied(cl, S.x[j, 3] / 100.0, float(strike), t, sg > 0) - iv0 >= .04:
                        r["exit"][g], r["xi"][g] = cl, j
                        break
    return r


def strike_of(S, c):
    b = S.blocks[np.searchsorted(S.blocks[:, 5], c, "right") - 1]
    return int(b[3] + S.step * ((c - b[5]) // 2))


def play(S, name, slip=E.SLIP, **kw):
    """Net rupees per lot and share of the premium for every day with option prices (nan: no trade)."""
    r = E.run(S, E.cfg(**{**RULES[name], **kw}))
    ok = r["fail"] == 0
    r = {k: v[ok] for k, v in r.items()}
    r["late"] = max(0, kw.get("DIN", 0) - 1)
    r = extra(S, name, r, kw.get("WORST", -1) >= 0)
    n = np.full(len(S.days), np.nan)
    n[r["day"]] = E.net(r["entry"], r["exit"], slip, S.lot)
    w = np.full(len(S.days), np.nan)
    w[r["day"]] = n[r["day"]] / (r["entry"] * S.lot)
    return n, w


def drop(n):
    eq = np.cumsum(np.nan_to_num(n))
    return float((np.maximum.accumulate(np.r_[0, eq])[1:] - eq).max())


def main(store, raw, dst):
    S = E.Store(store)
    d = S.days.astype(str)
    names = list(RULES)
    base = {v: play(S, v) for v in names}
    late = {v: play(S, v, DIN=1)[0] for v in names}
    bad = {v: play(S, v, WORST=0)[0] for v in names}
    dear = {v: play(S, v, slip=1.0)[0] for v in names}
    from regimes import daily
    vix = daily(os.path.join(raw, "vix")) if os.path.isdir(os.path.join(raw, "vix")) else None
    first = np.array([S.x[S.d0[q], 0] if S.d0[q] < S.d0[q + 1] else np.nan for q in range(len(d))]) / 100
    close = np.array([S.x[S.d0[q + 1] - 1, 3] if S.d0[q] < S.d0[q + 1] else np.nan for q in range(len(d))]) / 100
    ma = np.array([np.nanmean(close[max(0, q - 100):q]) if q > 20 else np.nan for q in range(len(d))])
    up = np.r_[False, close[:-1] > ma[1:]]
    rng = np.array([np.nan if q < 10 else np.nanmean((S.hi[q - 10:q] - S.lo[q - 10:q]) / 100 / close[q - 10:q]) for q in range(len(d))])
    lo3, hi3 = np.nanpercentile(rng, [33, 67])
    gap = np.r_[np.nan, first[1:] / close[:-1] - 1]
    u = S.unseen
    cuts = {"built on (May 2021 - May 2026)": ~u, "unseen: early 2021": u & (d < "2021-06"), "unseen: Jun-Dec 2026": u & (d > "2026-05"), "unseen: both": u,
            **{y: np.char.startswith(d, y) for y in ("2021", "2022", "2023", "2024", "2025", "2026")},
            "quiet market": rng <= lo3, "normal market": (rng > lo3) & (rng < hi3), "wild market": rng >= hi3, "NIFTY rising (above 100-day)": up, "NIFTY falling (below 100-day)": ~up,
            "gap of 0.5% or more": abs(gap) >= .005}
    table = {k: {v: round(E.pf(base[v][0][w & ~np.isnan(base[v][0])]), 3) for v in names} for k, w in cuts.items()}
    every = np.ones(len(d), bool)
    for k, alt in {"buy one minute late": late, "stops fill at the worst price of the minute": bad, "Rs 1 slippage each way": dear}.items():
        for lab, w in ((k, every), (k + ", unseen", u)):
            table[lab] = {v: round(E.pf(alt[v][w & ~np.isnan(alt[v])]), 3) for v in names}
    for m in ("BANKNIFTY", "SENSEX"):
        M = E.Store(store, m)
        table[m] = {v: round(E.pf((lambda n: n[~np.isnan(n)])(play(M, v)[0])), 3) for v in names}
    ref = base["v20-v23.2"]
    summ = {}
    G = np.random.default_rng(1)
    for v in names:
        n, w = base[v]
        z = lambda q: dict(trades=int((~np.isnan(n[q])).sum()), pf=round(E.pf(n[q][~np.isnan(n[q])]), 3), mean_pct=round(100 * float(np.nanmean(w[q])), 2),  # noqa: B023,E731
                           win=round(float((n[q][~np.isnan(n[q])] > 0).mean()), 3), profit_to_worst_fall=round(float(np.nansum(n[q])) / max(1, drop(n[q])), 2),
                           worst_fall_vs_v23=round(drop(n[q]) / drop(ref[0][q]), 2))
        row = {k: z(q) for k, q in (("all", every), ("built_on", ~u), ("unseen", u))}
        for k, q in (("all", every), ("unseen", u)):       # v23's rules minus these, paired by week
            diff = np.nan_to_num(ref[1][q]) - np.nan_to_num(w[q])
            days = d[q]
            wk = np.unique([np.datetime64(x).astype("datetime64[W]").astype(int) for x in days], return_inverse=True)[1]
            s = np.bincount(wk, diff)
            b = s[G.integers(0, len(s), (10000, len(s)))].sum(1) / len(diff) * 100
            row[k]["v23_minus_this_pct_a_day"] = [round(float(100 * diff.mean()), 3), *(round(float(x), 3) for x in np.percentile(b, [2.5, 97.5]))]
        summ[v] = row
    best = {k: max(t, key=t.get) for k, t in table.items()}
    rank = {v: round(float(np.mean([sorted(t.values(), reverse=True).index(t[v]) + 1 for t in table.values()])), 2) for v in names}
    wins = {v: sum(b == v for b in best.values()) for v in names}
    under = {v: sum(t[v] < 1 for t in table.values()) for v in names}
    res = dict(summary=summ, table=table, best=best, average_rank=rank, wins=wins, scenarios_that_lose=under, scenarios=len(table))
    with open(dst, "w") as f:
        json.dump(res, f, indent=1)
    print(f"{'':46s}" + "".join(f"{v[:9]:>10s}" for v in names))
    for k, t in table.items():
        print(f"{k:46s}" + "".join(f"{t[v]:10.2f}" for v in names), best[k])
    for k, t in (("average rank", rank), ("best in", wins), ("loses in", under)):
        print(f"{k:46s}" + "".join(f"{t[v]:10}" for v in names))
    for v in names:
        print(v, json.dumps(summ[v]))


if __name__ == "__main__":
    main(*sys.argv[1:4])
