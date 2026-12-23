"""v23.2 on data nobody here had used (PLAN.md, "v23.2 on data nobody here has used").

    python -I newdata.py stocks <store of stocks.py> <out folder>
    python -I newdata.py nifty <store of nifty_old.py> <store with the fresh data> <out folder>

Writes every trade to <out folder>/K.csv, N.csv (v23.2's own window), M.csv (every day, monthly options) and U.csv (the 144 NIFTY
trades outside the tuned years) as shares of the premium, and the summaries to K.json and N.json. Marks and settings: PLAN.md."""
import json
import math
import sys

import numpy as np
import pandas as pd
from numba import njit

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402

REAL = dict(START=614, CUT=839)                       # the program's real first candle
AIM, LOW, HIGH = .64, .50, .80                        # delta bought: NIFTY's middle 0.63, 5-95% 0.56-0.74
SPEND = 13_000.0                                      # one average NIFTY lot: only sets the weight of the fixed costs
EXITS = dict(zip(range(8), ["stop -30%", "break-even stop", "trailing stop", "late +40% target", "reverse breakout", "failed breakout", "lost previous day's level", "15:10 close"]))


@njit(cache=True)
def delta(s, k, t, v, call, r=.065):
    d1 = (math.log(s / k) + (r + .5 * v * v) * t) / (v * math.sqrt(t))
    return E.ncdf(d1) if call else E.ncdf(-d1)


@njit(cache=True)
def pick(i, sg, x, m, p, con, c0, c1, dte):
    """The contract to buy at row i for side sg: (index, delta), or -1."""
    s, t, best, at, dl = x[i, 3] / 100.0, (dte * 1440 + 930 - m[i]) / 525600.0, 9.0, -1, math.nan
    for c in range(c0, c1):
        k = con[c, 1]
        q = p[c, m[i] - 555, 3]
        if (con[c, 2] == 0) != (sg > 0) or (s - k) * sg <= 0 or q <= 0:
            continue
        iv = E.implied(q / 100.0, s, k, t, sg > 0)
        if iv != iv:
            continue
        g = delta(s, k, t, iv, sg > 0)
        if LOW <= g <= HIGH and abs(g - AIM) < best:
            best, at, dl = abs(g - AIM), c, g
    return at, dl


@njit(cache=True)
def next_fill(px, xr, c, k, sg, b, x, m, p):
    """A sale the contract did not trade in: its next trade that day, or min(last price, value if exercised)."""
    if p[c, m[xr] - 555, 3] > 0:
        return px, xr
    for g in range(xr + 1, b):
        if p[c, m[g] - 555, 0] > 0:
            return p[c, m[g] - 555, 0] / 100.0, g
    return min(px, max(0.0, (x[b - 1, 3] / 100.0 - k) * sg)), b - 1


@njit(cache=True)
def stocks_run(P, other, late, x, m, d0, p, con, c0, dte, ph, pl, back):
    """One row per stock-day; rows of x and m are absolute. late: buy at the contract's first trade after the signal's minute."""
    out = np.full((len(dte), 13), np.nan)
    for j in range(len(dte)):
        a, b = d0[j] + back, d0[j + 1]
        i, sg, chh, chl = E.signal(P, x, m, a, b)
        out[j, 0] = 1
        if i < 0:
            continue
        if other:
            sg = -sg
        c, dl = pick(i, sg, x, m, p, con, c0[j], c0[j + 1], dte[j])
        out[j, 0], out[j, 7], out[j, 5] = 4, sg, i
        if c < 0:
            continue
        Q = P.copy()
        if late:
            for g in range(i + 1, b):
                if p[c, m[g] - 555, 0] > 0:
                    Q[21] = g - i
                    break
        r = E.trade(Q, i, b, sg, c, con[c, 1], dte[j], chh, chl, ph[j] if sg > 0 else pl[j], x, m, p)
        out[j, 0] = r[0]
        if r[0] == 0:
            px, xr = next_fill(r[2], r[5], c, con[c, 1], sg, b, x, m, p)
            out[j, 1:] = [r[1], px, r[3], r[4], r[4], xr, sg, c, r[8], r[10], dl, r[2]]
    return out


def share(e, x, side_cost, spend=SPEND):
    """Net result over the premium paid, side_cost of the price lost on each side, charges on `spend` rupees of premium."""
    e, x = np.asarray(e, float), np.asarray(x, float)
    q = spend / e
    b, s = e * (1 + side_cost) * q, x * (1 - side_cost) * q
    ex, sb = (b + s) * .0003503, (b + s) * 1e-6
    return (s - b - (40 + ex + sb + b * .00003 + s * E.STT + .18 * (40 + ex + sb))) / spend


def chance(v, block, n=20_000, seed=7):
    """Whole blocks resampled: (chance the mean is above 0, its 95% range)."""
    _, k = np.unique(block, return_inverse=True)
    s, c = np.bincount(k, v), np.bincount(k)
    g = np.random.default_rng(seed).integers(0, len(s), (n, len(s)))
    z = s[g].sum(1) / c[g].sum(1)
    return float((z > 0).mean()), [float(q) for q in np.percentile(z, [2.5, 97.5])]


def grade(p):
    return "95% or more" if p >= .95 else "80% to 95%" if p >= .80 else "50% to 80%" if p >= .5 else "under 50%"


def row(v, block=None):
    v = np.asarray(v, float)
    c = np.concatenate([[0], np.cumsum(v)])
    r = dict(trades=len(v), won=int((v > 0).sum()), win_rate=round(100 * float((v > 0).mean()), 1), average_pct=round(100 * float(v.mean()), 2), middle_pct=round(100 * float(np.median(v)), 1),
             average_win_pct=round(100 * float(v[v > 0].mean()), 1) if (v > 0).any() else None, average_loss_pct=round(100 * float(v[v <= 0].mean()), 1) if (v <= 0).any() else None,
             pf=round(E.pf(v), 2), best_pct=round(100 * float(v.max())), worst_pct=round(100 * float(v.min())), total_premiums=round(float(v.sum()), 1), deepest_fall_premiums=round(float((np.maximum.accumulate(c) - c).max()), 1))
    if block is not None:
        p, z = chance(v, block)
        r.update(chance_it_makes_money=round(p, 3), range_pct=[round(100 * q, 2) for q in z], mark=grade(p))
    return r


def stocks(folder, dst):
    z = np.load(f"{folder}/STOCKS.npz")
    p = np.load(f"{folder}/STOCKS_p.npy")
    a = (z["x"], z["m"], z["d0"], p, z["con"], z["c0"], z["dte"], z["ph"], z["pl"], int(z["back"]))
    P = E.cfg(PMAX=1e9, **REAL)
    o = stocks_run(P, False, False, *a)
    ok = o[:, 0] == 0
    m = z["m"]
    t = pd.DataFrame(dict(date=z["d"], stock=z["s"], expiry=z["e"], dte=z["dte"])).loc[ok].reset_index(drop=True)
    q = o[ok]
    con = z["con"][q[:, 8].astype(int)]
    t["side"], t["strike"], t["price"] = np.where(q[:, 7] > 0, "call", "put"), con[:, 1], z["x"][q[:, 5].astype(int), 3] / 100
    clock = lambda v: [f"{int(u) // 60:02d}:{int(u) % 60:02d}" for u in v]  # noqa: E731
    mi, mx = m[q[:, 5].astype(int)] + 1, m[q[:, 6].astype(int)] + 1
    t["bought_at"], t["entry"], t["sold_at"], t["exit"], t["exit_reason"] = clock(mi), q[:, 1], clock(mx), q[:, 2].round(2), [EXITS[int(k)] for k in q[:, 3]]
    t["minutes_held"], t["best_gain"], t["iv"], t["delta"] = mx - mi, q[:, 9].round(4), q[:, 10].round(4), q[:, 11].round(3)
    for name, s in (("net", .005), ("net_harsh", .014), ("net_no_slippage", 0.0)):
        t[name] = share(t.entry, t.exit, s)
    late = stocks_run(P, False, True, *a)
    t["net_late"] = share(late[ok, 1], late[ok, 2], .005) * np.where(late[ok, 0] == 0, 1, np.nan)
    f = stocks_run(P, True, False, *a)[ok]
    t["net_other_side"] = np.where(f[:, 0] == 0, share(np.where(f[:, 0] == 0, f[:, 1], 1), np.where(f[:, 0] == 0, f[:, 2], 1), .005), np.nan)
    t = t.sort_values(["date", "bought_at", "stock"]).reset_index(drop=True)
    t.to_csv(f"{dst}/K.csv", index=False)
    last = sorted(set(z["e"]))[-24:]
    two = t.expiry.isin(last).values
    out = dict(stocks=int(t.stock.nunique()), expiries=int(len(set(z["e"]))), stock_days=int(len(z["s"])), signals=int((o[:, 5] == o[:, 5]).sum()), days=int(t.date.nunique()), first=t.date.min(), last=t.date.max(), two_years_from=last[0])
    for w, k in ((np.ones(len(t), bool), "5 years"), (two, "2 years")):
        s = t[w]
        out[k] = dict(base=row(s.net, s.expiry), harsh=row(s.net_harsh, s.expiry), no_slippage=row(s.net_no_slippage, s.expiry), next_trade_after_the_minute=row(s.net_late.dropna(), s.expiry[s.net_late.notna()]))
        h = s[s.net_other_side.notna()]
        g = np.random.default_rng(5).random((10_000, len(h))) < .5
        flips = np.where(g, h.net.values, h.net_other_side.values).mean(1)
        out[k]["direction"] = dict(trades=len(h), side_it_picks_pct=round(100 * h.net.mean(), 2), other_side_pct=round(100 * h.net_other_side.mean(), 2), chance_it_helps=round(chance((h.net - h.net_other_side).values, h.expiry)[0], 3), coin_flips_that_beat_it=round(float((flips > h.net.mean()).mean()), 3))
    with open(f"{dst}/K.json", "w") as fh:
        json.dump(out, fh, indent=1)
    print(json.dumps({k: v for k, v in out.items() if not isinstance(v, dict)}))
    for k in ("5 years", "2 years"):
        for n, r in out[k].items():
            print(k, "|", n, "|", json.dumps(r))


def gap(C, U):
    """The buy/sell gap in rupees: Roll's measure on the option's minute moves less its share of the index's."""
    a, u = np.diff(C), np.diff(U)
    if len(a) < 30 or u.std() == 0:
        return np.nan
    e = a - (a @ u) / (u @ u) * u
    c = np.mean(e[1:] * e[:-1])
    return 2 * math.sqrt(-c) if c < 0 else 0.0


def nifty_trades(S, days, **kw):
    """Every trade of v23.2's rules on a NIFTY store, with the columns of K.csv."""
    P = E.cfg(**{**REAL, **kw})
    r = E.run(S, P, days=days)
    ok = np.flatnonzero(r["fail"] == 0)
    b = S.blocks[np.argsort(S.blocks[:, 5])]
    q = b[np.searchsorted(b[:, 5], r["c"][ok], side="right") - 1]
    i, x, c, sg = r["i"][ok], r["xi"][ok].copy(), r["c"][ok], r["side"][ok]
    k, px, moved = q[:, 3] + (c - q[:, 5]) // 2 * S.step, r["exit"][ok].copy(), 0
    for n in range(len(ok)):                             # a sale in a minute without a trade
        v, w = next_fill(px[n], x[n], c[n], float(k[n]), sg[n], S.d0[r["day"][ok[n]] + 1], S.x, S.m, S.p)
        moved += v != px[n]
        px[n], x[n] = v, w
    spot, t = S.x[i, 3] / 100, (r["dte"][ok] * 1440 + 930 - S.m[i]) / 525600
    clock = lambda v: [f"{int(u) // 60:02d}:{int(u) % 60:02d}" for u in v]  # noqa: E731
    d = r["day"][ok]
    g = []
    for n in range(len(ok)):
        a, e = S.d0[d[n]], S.d0[d[n] + 1]
        C = S.p[c[n], S.m[a:e] - 555, 3]
        g.append(gap(C[C > 0] / 100, S.x[a:e, 3][C > 0] / 100))
    y = pd.DataFrame(dict(date=S.days[d], dte=r["dte"][ok], expiry=[pd.Timestamp.fromordinal(int(u)).strftime("%Y-%m-%d") for u in q[:, 1]], side=np.where(sg > 0, "call", "put"), strike=k, price=spot, bought_at=clock(S.m[i] + 1),
                          entry=r["entry"][ok], sold_at=clock(S.m[x] + 1), exit=px.round(2), exit_reason=[EXITS[int(u)] for u in r["why"][ok]], minutes_held=S.m[x] - S.m[i], best_gain=r["peak"][ok].round(4), iv=r["iv"][ok].round(4),
                          delta=[round(delta(a, float(h), u, v, z > 0), 3) if v == v else np.nan for a, h, u, v, z in zip(spot, k, t, r["iv"][ok], sg)], gap=g))
    prem = y.entry * S.lot
    half = y.groupby(y.date.str[:4]).gap.transform("median") / 2
    for name, slip in (("net", .30), ("net_no_slippage", 0.0), ("net_harsh", half.values)):
        y[name] = E.net(y.entry, y.exit, slip, S.lot) / prem
    late = E.run(S, E.cfg(**{**REAL, **kw, "DIN": 1}), days=days)
    y["net_late"] = np.where(late["fail"][ok] == 0, E.net(late["entry"][ok], late["exit"][ok], .30, S.lot) / np.where(late["entry"][ok] > 0, late["entry"][ok] * S.lot, 1), np.nan)
    o = E.run(S, P, days=days, fi=np.where(r["fail"] == 0, r["i"], 0), fs=-r["side"])
    y["net_other_side"] = np.where(o["fail"][ok] == 0, E.net(o["entry"][ok], o["exit"][ok], .30, S.lot) / np.where(o["entry"][ok] > 0, o["entry"][ok] * S.lot, 1), np.nan)
    print(len(y), "trades", y.date.iloc[0], y.date.iloc[-1], "sales moved to the next trade:", moved, "| gap by year, Rs:", y.groupby(y.date.str[:4]).gap.median().round(2).to_dict(), "| failures", dict(zip(*[q.tolist() for q in np.unique(r["fail"], return_counts=True)])))
    return y


def summary(s):
    week = (pd.to_datetime(s.date) - pd.Timestamp("1970-01-05")).dt.days.values // 7
    out = dict(base=row(s.net, week), harsh=row(s.net_harsh, week), no_slippage=row(s.net_no_slippage, week), one_minute_late=row(s.net_late.dropna(), week[s.net_late.notna()]))
    h = s[s.net_other_side.notna()]
    flips = np.where(np.random.default_rng(5).random((10_000, len(h))) < .5, h.net.values, h.net_other_side.values).mean(1)
    out["direction"] = dict(trades=len(h), side_it_picks_pct=round(100 * h.net.mean(), 2), other_side_pct=round(100 * h.net_other_side.mean(), 2), chance_it_helps=round(chance((h.net - h.net_other_side).values, week[s.net_other_side.notna()])[0], 3), coin_flips_that_beat_it=round(float((flips > h.net.mean()).mean()), 3))
    return out


def nearest(new):
    """The 775 trades nearest to the live one, from the program's real first candle: (net as a share of the premium, week)."""
    import decide as D
    T = D.Trades(new)
    w, block = [], []
    for g, (m, window, days, _) in enumerate(T.legs):
        r = E.run(T.S[m], E.cfg(**{**D.V.RULES["v20-v23.2"], "PMAX": D.CAP[m], "DMIN": 2, "DMAX": 6, **window, **REAL}), days=days)
        v, ok = np.full(len(days), np.nan), r["fail"] == 0
        v[ok] = E.net(r["entry"][ok], r["exit"][ok], D.SLIP[m], T.S[m].lot) / (r["entry"][ok] * T.S[m].lot)
        w.append(v)
        block.append(g * 1_000_000 + (T.S[m].dord[days] - 1) // 7)
    w, block = np.concatenate(w), np.concatenate(block)
    j = T.live & ~np.isnan(w)
    return w[j], block[j]


def nifty(old, new, dst):
    S, Z = E.Store(old), E.Store(new)
    days = np.flatnonzero(S.has & (S.days < Z.days[Z.has][0]))     # the last three days of 2020 are in the store used before
    np.savetxt(f"{dst}/sessions.txt", np.union1d(S.days, Z.days), fmt="%s")          # every session, for the program's own halts in detail.py
    N, M = nifty_trades(S, days), nifty_trades(S, days, DMAX=45)
    U = nifty_trades(Z, np.flatnonzero(Z.has & Z.unseen))
    out = {}
    for name, t in (("N", N), ("M", M), ("U", U)):
        t.to_csv(f"{dst}/{name}.csv", index=False)
    for name, t in (("v23.2's own window", N), ("every day, monthly options", M)):
        out[name] = {"2 years, 2019-2020": summary(t[t.date >= "2019"]), "4 years, 2017-2020": summary(t), "5 years, with the 144 already tested": summary(pd.concat([t, U], ignore_index=True))}
    out["the 144 already tested"] = summary(U)
    w, block = nearest(new)
    p, z = chance(np.concatenate([w, N.net]), np.concatenate([block, 9_000_000 + (pd.to_datetime(N.date) - pd.Timestamp("1970-01-05")).dt.days.values // 7]))
    q, y = chance(w, block)
    out["with the 775 nearest to the live trade"] = dict(trades=len(w) + len(N), average_pct=round(100 * float(np.concatenate([w, N.net]).mean()), 2), chance_it_makes_money=round(p, 3), range_pct=[round(100 * a, 2) for a in z], the_775_alone=dict(trades=len(w), average_pct=round(100 * float(w.mean()), 2), chance_it_makes_money=round(q, 3)))
    # the archive has month-end expiries only: does v23.2 do better in those weeks where both kinds exist?
    A = nifty_trades(Z, np.flatnonzero(Z.has))
    e = A.expiry.str[:7]
    A["month_end"] = A.expiry == A.expiry.groupby(e).transform("max")
    A["unseen"] = A.date.map(dict(zip(Z.days.tolist(), Z.unseen.tolist())))
    week = lambda t: (pd.to_datetime(t.date) - pd.Timestamp("1970-01-05")).dt.days.values // 7  # noqa: E731
    out["month-end expiries against the others, 2021-2026"] = {f"{a} | {b}": row(t.net, week(t)) for a, u in (("tuned years", False), ("the 144", True)) for b, m in (("month-end", True), ("other weeks", False)) for t in [A[(A.unseen == u) & (A.month_end == m)]]}
    out["v23.2's own window"]["chance, whole expiries resampled"] = {k: round(chance(t.net, t.expiry)[0], 3) for k, t in (("4 years", N), ("2 years", N[N.date >= "2019"]))}
    with open(f"{dst}/N.json", "w") as fh:
        json.dump(out, fh, indent=1)
    for a, b in out.items():
        for c, d in b.items():
            if isinstance(d, dict) and "base" in d:
                for n, v in d.items():
                    print(a, "|", c, "|", n, "|", json.dumps(v))
            else:
                print(a, "|", c, "|", json.dumps(d))


if __name__ == "__main__":
    {"stocks": stocks, "nifty": nifty}[sys.argv[1]](*sys.argv[2:])
