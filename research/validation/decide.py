"""Which version: PLAN.md, "the rule for the decision".   python -I decide.py <store with the fresh data> <out.json>

Shares of the premium paid and ratios only; one lot; every figure is after charges and slippage."""
import itertools
import json
import sys
from datetime import date

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402
import versions as V  # noqa: E402

NAMES = ["v12-v16", "v17", "v18", "v19", "v20-v23.2", "v22"]
PARTS = {"v12-v16": 0, "v17": 0, "v18": 1, "v19": 3, "v20-v23.2": 4, "v22": 6}     # exits added after v17
NOW = "v20-v23.2"
SLIP = {"NIFTY": .30, "BANKNIFTY": 1.0, "SENSEX": 1.0}
CAP = {"NIFTY": 600, "BANKNIFTY": 1e9, "SENSEX": 1e9}
FAR = dict(DMIN=7, DMAX=8)
G = np.random.default_rng(20261223)


class Trades:
    """One row per trade, whatever the version: set, market, week, day; and each version's or setting's result beside it."""

    def __init__(self, folder):
        self.S = {m: E.Store(folder, m) for m in SLIP}
        self.legs = []                                          # (market, contract window, days, set of each day)
        for m, S in self.S.items():
            has = np.flatnonzero(S.has)
            f = E.run(S, E.cfg(PMAX=CAP[m]), days=has)["fail"]
            near, far = has[f == 0], has[f == 2]
            g = E.run(S, E.cfg(PMAX=CAP[m], **FAR), days=far)["fail"]
            far = far[g == 0]
            new = S.days.astype(str)[near] > "2026-05-27"
            self.legs.append((m, {}, near, np.where(S.unseen[near], "F", "old") if m == "NIFTY" else np.where(new, "B near", "C")))
            self.legs.append((m, FAR, far, np.full(len(far), "A" if m == "NIFTY" else "B far")))
        self.set = np.concatenate([g[3] for g in self.legs])
        self.market = np.concatenate([np.full(len(g[2]), g[0]) for g in self.legs])
        self.dord = np.concatenate([self.S[g[0]].dord[g[2]] for g in self.legs])
        self.week = np.unique((self.dord - 1) // 7, return_inverse=True)[1]
        self.old, self.live = self.set == "old", np.isin(self.set, ["F", "C", "B near"])
        self.fresh = np.isin(self.set, ["A", "B near", "B far", "F"])
        self.untouched = np.isin(self.set, ["A", "B near", "B far"])

    def version(self, v, slip=1.0, **kw):
        """(share of the premium, rupees a lot) for every trade."""
        a, b = [], []
        for m, window, days, _ in self.legs:
            S = self.S[m]
            r = E.run(S, E.cfg(**{**V.RULES[v], "PMAX": CAP[m], "DMIN": 2, "DMAX": 6, **window, **kw}), days=days)
            r["late"] = max(0, kw.get("DIN", 0) - 1)
            ok = r["fail"] == 0
            r = V.extra(S, v, {k: (x[ok] if k != "late" else x) for k, x in r.items()}, kw.get("WORST", -1) >= 0)
            n, w = np.full(len(days), np.nan), np.full(len(days), np.nan)
            n[ok] = E.net(r["entry"], r["exit"], SLIP[m] * slip, S.lot)
            w[ok] = n[ok] / (r["entry"] * S.lot)
            a.append(w)
            b.append(n)
        return np.concatenate(a), np.concatenate(b)

    def settings(self, rows):
        """Share of the premium for every (setting, trade)."""
        out = []
        for m, window, days, _ in self.legs:
            S = self.S[m]
            paid = E.run(S, E.cfg(PMAX=CAP[m], **window), days=days)["entry"] * S.lot
            P = np.array([E.cfg(**{**q, "PMAX": CAP[m], **window}) for q in rows])
            out.append(E.many(S, P, days=days, slip=SLIP[m]) / paid)
        return np.concatenate(out, 1)

    def draw(self, where, n=10000):
        """Weights of the trades in `where` for n resamples of whole weeks: a function giving the mean of a column in each."""
        wk = np.unique(self.week[where], return_inverse=True)[1]
        k = wk.max() + 1
        pick = np.stack([np.bincount(G.integers(0, k, k), minlength=k) for _ in range(n)]).astype(float)
        cnt = pick @ np.bincount(wk, minlength=k)
        return lambda x: pick @ np.bincount(wk, np.nan_to_num(x[where]), minlength=k) / cnt


def random_exits(n):
    g, rows = np.random.default_rng(7), []
    u = lambda a, b: float(g.uniform(a, b))  # noqa: E731
    for _ in range(n):
        w1 = u(.10, .40)
        q = dict(STOP=u(.2, .6), BE=u(.1, .4), W1=w1, W0=w1 + (u(0, .2) if g.random() < .5 else 0), WT=u(60, 300), RUN_GAP=u(.05, .25))
        q["RUN_AT"] = u(.5, 1.5) if g.random() < .7 else 99
        q["LTP_LV"], q["LTP_MIN"] = (u(.2, 1.0) if g.random() < .7 else 99), int(g.integers(60, 301))
        q["RB_R"] = (u(.5, 1.0) if g.random() < .5 else 1.0) if g.random() < .5 else -1
        q["SIG_K"] = u(.5, 3.0) if g.random() < .5 else -1
        q["PD_K"], q["PD_N"] = (u(.05, .5) if g.random() < .5 else -1), int(g.integers(1, 31))
        rows.append(q)
    return rows


def pct(x, d=2):
    return round(100 * float(x), d)


def fall(n):
    eq = np.cumsum(np.nan_to_num(n))
    return float((np.maximum.accumulate(np.r_[0, eq])[1:] - eq).max())


def rule(T, W, many, alt, fresh, untouched, f, un):
    """PLAN.md, steps 1 and 2, on the given fresh and untouched trades."""
    R, out = {v: W[v][0] for v in NAMES}, {}
    # how far a backtest can be believed
    X, Y = many[:, T.old].mean(1), many[:, fresh].mean(1)
    slope = float(np.polyfit(X, Y, 1)[0])
    b = min(1.0, max(0.0, slope))
    a = Y.mean() - b * X.mean()
    sp = float(np.std(Y - a - b * X))
    mid, est = many.mean(0), {}
    for v in NAMES:
        h, old = float(np.nanmean(R[v][fresh])), float(np.nanmean(R[v][T.old]))
        sh = float(np.std(f(R[v] - mid)))
        w = sp ** 2 / (sp ** 2 + sh ** 2)
        est[v] = dict(old=pct(old), fresh=pct(h), line_says=pct(a + b * old), weight_on_own_fresh=round(w, 2), estimate=pct(w * h + (1 - w) * (a + b * old), 3))
    top = np.argsort(X)[-30:]
    out["transfer"] = dict(slope=round(slope, 3), used=round(b, 3), correlation=round(float(np.corrcoef(X, Y)[0, 1]), 3), scatter_pct=pct(sp),
                           random_settings=dict(old=pct(X.mean()), fresh=pct(Y.mean())), top_1pct_on_old_years=dict(old=pct(X[top].mean()), fresh=pct(Y[top].mean())))
    out["estimate"] = est
    best = max(NAMES, key=lambda v: est[v]["estimate"])
    close = [v for v in NAMES if est[best]["estimate"] - est[v]["estimate"] <= .1]
    pick = min(close, key=lambda v: (PARTS[v], -est[v]["estimate"]))
    out["best_estimate"], out["within_0.1"], out["pick_before_gates"] = best, close, pick
    # each version against v23.2, with chances
    out["against_v23.2"] = {}
    for v in NAMES:
        d, row = R[v] - R[NOW], {}
        for k, w, dr in (("fresh", fresh, f), ("never looked at", untouched, un)):
            z = dr(d)
            row[k] = dict(lead_pct=pct(np.nanmean(d[w]), 3), range_pct=[pct(q, 2) for q in np.percentile(z, [2.5, 97.5])], chance_ahead=round(float((z > 0).mean()), 3))
        out["against_v23.2"][v] = row
    # the gates
    near = T.old | (T.set == "F")
    order = np.argsort(T.dord[near], kind="stable")
    falls = {v: fall(W[v][1][near][order]) for v in NAMES}
    gates = {}
    for v in NAMES:
        d = (R[v] - R[NOW])[fresh]
        s = {k: pct(np.nanmean((x[v] - x[NOW])[fresh]), 3) for k, x in alt.items()}
        q = dict(ahead_on_never_looked_at=bool(np.nanmean((R[v] - R[NOW])[untouched]) > 0), stress_lead_pct=s, ahead_in_2_of_3=sum(z > 0 for z in s.values()) >= 2,
                 lead_without_best_3_pct=pct(np.sort(np.nan_to_num(d))[:-3].mean(), 3), worst_fall_vs_v23=round(falls[v] / falls[NOW], 2))
        q["passes"] = v == NOW or bool(q["ahead_on_never_looked_at"] and q["ahead_in_2_of_3"] and q["lead_without_best_3_pct"] > 0 and q["worst_fall_vs_v23"] <= 1.25)
        gates[v] = q
    out["gates"] = gates
    out["PICK"] = pick if gates[pick]["passes"] else NOW
    return out


def chance(z):
    ch = float((z > 0).mean())
    return round(ch, 3), "ladder" if ch >= .95 else "one lot" if ch >= .8 else "one lot, fixed loss, then stop" if ch >= .5 else "no real money"


def halves(T, R, use):
    """How often the best version of six twelfths of the time is below the middle on the other six."""
    key = np.argsort(T.dord, kind="stable")
    M = np.nan_to_num(np.stack([R[v][key[use[key]]] for v in NAMES], 1))
    blk = np.array_split(np.arange(len(M)), 12)
    s_, c_ = np.stack([M[q].sum(0) for q in blk]), np.array([len(q) for q in blk])
    low, win, combos = 0, {v: 0 for v in NAMES}, list(itertools.combinations(range(12), 6))
    for q in combos:
        i = np.isin(range(12), q)
        p, o = s_[i].sum(0) / c_[i].sum(), s_[~i].sum(0) / c_[~i].sum()
        j = int(np.argmax(p))
        win[NAMES[j]] += 1
        low += int((o < o[j]).sum()) < 2.5
    return dict(best_of_one_half_is_below_the_middle_on_the_other=round(low / len(combos), 2), best_in_the_first_half={k: round(x / len(combos), 2) for k, x in win.items()})


def seen_total(T, R):
    """v11 had seen one figure of the dropped group: its total under v10's exits, one strike in the money. The lead of each version over
    v23.2, uncorrected and corrected for that figure having been unlucky (its fair value then being the average of all NIFTY trades)."""
    x = []
    for m, window, days, _ in T.legs:
        S = T.S[m]
        r = E.run(S, E.cfg(**{**V.RULES["v10"], "PMAX": CAP[m], "DMIN": 2, "DMAX": 6, **window}), days=days)
        q = E.net(r["entry"], r["exit"], SLIP[m], S.lot) / (np.maximum(r["entry"], 1e-9) * S.lot)
        x.append(np.where(r["fail"] == 0, q, 0))
    x, g = np.concatenate(x), T.dropped
    fair = x[g | T.old].mean()
    out = dict(trades=int(g.sum()), seen_pct=pct(x[g].mean()), fair_pct=pct(fair), lead_over_v23={})
    for v in NAMES:
        d = np.nan_to_num(R[v] - R[NOW])
        add = -np.cov(d[g], x[g])[0, 1] / np.var(x[g], ddof=1) * (x[g].mean() - fair) * g.sum()
        out["lead_over_v23"][v] = {k: dict(as_planned=pct(d[w].mean()), corrected=pct((d[w].sum() + add) / w.sum())) for k, w in (("never looked at", T.untouched), ("fresh", T.fresh))}
    return out


def years(T, x, where, trades=147, n=20000):
    """The deepest fall, and the running total at the end, of n runs of `trades` trades drawn in whole weeks; and the trade at which each depth is first met."""
    wk = np.unique(T.week[where], return_inverse=True)[1]
    y = np.nan_to_num(x[where])[np.argsort(wk, kind="stable")]
    c = np.bincount(wk)
    pad = np.full((len(c), c.max()), np.nan)
    pad[np.arange(c.max()) < c[:, None]] = y
    k = int(trades / c.mean() * 1.5) + 10
    z = pad[G.integers(0, len(c), (n, k))].reshape(n, -1)
    ok = ~np.isnan(z)
    cnt = np.cumsum(ok, 1)
    if cnt[:, -1].min() < trades:
        raise ValueError("a run is too short")
    eq = np.cumsum(np.where(ok & (cnt <= trades), z, 0), 1)
    down = np.maximum(np.maximum.accumulate(eq, 1), 0) - eq
    return down, cnt, eq[:, -1]


def main(folder, dst):
    T = Trades(folder)
    T.dropped = (T.set == "A") & (T.dord <= E.LAST_TUNED)
    W = {v: T.version(v) for v in NAMES}
    R = {v: W[v][0] for v in NAMES}
    out = dict(trades={k: int((T.set == k).sum()) for k in ("old", "A", "B near", "B far", "F", "C")}, fresh=int(T.fresh.sum()))
    sets = {"old years": T.old, "fresh (A+B+F)": T.fresh, "never looked at (A+B)": T.untouched, "A: NIFTY 7-8 days": T.set == "A", "B: SENSEX, BANKNIFTY fresh": np.isin(T.set, ["B near", "B far"]),
            "F: NIFTY fresh 2-6 days": T.set == "F", "C: SENSEX, BANKNIFTY old 2-6 days": T.set == "C"}
    out["mean_pct"] = {k: {v: pct(np.nanmean(R[v][w])) for v in NAMES} for k, w in sets.items()}
    out["profit_factor"] = {k: {v: round(E.pf(W[v][1][w] if "NIFTY" in k.split(":")[-1][:6] or k == "old years" else R[v][w]), 2) for v in NAMES} for k, w in sets.items()}

    # the rule, as planned
    many = T.settings(random_exits(3000))
    f, fo, un, lv = T.draw(T.fresh), T.draw(T.old), T.draw(T.untouched), T.draw(T.live)
    alt = {k: {v: T.version(v, **kw)[0] for v in NAMES} for k, kw in (("one minute late", dict(DIN=1)), ("worst price of the minute", dict(WORST=0)), ("triple slippage", dict(slip=3.0)))}
    out.update(rule(T, W, many, alt, T.fresh, T.untouched, f, un))
    kx, ky = (np.stack([d(many[s])[:400] for s in range(0, 3000, 5)]) for d in (fo, f))              # weeks resampled on both sides
    out["transfer"]["slope_range"] = [round(float(q), 2) for q in np.percentile([np.polyfit(kx[:, j], ky[:, j], 1)[0] for j in range(400)], [2.5, 97.5])]
    out["trade"] = {}
    for v in NAMES:
        z = lv(R[v])
        ch, call = chance(z)
        out["trade"][v] = dict(trades=int(T.live.sum()), mean_pct=pct(np.nanmean(R[v][T.live])), range_pct=[pct(q) for q in np.percentile(z, [2.5, 97.5])], chance_it_makes_money=ch, call=call)

    # reported only: each rule by itself
    steps = {"v17: stop 45% -> 30%": ("v17", "v12-v16"), "v18: wider early trail": ("v18", "v17"), "v19: failed-breakout exits": ("v19", "v18"), "v20: previous-day level exit": ("v20-v23.2", "v19"),
             "v22: profit floor, IV gain": ("v22", "v20-v23.2")}
    out["rule_effect_pct"] = {}
    for k, (x, y) in steps.items():
        d = R[x] - R[y]
        z = f(d)
        out["rule_effect_pct"][k] = {**{s: pct(np.nanmean(d[w]), 2) for s, w in sets.items()}, "fresh_range": [pct(q) for q in np.percentile(z, [2.5, 97.5])], "chance_it_helps_fresh": round(float((z > 0).mean()), 2),
                                     "trades_changed_fresh": int((np.abs(d[T.fresh]) > 1e-9).sum())}
    # the program's real first candle
    s14 = {v: T.version(v, START=614, CUT=839)[0] for v in NAMES}
    out["first_candle_10:14"] = {k: {v: pct(np.nanmean(s14[v][w])) for v in NAMES} for k, w in (("fresh", T.fresh), ("never looked at", T.untouched), ("live-like", T.live))}
    # other channels and strikes on the fresh NIFTY days
    oth = {v: [] for v in NAMES}
    for lb, itm in itertools.product((60, 75, 90, 105, 120), (0, 1, 2, 3)):
        for v in NAMES:
            oth[v].append(np.nanmean(V.play(T.S["NIFTY"], v, LB=lb, ITM=itm)[1][T.S["NIFTY"].unseen]))
    out["other_entries_on_F_pct"] = {v: dict(mean=pct(np.mean(oth[v])), ahead_of_v23_in=f"{int((np.array(oth[v]) > np.array(oth[NOW])).sum())} of 20") for v in NAMES}
    out["half_and_half"] = halves(T, R, T.old | T.fresh)

    # added after the results (PLAN.md, last section): the group v11 had seen, and the fixed loss
    out["half_and_half_fresh_only"] = halves(T, R, T.fresh)
    out["seen_by_v11"] = seen_total(T, R)
    g = rule(T, W, many, alt, T.fresh & ~T.dropped, T.untouched & ~T.dropped, T.draw(T.fresh & ~T.dropped), T.draw(T.untouched & ~T.dropped))
    out["without_that_group"] = {k: g[k] for k in ("transfer", "estimate", "best_estimate", "within_0.1", "pick_before_gates", "against_v23.2", "gates", "PICK")}
    pick, few = out["PICK"], T.live & (T.set != "C")
    out["trade_other_readings"] = {k: dict(mean_pct=pct(np.nanmean(x[w])), chance_it_makes_money=chance(d(x))[0]) for k, x, w, d in (
        *((q, alt[q][pick], T.live, lv) for q in alt), ("without the SENSEX and BANKNIFTY trades the studies had used", R[pick], few, T.draw(few)),
        ("fresh NIFTY trades alone", R[pick], T.set == "F", T.draw(T.set == "F")), ("v18, without those SENSEX and BANKNIFTY trades", R["v18"], few, T.draw(few)))}
    down, cnt, _ = years(T, R[pick], T.old)
    line = float(np.quantile(down.max(1), .95))
    out["stop_line"] = dict(average_premiums=round(line, 2), typical_year_if_the_backtest_is_true=round(float(np.median(down.max(1))), 2))
    for k, w in (("old years", T.old), ("live-like", T.live), ("fresh NIFTY", T.set == "F")):
        for yrs in (1, 3):
            down, cnt, end = years(T, R[pick], w, 147 * yrs)
            hit = down >= line
            r = hit.any(1)
            out["stop_line"][f"{k}, {yrs} year" + "s" * (yrs > 1)] = dict(reached=round(float(r.mean()), 3), median_trades_to_reach=int(np.median(cnt[r, hit[r].argmax(1)])) if r.any() else None, losing=round(float((end < 0).mean()), 2))
    # the months since the settings were last tuned, one lot from the first day, against that line
    o = np.flatnonzero((T.set == "F") & (T.dord > E.LAST_TUNED))
    o = o[np.argsort(T.dord[o])]
    out["since_28_May_2026"] = dict(trades=len(o))
    for v in NAMES:
        eq = np.cumsum(np.nan_to_num(R[v][o]))
        down = np.maximum(np.maximum.accumulate(eq), 0) - eq
        past = np.flatnonzero(down >= line)
        out["since_28_May_2026"][v] = dict(deepest_fall=round(float(down.max()), 2), on=str(date.fromordinal(int(T.dord[o[down.argmax()]]))), past_the_line=str(date.fromordinal(int(T.dord[o[past[0]]]))) if len(past) else None,
                                           now=round(float(eq[-1]), 2))
    deep = out["since_28_May_2026"][pick]["deepest_fall"]
    down = years(T, R[pick], T.old, len(o))[0].max(1)
    eq = np.cumsum(np.nan_to_num(R[pick][T.old][np.argsort(T.dord[T.old])]))
    out["if_the_backtest_is_true"] = dict(reaches_the_line_in_that_many_trades=round(float((down >= line).mean()), 4), falls_as_deep=round(float((down >= deep).mean()), 4),
                                          deepest_fall_in_the_old_years=round(float((np.maximum(np.maximum.accumulate(eq), 0) - eq).max()), 2))
    out["a_year_at_one_lot"] = {k: dict(average_premiums=round(float(147 * np.nanmean(R[pick][w])), 2), luck=round(float(np.sqrt(147) * np.nanstd(R[pick][w])), 2), sharpe=round(float(np.sqrt(147) * np.nanmean(R[pick][w]) / np.nanstd(R[pick][w])), 2))
                                for k, w in (("old years", T.old), ("fresh", T.fresh), ("live-like", T.live), ("fresh NIFTY", T.set == "F"))}
    S = T.S["NIFTY"]
    q = E.run(S, E.cfg(), days=np.flatnonzero(S.has))
    e, late = q["entry"][q["fail"] == 0], S.days.astype(str)[np.flatnonzero(S.has)][q["fail"] == 0] > "2026-05-27"
    out["premium"] = dict(since_june_2026=round(float(e[late].mean()), 1), over_461_share=dict(all=round(float((e > 461.5).mean()), 3), since_june_2026=round(float((e[late] > 461.5).mean()), 3)))
    with open(dst, "w") as fh:
        json.dump(out, fh, indent=1)
    for k, x in out.items():
        if isinstance(x, dict):
            print("==", k)
            for q, z in x.items():
                print("  ", q, json.dumps(z))
        else:
            print("==", k, json.dumps(x))


if __name__ == "__main__":
    main(*sys.argv[1:3])
