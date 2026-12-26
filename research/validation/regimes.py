"""Section 3 of PLAN.md: market regimes, reverse stress, factors, other markets.   python -I regimes.py <store> <raw> <out.json>

No free source has option prices for every day before December 2020, so 2015-2020 (March 2020 included) uses real NIFTY
minutes with option prices from a formula ("modelled"). Nothing may be tuned on that part. nifty_old.py has real ones near
month-end expiries, 2017-2020; every_day.py compares the two.
"""
from __future__ import annotations

import gzip
import json
import math
import os
import sys
from datetime import date

import duckdb
import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402
import stats as X  # noqa: E402


def daily(folder):
    """Daily candles (newest first, stored as differences) -> {day: (open, high, low, close)}."""
    out = {}
    for f in os.listdir(folder):
        if not f.endswith(".gzip"):
            continue
        b = open(os.path.join(folder, f), "rb").read()
        a = json.loads(gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b)
        c = [np.cumsum(np.r_[v[0], -np.array(v[1:], dtype=np.int64)]) for v in a[:5]]
        for i, t in enumerate(c[0]):
            out[date.fromordinal(719163 + int((t / 1000 + 19800) // 86400)).isoformat()] = tuple(c[j][i] / 100 for j in (1, 2, 3, 4))
    return out


def row(n, u=None):
    d = dict(trades=len(n), pf=round(E.pf(n), 2), win=round(float((n > 0).mean()), 2) if len(n) else 0)
    if u is not None and u.any():
        d["pf_unseen"], d["unseen"] = round(E.pf(n[u]), 2), int(u.sum())
    return d


def regimes(S, t, vix, nday):
    vd = sorted(vix)
    prev = np.array([vix[vd[max(0, np.searchsorted(vd, d) - 1)]][3] for d in t["date"]])
    nd = sorted(nday)
    cl = np.array([nday[d][3] for d in nd])
    i = np.searchsorted(nd, t["date"])
    ma = np.array([cl[max(0, k - 100):k].mean() for k in i])
    up = cl[i - 1] > ma
    op = np.array([S.x[S.d0[d], 0] / 100 for d in t["day"]])
    gap = op / cl[i - 1] - 1
    d, n, u = t["date"], t["net"], t["unseen"]
    grp = {"year": {y: np.char.startswith(d, y) for y in ("2021", "2022", "2023", "2024", "2025", "2026")},
           "VIX the evening before": {"12 or lower": prev <= 12, "12-14": (prev > 12) & (prev <= 14), "14-17": (prev > 14) & (prev <= 17), "17-22": (prev > 17) & (prev <= 22), "over 22": prev > 22},
           "RBI policy rate": {"lowest, 4% (to 3 May 2022)": d < "2022-05-04", "rising to 6.5% (to 7 Feb 2023)": (d >= "2022-05-04") & (d < "2023-02-08"),
                               "held at 6.5% (to 6 Feb 2025)": (d >= "2023-02-08") & (d < "2025-02-07"), "after the first cut (7 Feb 2025 on)": d >= "2025-02-07"},
           "NIFTY against its 100-day average": {"above": up, "below": ~up},
           "side": {"calls": t["side"] > 0, "puts": t["side"] < 0},
           "opening gap": {"down 0.5% or more": gap <= -.005, "small": abs(gap) < .005, "up 0.5% or more": gap >= .005},
           "days to expiry": {str(k): t["dte"] == k for k in range(2, 7)},
           "weekly expiry day": {"Thursday (to Aug 2025)": d < "2025-09-01", "Tuesday (since Sep 2025)": d >= "2025-09-01"},
           "signal time": {"at the first minute, 11:45": S.m[t["i"]] == 704, "11:46 to 12:30": (S.m[t["i"]] > 704) & (S.m[t["i"]] < 750), "after 12:30": S.m[t["i"]] >= 750} if E.TREND else
           {"10:15-10:45": S.m[t["i"]] < 645, "10:45-11:30": (S.m[t["i"]] >= 645) & (S.m[t["i"]] < 690), "after 11:30": S.m[t["i"]] >= 690}}
    out = {g: {k: row(n[w], u[w]) for k, w in v.items() if w.sum()} for g, v in grp.items()}
    bad = [f"{g}: {k}" for g, v in out.items() for k, r in v.items() if r["trades"] >= 60 and r["pf"] < .8]
    r1 = dict(zip(nd[1:], cl[1:] / cl[:-1] - 1))
    falls = sorted((v, k) for k, v in r1.items() if k >= "2020-12-29")[:15]
    at = {x: j for j, x in enumerate(d)}
    ev = {"15 biggest falls since Dec 2020": [dict(day=k, nifty=f"{v:+.1%}", trade=f"{t['ret'][at[k]]:+.0%}" if k in at else "none") for v, k in falls]}
    named = {"2022-02-24": "Ukraine invasion", "2022-05-04": "surprise rate rise", "2022-06-13": "global rate shock", "2023-01-27": "Adani report", "2024-06-04": "election result", "2024-08-05": "yen unwind", "2025-04-07": "US tariffs"}
    ev["named days"] = {f"{k} {v}": (f"{t['ret'][at[k]]:+.0%}" if k in at else "no trade: no contract 2-6 days from expiry") for k, v in named.items()}
    return out, bad, ev, prev


def modelled(S, raw, vix, keep=None, **cfg):
    """NIFTY's real minutes since 2015, the option from Black-Scholes at that morning's India VIX times the ratio the
    traded option had to VIX in 2021-2026. First on 2021-2026, where the real answer is known; then on 2015-2020.
    keep: a list that receives each trade's (day, entry, exit)."""
    iv = X.day_iv(S)
    vd = sorted(vix)
    before = lambda d: vix[vd[max(0, np.searchsorted(vd, d) - 1)]][3] / 100  # noqa: E731
    have = np.flatnonzero(S.has)
    ratio = float(np.median([iv[d] / before(S.days[d]) for d in have]))
    con = duckdb.connect()
    z = con.execute(f"""SELECT strftime(date,'%Y-%m-%d') d,(hour(date)*60+minute(date))::INT m,open o,high h,low l,close c FROM read_csv('{raw}/idx1m/NIFTY 50_minute.csv',
        columns={{'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'}},header=true) WHERE (hour(date)*60+minute(date)) BETWEEN 555 AND 929 ORDER BY date""").fetchnumpy()
    ds = z["d"].astype(str)
    days, d0 = np.unique(ds, return_index=True)
    d0 = np.r_[d0, len(ds)].astype(np.int64)
    x = np.rint(np.stack([z[k] for k in "ohlc"], 1) * 100).astype(np.int32)
    nd = len(days)
    od = np.array([date.fromisoformat(k).toordinal() for k in days])
    lo, hi = np.minimum.reduceat(x[:, 2], d0[:-1]).astype(np.int64), np.maximum.reduceat(x[:, 1], d0[:-1]).astype(np.int64)
    ph, pl = np.full(nd, np.nan), np.full(nd, np.nan)
    ok = np.diff(d0)[:-1] >= 300
    ph[1:][ok], pl[1:][ok] = hi[:-1][ok] / 100, lo[:-1][ok] / 100
    trading = set(od)
    bl = []
    for i, o in enumerate(od):                         # Thursday weeklies throughout; the day before when Thursday is a holiday
        e = o + (3 - date.fromordinal(int(o)).weekday()) % 7
        while e not in trading and e > o:
            e -= 1
        bl.append((i, e, e - o, 0, 0, 0, 0))
    bl = np.array(bl, dtype=np.int64)
    m = z["m"].astype(np.int32)
    b0 = np.arange(nd + 1)
    P, net, ret, when, alt = E.cfg(**cfg), [], [], [], []
    for d in range(1, nd):
        a = (x, m, d0, b0, bl, lo, hi, ph, pl)
        f, e, s = X._noise_day(P, d, *a, 50, 500, before(days[d]) * ratio, False)
        if f == 0:
            net.append(float(E.net(e, s, E.SLIP, 65)))
            ret.append(net[-1] / e / 65)
            when.append(days[d])
            if keep is not None:
                keep.append((str(days[d]), float(e), float(s)))
            # NIFTY was at 8,000-12,000 then: the same trade with today's strike distance (0.4%) and costs in proportion
            k = x[d0[d], 0] / 100 / 24000
            f, e, s = X._noise_day(P, d, *a, 50 * k if k < .8 else 50, 500, before(days[d]) * ratio, False)
            alt.append(float(E.net(e / k, s / k, E.SLIP, 65)) * k if f == 0 else 0.0)
    net, ret, when, alt = np.array(net), np.array(ret), np.array(when), np.array(alt)
    real = E.trades(S)
    span = lambda w, a, b: (w >= a) & (w < b)  # noqa: E731
    out = {"option IV over VIX": round(ratio, 3)}
    for name, a, b in (("check, modelled: 24 May 2021 - 8 Apr 2026", "2021-05-24", "2026-04-09"), ("2015-2018", "2015-01-01", "2019-01-01"), ("2019", "2019-01-01", "2020-01-01"), ("Jan - 19 Feb 2020", "2020-01-01", "2020-02-20"),
                       ("crash: 20 Feb - 31 May 2020", "2020-02-20", "2020-06-01"), ("Jun - Dec 2020", "2020-06-01", "2020-12-29"), ("2015-2020 together", "2015-01-01", "2020-12-29")):
        w = span(when, a, b)
        out[name] = row(net[w]) | dict(mean_pct=round(float(ret[w].mean()) * 100, 1), worst_pct=round(float(ret[w].min()) * 100), pf_scaled_to_todays_index=round(E.pf(alt[w]), 2))
    w = span(real["date"], "2021-05-24", "2026-04-09")
    out["check, real prices: the same days"] = row(real["net"][w]) | dict(mean_pct=round(float(real["ret"][w].mean()) * 100, 1))
    return out


def reverse(S, t, prev):
    """What has to happen for the profit to be gone, or the account to reach its -30% halt (one lot per Rs 1,00,000)."""
    n = t["net"]
    w, lo = n[n > 0], n[n <= 0]
    acc = n / 1e5
    big = np.sort(n)[::-1]
    quiet = prev <= 12
    a, b = n[quiet].mean(), n[~quiet].mean()
    run20 = t["peak"] >= .20
    p20, g, h = run20.mean(), n[run20].mean(), n[~run20].mean()
    out = {"winners smaller by": round(1 - 1 / E.pf(n), 3), "losers larger by": round(E.pf(n) - 1, 3), "win rate falls from, to": [round(float((n > 0).mean()), 3), round(float(-lo.mean() / (w.mean() - lo.mean())), 3)],
           "trades reaching +20% fall from, to": [round(float(p20), 3), round(float(-h / (g - h)), 3)], "best trades missed": [int(np.argmax(n.sum() - np.cumsum(big) < 0)) + 1, len(n)],
           "share of quiet days (VIX 12 or lower) rises from, to": [round(float(quiet.mean()), 3), round(float(b / (b - a)), 3) if a < 0 else None],
           "average losing trade, % of 1 lakh": round(float(lo.mean() / 1e3), 2), "average losers in a row to -30%": math.ceil(.30 / -(lo.mean() / 1e5)),
           "longest losing run seen": int(max(len(r) for r in "".join("L" if v <= 0 else "W" for v in n).split("W"))), "worst trade, % of 1 lakh": round(float(acc.min()) * 100, 1)}
    # a jump and a change of volatility together, before anything can sell: every real trade at its entry
    grid = {}
    for j in (0, -.01, -.02, -.03, -.05, -.10):
        for v in (.5, .75, 1, 1.5):
            loss = []
            for k in range(len(n)):
                sg, e = t["side"][k], t["entry"][k]
                iv = t["iv"][k]
                if not iv > 0:
                    continue
                s = S.x[t["i"][k], 3] / 100
                st = math.floor(s / 50 + .5) * 50 - sg * 100
                T = (t["dte"][k] * 1440 + 930 - S.m[t["i"][k]]) / 525600
                loss.append((E.bs(s * (1 + sg * j), st, T, max(iv * v, .01), sg > 0) - e) * 65 / 1e5)
            grid[f"NIFTY {j:+.0%} against, IV x{v}"] = [round(float(np.median(loss)) * 100, 1), round(float(np.min(loss)) * 100, 1)]
    out["loss before any sale, % of 1 lakh a lot (typical, worst)"] = grid
    return out


def nw(y, Xm, lag=5):
    b = np.linalg.lstsq(Xm, y, rcond=None)[0]
    e = y - Xm @ b
    U = Xm * e[:, None]
    M = U.T @ U
    for k in range(1, lag + 1):
        g = U[k:].T @ U[:-k]
        M += (1 - k / (lag + 1)) * (g + g.T)
    I = np.linalg.inv(Xm.T @ Xm)
    return b, b / np.sqrt(np.diag(I @ M @ I)), 1 - (e @ e) / ((y - y.mean()) ** 2).sum()


def factors(S, B, vix, nday):
    days = np.array([d for d in np.flatnonzero(S.has) if S.d0[d + 1] - S.d0[d] == 375])
    t = E.trades(S)
    y = np.zeros(len(S.days))
    y[t["day"]] = t["net"] / 1e5 * 1e4                 # basis points of Rs 1,00,000 a lot
    nd = sorted(nday)
    cl = np.array([nday[d][3] for d in nd])
    k = np.searchsorted(nd, S.days[days])
    ret = cl[k] / cl[k - 1] - 1
    mom = np.sign(cl[k - 1] / cl[k - 21] - 1) * ret
    vd = sorted(vix)
    at_ = lambda d: vix[vd[min(len(vd), np.searchsorted(vd, d, side="right")) - 1]][3]  # noqa: E731  (the last close known)
    dv = np.array([at_(nd[i]) - at_(nd[i - 1]) for i in k])
    px = lambda d, m, c=3: S.x[S.d0[d] + m - 555, c] / 100  # noqa: E731
    intr = np.array([np.sign(px(d, 614) / px(d, 555, 0) - 1) * (px(d, 909) / px(d, 614) - 1) for d in days])
    strad = np.full(len(days), np.nan)                 # buy the at-the-money call and put at 10:15, sell at 15:09 (real prices)
    for i, d in enumerate(days):
        q = [b for b in S.blocks[S.b0[d]:S.b0[d + 1]] if b[2] >= 2]
        q = q or list(S.blocks[S.b0[d]:S.b0[d + 1]])
        at = round(px(d, 615) / 50) * 50
        c = q[0][5] + 2 * ((at - q[0][3]) // 50)
        a, z = S.p[c:c + 2, 60, 3], S.p[c:c + 2, 354, 3]
        if (a > 0).all() and (z > 0).all():
            strad[i] = (z.sum() - a.sum()) / a.sum()
    bn = {d: j for j, d in enumerate(B.days)}
    bk = np.array([(B.x[B.d0[bn[S.days[d]] + 1] - 1, 3] / B.x[B.d0[bn[S.days[d]]], 0] - 1) - (px(d, 929) / px(d, 555, 0) - 1) if S.days[d] in bn else 0.0 for d in days])
    ok = np.isfinite(strad)
    z = lambda v: (v - v.mean()) / v.std()  # noqa: E731
    Y = y[days][ok]
    out = {"days": int(ok.sum()), "mean_bp_a_day": round(float(Y.mean()), 1)}
    F1 = {"NIFTY return": ret, "size of NIFTY's move": np.abs(ret), "change in VIX": dv, "20-day momentum": mom, "banks against NIFTY": bk}
    F2 = {"NIFTY return": ret, "straddle bought 10:15": strad, "first-hour direction held to 15:09": intr, "20-day momentum": mom, "change in VIX": dv, "banks against NIFTY": bk}
    un = S.unseen[days][ok]
    for name, F, raw in (("as planned (size of move centred)", F1, False), ("factors one could have traded", F2, True)):
        # tradable factors keep their own mean, so what they earned is not counted as skill
        C = np.column_stack([np.ones(ok.sum())] + [((v / np.nanstd(v)) if raw else z(v))[ok] for v in F.values()])
        b, tt, r2 = nw(Y, C)
        out[name] = dict(intercept_bp=round(float(b[0]), 1), t=round(float(tt[0]), 2), r2=round(float(r2), 3), loads={n: [round(float(p), 1), round(float(q), 1)] for n, p, q in zip(F, b[1:], tt[1:])})
        b, tt, _ = nw(Y[un], C[un])
        out[name]["unseen_days"] = dict(intercept_bp=round(float(b[0]), 1), t=round(float(tt[0]), 2))
    s = strad[ok]
    out["the straddle alone"] = dict(mean_pct=round(float(s.mean()) * 100, 2), t=round(float(s.mean() / s.std() * len(s) ** .5), 2), corr=round(float(np.corrcoef(s, Y)[0, 1]), 2))
    return out


def other(folder):
    out = {}
    for sym, cap in (("BANKNIFTY", 1400), ("SENSEX", 2000)):
        B = E.Store(folder, sym)
        for itm in (2, 3):
            slip = E.SLIP * (cap / 600)                # the same share of the premium as Rs 0.30 on NIFTY
            t = E.trades(B, E.cfg(PMAX=cap, ITM=itm), slip=slip)
            C = X.boot_counts(len(t["ret"]), 10000, 10, 4)
            out[f"{sym}, {itm} strikes in the money"] = row(t["net"]) | dict(mean_pct=round(float(t["ret"].mean()) * 100, 2), ci95_pct=[round(float(v) * 100, 1) for v in np.percentile(C @ t["ret"] / len(t["ret"]), [2.5, 97.5])], first=str(t["date"][0]), last=str(t["date"][-1]),
                                                                             pf_by_year={y: round(E.pf(t["net"][np.char.startswith(t["date"], y)]), 2) for y in sorted(set(d[:4] for d in t["date"]))})
    return out


if __name__ == "__main__":
    folder, raw = sys.argv[1], sys.argv[2]
    S_ = E.Store(folder)
    t_ = E.trades(S_)
    vix_, nday_ = daily(raw + "/vix"), daily(raw + "/nday")
    for d_ in range(len(S_.days)):                     # the daily file ends a few days early: the store's own candles fill in
        r_ = S_.x[S_.d0[d_]:S_.d0[d_ + 1]] / 100
        nday_.setdefault(str(S_.days[d_]), (r_[0, 0], r_[:, 1].max(), r_[:, 2].min(), r_[-1, 3]))
    g_, bad_, ev_, prev_ = regimes(S_, t_, vix_, nday_)
    out_ = dict(regimes=g_, under_08=bad_, events=ev_, modelled=modelled(S_, raw, vix_), reverse=reverse(S_, t_, prev_), factors=factors(S_, E.Store(folder, "BANKNIFTY"), vix_, nday_), other=other(folder))
    json.dump(out_, open(sys.argv[3], "w"), indent=1, default=float)
    print(json.dumps(out_, indent=1, default=float))
