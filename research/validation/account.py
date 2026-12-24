"""A whole account under the program's own size and halts, for two versions' exits.   python -I account.py <store with the fresh data> <out.json>

PLAN.md, "v18's exits inside v23.2". Sizes, limits and halts are v23.2's (v21's): one lot per Rs 1,00,000, at most half the balance in a
trade, the rupee cap per trade, the weekly limit, a session out after 4 losses in a row, no entries from 30% below the peak on. A limit
only stops new entries. The peak moves on closed trades here; the program's own also counts an open trade's gain, so its halt can come a
little earlier: armed.py runs the program itself. Results are shares of the starting balance."""
import json
import sys

import numpy as np
from numba import njit, prange

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import decide as D  # noqa: E402
import engine as E  # noqa: E402

PAIR = ["v18", "v20-v23.2"]
LOT, BALANCES, REAL = 65, (200_000.0, 155_000.0), dict(START=614, CUT=839)


@njit(cache=True)
def lots(eq, prem):
    if eq <= 0 or prem <= 0:
        return 0
    ladder = max(1, int(eq // 100_000))
    risk, cost = max(9_000.0, 6_000.0 * ladder), prem * LOT
    if cost > eq * .6 or cost * .3 > risk:
        return 0
    return max(0, min(int(eq * .5 // cost), int(eq * .6 // cost), int(risk // (cost * .3)), 10, ladder))


@njit(cache=True)
def rupees(e, x, slip, q):
    """engine.net for one trade of q units."""
    b, s = (e + slip) * q, (x - slip) * q
    ex, sb = (b + s) * .0003503, (b + s) * 1e-6
    return s - b - (40 + ex + sb + b * .00003 + s * .0015 + .18 * (40 + ex + sb))


@njit(cache=True)
def walk(e, x, week, session, start, halts, eqs):
    """Trades in order. -> (closing balance, deepest fall from the peak, trade at which the -30% halt came or -1, taken, sat out, weeks stopped)"""
    eq = peak = start
    fall, halt, taken, sat, stopped = 0.0, -1, 0, 0, 0
    wk, wsum, streak, out_on, told = -1, 0.0, 0, -1, False
    for i in range(len(e)):
        if week[i] != wk:
            wk, wsum, told = week[i], 0.0, False
        eqs[i] = eq
        if halts and halt >= 0:
            continue
        if halts and out_on >= 0:
            miss = session[i] == out_on
            out_on, streak = -1, 0
            if miss:
                sat += 1
                continue
        if halts and wsum <= -25_000:
            stopped += not told
            told = True
            continue
        n = lots(eq, e[i])
        if n < 1:
            continue
        r = rupees(e[i], x[i], .30, n * LOT)
        eq += r
        wsum += r
        taken += 1
        streak = streak + 1 if r < 0 else 0
        if streak >= 4:
            out_on = session[i] + 1
        peak = max(peak, eq)
        fall = max(fall, 1 - eq / peak)
        eqs[i] = eq
        if halt < 0 and eq <= .7 * peak:
            halt = i
    return eq, fall, halt, taken, sat, stopped


@njit(cache=True, parallel=True)
def years(first, count, e, x, sess, last_sess, draw, trades, start, halts):
    """Accounts over years of weeks drawn from the list; sess is the session within its week, last_sess the week's number of sessions."""
    out = np.zeros((len(draw), 3))
    for r in prange(len(draw)):
        ee, xx, wk, ss = np.zeros(trades), np.zeros(trades), np.zeros(trades, np.int64), np.zeros(trades, np.int64)
        n, base = 0, 0
        for w, b in enumerate(draw[r]):
            for j in range(first[b], first[b] + count[b]):
                if n == trades:
                    break
                ee[n], xx[n], wk[n], ss[n] = e[j], x[j], w, base + sess[j]
                n += 1
            base += last_sess[b]
            if n == trades:
                break
        q = walk(ee, xx, wk, ss, start, halts, np.zeros(trades))
        out[r, 0], out[r, 1], out[r, 2] = q[0] / start - 1, q[1], q[2] >= 0
    return out


def main(folder, dst):
    T = D.Trades(folder)
    S = T.S["NIFTY"]
    out = dict(balances=list(BALANCES))
    # every trade's prices, both versions, at the program's real first candle and the backtest's
    px = {}
    for when, kw in (("10:14", REAL), ("10:15", {})):
        for v in PAIR:
            en, ex, sess, wk, ln = [], [], [], [], []
            for m, window, days, _ in T.legs:
                Z = T.S[m]
                r = E.run(Z, E.cfg(**{**D.V.RULES[v], "PMAX": D.CAP[m], "DMIN": 2, "DMAX": 6, **window, **kw}), days=days)
                ok = r["fail"] == 0
                e, w = r["entry"].copy(), np.full(len(days), np.nan)
                w[ok] = E.net(r["entry"][ok], r["exit"][ok], D.SLIP[m], Z.lot) / (r["entry"][ok] * Z.lot)
                x = r["exit"].copy()
                if m != "NIFTY":                                   # another market's trade: its result on a NIFTY contract of today's average price
                    e = np.full(len(days), 200.0)
                    k = 65 * 200.0
                    lo, hi = np.zeros(len(days)), np.full(len(days), 5000.0)
                    for _i in range(60):
                        mid = (lo + hi) / 2
                        up = np.array([rupees(200.0, q, .30, 65) for q in mid]) < np.nan_to_num(w) * k
                        lo, hi = np.where(up, mid, lo), np.where(up, hi, mid)
                    x = hi
                e[~ok], x[~ok] = np.nan, np.nan
                week = (Z.dord - 1) // 7
                en.append(e)
                ex.append(x)
                wk.append(week[days])
                sess.append(np.array([d - np.searchsorted(week, week[d]) for d in days]))
                ln.append(np.array([np.searchsorted(week, week[d], "right") - np.searchsorted(week, week[d]) for d in days]))
            px[when, v] = [np.concatenate(q) for q in (en, ex, wk, sess, ln)]
    leg = np.concatenate([np.full(len(g[2]), i) for i, g in enumerate(T.legs)])
    allday = np.concatenate([g[2] for g in T.legs])
    nifty = (T.set == "old") | (T.set == "F")
    spans = {"unseen months, 28 May - 22 December 2026": nifty & (T.dord > E.LAST_TUNED), "unseen months, January - May 2021": nifty & (T.dord < E.FIRST_TUNED), "old years": T.old, "the whole record": nifty}
    out["path"] = {}
    for when in ("10:14", "10:15"):
        for k, w in spans.items():
            for v in PAIR:
                e, x, week, _, _ = px[when, v]
                i = np.flatnonzero(w & ~np.isnan(e))
                i = i[np.argsort(allday[i])]
                for b in BALANCES:
                    row = {}
                    for name, h in (("halts on", True), ("halts off", False)):
                        eqs = np.zeros(len(i))
                        q = walk(e[i], x[i], week[i], allday[i], b, h, eqs)
                        row[name] = dict(end=round(q[0] / b - 1, 3), deepest_fall=round(q[1], 3), halted_on=str(S.days[allday[i[q[2]]]]) if q[2] >= 0 else None, trades=q[3], of=len(i), sat_out=q[4], weeks_stopped=q[5])
                    out["path"][f"{when} | {k} | {v} | {int(b)}"] = row
    # years drawn from each kind of trade, the same draws for both versions
    out["year"] = {}
    g = np.random.default_rng(18)
    for when in ("10:14", "10:15"):
        for k, w in (("775 nearest to the live trade", T.live), ("fresh NIFTY days", T.set == "F"), ("old years", T.old)):
            good = w & ~np.isnan(px[when, PAIR[0]][0]) & ~np.isnan(px[when, PAIR[1]][0])
            i = np.flatnonzero(good)
            i = i[np.lexsort((allday[i], leg[i]))]
            block = leg[i] * 1_000_000 + px[when, PAIR[0]][2][i]
            _, first, count = np.unique(block, return_index=True, return_counts=True)
            draw = g.integers(0, len(first), (20_000, int(147 / count.mean() * 1.6) + 10))
            for b in BALANCES:
                z = {}
                for v in PAIR:
                    e, x, _, ses, ln = px[when, v]
                    z[v] = years(first, count, e[i], x[i], ses[i], ln[i][first], draw, 147, b, True)
                    off = years(first, count, e[i], x[i], ses[i], ln[i][first], draw, 147, b, False)
                    out["year"][f"{when} | {k} | {v} | {int(b)}"] = dict(in_profit=round(float((z[v][:, 0] > 0).mean()), 3), halted=round(float(z[v][:, 2].mean()), 3), middle=round(float(np.median(z[v][:, 0])), 3),
                                                                         average=round(float(z[v][:, 0].mean()), 3), worst_5pct=round(float(np.quantile(z[v][:, 0], .05)), 3), in_profit_without_the_halts=round(float((off[:, 0] > 0).mean()), 3), trades=len(i))
                out["year"][f"{when} | {k} | {PAIR[0]} ends ahead | {int(b)}"] = round(float((z[PAIR[0]][:, 0] > z[PAIR[1]][:, 0]).mean()), 3)
    p, y = out["path"], out["year"]
    out["marks"] = {f"unseen months from {int(b)}: never at the halt": p[f"10:14 | unseen months, 28 May - 22 December 2026 | v18 | {int(b)}"]["halts on"]["halted_on"] is None for b in BALANCES}
    out["marks"].update({f"a year from {int(b)}: in profit more often than not": y[f"10:14 | 775 nearest to the live trade | v18 | {int(b)}"]["in_profit"] > .5 for b in BALANCES})
    out["ANSWER"] = "one lot at most" if all(out["marks"].values()) else "no real money"
    with open(dst, "w") as fh:
        json.dump(out, fh, indent=1)
    for k in ("path", "year", "marks"):
        print("==", k)
        for a, b in out[k].items():
            print("  ", a, json.dumps(b))
    print("==", out["ANSWER"])


if __name__ == "__main__":
    main(*sys.argv[1:3])
