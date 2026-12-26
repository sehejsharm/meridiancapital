"""Section 2 of PLAN.md: does the profit survive real trading?   python -I execution.py <store> <quotes dir> <raw dir> <out.json>"""
from __future__ import annotations

import glob
import json
import math
import os
import sys

import duckdb
import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402


def line(n, base):
    return dict(profit=round(float(n.sum() / base), 3), pf=round(E.pf(n), 3))


def impact(S, t):
    """Square-root law on each leg: Y x (the option's own daily volatility in rupees) x sqrt(units / its day volume)."""
    pr, vol = S.p[t["c"]], np.asarray(S.v[t["c"]])
    V = vol.sum(1).astype(float)
    sd = np.empty(len(V))
    for i, p in enumerate(pr):
        c = p[p[:, 3] >= 0, 3] / 100
        sd[i] = np.diff(c).std() * math.sqrt(375)
    m_in = S.m[t["i"]] - 555
    v5 = np.array([vol[i, max(0, m - 4):m + 1].sum() / 5 for i, m in enumerate(m_in)])
    out = {"median_day_volume_lots": round(float(np.median(V)) / S.lot), "median_minute_volume_lots": round(float(np.median(v5)) / S.lot), "p5_minute_volume_lots": round(float(np.percentile(v5, 5)) / S.lot)}
    base = t["net"].sum()
    for Y in (0.5, 1.0, 2.0):
        rows, ceil = {}, None
        for L in (1, 2, 5, 10, 20, 27, 50, 100, 200, 500, 1000, 2000, 5000):
            q = L * S.lot
            I = Y * sd * np.sqrt(q / np.maximum(V, q))
            n = (E.net(t["entry"], t["exit"], E.SLIP + I, q)) / L
            rows[L] = dict(per_lot=round(float(n.sum() / base), 3), pf=round(E.pf(n), 3), pf_unseen=round(E.pf(n[t["unseen"]]), 3), impact_rs=round(float(np.median(I)), 2),
                           share_of_minute=round(float(np.median(q / np.maximum(v5, 1))), 3), total=round(float(n.sum() * L / base), 1))
        best = max(rows, key=lambda k: rows[k]["total"])
        ceil = next((k for k in rows if rows[k]["pf"] <= 1), None)
        out[f"Y={Y}"] = dict(rows=rows, most_total_profit_at_lots=best, loses_at_lots=ceil)
    return out


def slippage(S, t):
    base = t["net"].sum()
    out = {}
    for s in (0, .3, .5, 1, 1.5, 2, 3, 4, 5):
        out[str(s)] = line(E.net(t["entry"], t["exit"], s, S.lot), base) | {"pf_unseen": round(E.pf(E.net(t["entry"], t["exit"], s, S.lot)[t["unseen"]]), 3)}
    lo, hi = 0.0, 20.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if E.net(t["entry"], t["exit"], mid, S.lot).sum() > 0 else (lo, mid)
    out["break_even_rs_a_side"] = round(lo, 2)
    return out


def delay(S, t):
    base = t["net"].sum()
    out = {}
    for name, key in (("buy", "DIN"), ("sale", "DOUT")):
        for d in (1, 2, 3, 6, 11, 16) if key == "DIN" else (1, 2, 3, 5, 10, 15):
            x = E.trades(S, E.cfg(**{key: d}))
            lab = {1: "at the next minute's open (0-1 s)"}.get(d, f"{d - 1} min late") if key == "DIN" else f"{d} min late (last price of that minute)"
            out[f"{name} {lab}"] = line(x["net"], base) | {"trades": len(x["net"]), "pf_unseen": round(E.pf(x["net"][x["unseen"]]), 3)}
    x = E.trades(S, E.cfg(DIN=2, DOUT=1))
    out["both 1 min late"] = line(x["net"], base)
    for w in (0, 1, 3, 10):
        x = E.trades(S, E.cfg(WORST=w))
        out[f"stops at the worst price of their minute and the next {w}"] = line(x["net"], base)
    return out


def five_sec(S, t, raw):
    """The rules replayed on 5-second bars (trades from 23 Sep 2026): the seconds after a signal, and the whole trade."""
    con = duckdb.connect()
    rows, drift, late = [], [], []
    from datetime import date
    mon, full = {10: "O", 11: "N", 12: "D"}, {9: "SEP", 10: "OCT", 11: "NOV", 12: "DEC"}
    for j in np.flatnonzero(t["date"] >= "2026-09-23"):
        c, sg = t["c"][j], t["side"][j]
        b = next(q for q in S.blocks if q[0] == t["day"][j] and q[5] <= c < q[5] + 2 * q[4])
        k, e = b[3] + (c - b[5]) // 2 * S.step, date.fromordinal(int(b[1]))
        r = "CE" if sg > 0 else "PE"
        f = [x for n in (f"NIFTY26{mon.get(e.month)}{e.day:02d}{k}{r}_5S_", f"NIFTY26{full[e.month]}{k}{r}_5S_") for x in glob.glob(f"{raw}/deep5s/**/{n}*", recursive=True)]
        if not f:
            continue
        day0 = (int(S.dord[t["day"][j]]) - date(1970, 1, 1).toordinal()) * 86400
        z = con.execute(f"SELECT time-{day0},open,high,low,close,volume FROM '{f[0]}' WHERE time BETWEEN {day0 + 33300} AND {day0 + 55800} ORDER BY time").fetchnumpy()
        tm = z[list(z)[0]].astype(int)
        if not len(tm):
            continue
        m = S.m[t["i"][j]]
        s0 = (m + 1) * 60                             # the signal minute has closed
        a = np.searchsorted(tm, s0)
        if a == 0 or a >= len(tm) - 60:
            continue
        at = lambda s: z["open"][min(len(tm) - 1, np.searchsorted(tm, s))]  # noqa: B023,E731
        e0 = t["entry"][j]
        drift.append([at(s0 + d) / e0 - 1 for d in (0, 5, 10, 15, 30, 60, 120, 300)])
        # replay
        iv = t["iv"][j] if np.isfinite(t["iv"][j]) else .15
        i = t["i"][j]
        ch = S.x[i - 90:i, 3] / 100
        hi, lo, spot = ch.max(), ch.min(), S.x[i, 3] / 100
        top, low = (min(hi, spot), max(lo, spot)) if E.TREND else (hi, lo)      # what the failed-breakout exit measures from
        lv = S.ph[t["day"][j]] if sg > 0 else S.pl[t["day"][j]]
        ok = np.isfinite(lv) and ((lo < lv < spot) if sg > 0 else (spot < lv < hi))
        buf = .2 * iv * spot * math.sqrt(60 / 375 / 252)
        peak, res, last_min = e0, None, m
        for q in range(a, len(tm)):
            mm = tm[q] // 60
            if mm > last_min and mm - 1 > m and mm - 1 < 909:          # a minute of NIFTY has closed: the three index exits
                w = i + (mm - 1 - m)
                s, held = S.x[w, 3] / 100, mm - 1 - m
                why = None
                if (s <= lo) if sg > 0 else (s >= hi):
                    why = "REVBRK"
                elif ((1 - s / top) if sg > 0 else (s / low - 1)) >= iv / math.sqrt(94500) * math.sqrt(max(1, held)):
                    why = "SIGBRK"
                elif ok and held >= 5 and sg * (s - (lv + sg * buf)) <= 0:
                    why = "PDH"
                if why:
                    res = (z["open"][q], why, mm)
                    break
            last_min = mm
            if mm > 909:
                res = (z["close"][q - 1], "EOD", 909)
                break
            held, pg, sl = mm - m, peak / e0 - 1, -.30
            if pg >= .20:
                w = .275 - .075 * min(1, held / 180)
                sl = max(sl, 0, pg - w, pg - min(.10, w) if pg >= .90 else -9)
            lvl = e0 * (1 + sl)
            if z["low"][q] <= lvl:
                res = (min(lvl, z["open"][q]), "STOP" if sl < 0 else "BE" if sl == 0 else "TRAIL", mm)
                break
            if held >= 180 and z["high"][q] >= e0 * 1.4:
                res = (max(e0 * 1.4, z["open"][q]), "LATE_TP", mm)
                break
            peak = max(peak, z["high"][q])
        if res is None:
            continue
        w1 = E.WHY[t["why"][j]]
        rows.append((str(t["date"][j]), w1, res[1], round(float(res[0] - t["exit"][j]), 2), int(res[2] - S.m[t["xi"][j]])))
        late.append([z["open"][min(len(tm) - 1, q + n)] / res[0] - 1 for n in (1, 2, 3, 6, 12)])
    D, X = np.array(drift) * 100, np.array([r[3] for r in rows])
    return dict(trades=len(rows), same_reason=round(float(np.mean([r[1] == r[2] for r in rows])), 3), mean_diff_rs=round(float(X.mean()), 2), median_abs_diff_rs=round(float(np.median(np.abs(X))), 2), worst_diff_rs=[float(X.min()), float(X.max())],
                differ=[r for r in rows if r[1] != r[2] or abs(r[3]) > 5],
                buy_price_drift_pct={f"{d}s": [round(float(v), 2), round(float(w), 2)] for d, v, w in zip((0, 5, 10, 15, 30, 60, 120, 300), D.mean(0), D.std(0) / len(D) ** .5)},
                sale_price_drift_pct={f"{d}s": round(float(v) * 100, 2) for d, v in zip((5, 10, 15, 30, 60), np.array(late).mean(0))})


def book(S, t, qdir):
    """Recorded best bid and ask for the contract the program would buy (two strikes in the money, 2-6 days left)."""
    sp, aq, bq, fills, sig = [], [], [], {"touch": [], "through": []}, []
    after = {"filled": [], "missed": []}
    n_sess = 0
    for f in sorted(glob.glob(qdir + "/*.npz")):
        d = os.path.basename(f)[:10]
        z = np.load(f)
        T, Q = z["t"], z["q"]
        di = np.flatnonzero(S.days == d)
        if not len(di) or len(T) < 1000:
            continue
        tr = np.flatnonzero(t["date"] == d)
        bl = [b for b in S.blocks[S.b0[di[0]]:S.b0[di[0] + 1]] if 2 <= b[2] <= 6]
        if not bl or not len(tr):
            continue
        b = bl[0]
        key = {}
        ix = Q[:, 0].astype(int) * 1000 + ((Q[:, 1] - 20000) // 50).astype(int) * 2 + Q[:, 2].astype(int)
        for a, g in zip(ix, range(len(ix))):
            key[a] = g
        get = lambda n, k, r: key.get(n * 1000 + (k - 20000) // 50 * 2 + r)  # noqa: B023,E731
        # is the recorded expiry the one the program buys? compare last prices at noon
        n0 = np.searchsorted(T[:, 0], 43200)
        k0 = int(round(T[n0, 1] / 50) * 50)
        g = get(n0, k0, 0)
        ref = S.p[b[5] + 2 * ((k0 - b[3]) // 50), 720 - 555, 0] / 100
        if g is None or abs(Q[g, 7] / ref - 1) > .15:
            continue
        n_sess += 1

        def quote(n, k, r):
            g = get(n, k, r)
            if g is None or not Q[g, 3] > 0 or not Q[g, 5] > Q[g, 3]:
                return None
            return Q[g, 3:7]
        for n in range(np.searchsorted(T[:, 0], 36900), np.searchsorted(T[:, 0], 50400), 16):       # about once a minute
            s0 = T[n, 1]
            atm = int(math.floor(s0 / 50 + .5) * 50)
            w = T[max(0, n - 1480):n - 1, 1]                                   # the last 90 minutes
            for r, k in ((0, atm - 100), (1, atm + 100)):
                q = quote(n, k, r)
                if q is None:
                    continue
                sp.append((q[2] - q[0], (q[2] + q[0]) / 2))
                bq.append(q[1])
                aq.append(q[3])
                brk = (s0 >= w.max()) if r == 0 else (s0 <= w.min())
                hit = thru = False
                for u in range(n + 1, min(len(T), n + 17)):                    # a buy order resting at the bid for a minute
                    v = quote(u, k, r)
                    if v is None:
                        continue
                    thru |= v[2] <= q[0]                                       # sellers came down to it: certainly filled
                    hit |= v[0] < q[0] or v[2] <= q[0]                         # or the whole level went: filled at worst last in the queue
                e = quote(min(len(T) - 1, n + 82), k, r)                       # five minutes later
                if e is None:
                    continue
                gain = (e[0] + e[2]) / 2 - q[0]
                fills["touch"].append((hit, brk))
                fills["through"].append((thru, brk))
                after["filled" if hit else "missed"].append((gain, brk, (q[2] - q[0])))
        j = tr[0]
        n = np.searchsorted(T[:, 0], (S.m[t["i"][j]] + 1) * 60)
        k = int(math.floor(S.x[t["i"][j], 3] / 100 / 50 + .5) * 50) - t["side"][j] * 100
        q = quote(min(n, len(T) - 1), int(k), 0 if t["side"][j] > 0 else 1)
        if q is not None:
            sig.append((q[2] - t["entry"][j], q[2] - q[0], q[3]))
    sp, aq, bq = np.array(sp), np.array(aq), np.array(bq)
    H = {m: np.array(v) for m, v in fills.items()}
    A, M = np.array(after["filled"]), np.array(after["missed"])
    sig = np.array(sig)
    r2 = lambda x: round(float(x), 2)  # noqa: E731
    return dict(sessions=n_sess, quotes=len(sp), half_spread_rs=dict(median=r2(np.median(sp[:, 0]) / 2), mean=r2(sp[:, 0].mean() / 2), p95=r2(np.percentile(sp[:, 0], 95) / 2)),
                best_ask_covers={f"{L} lots": round(float((aq >= L * 65).mean()), 3) for L in (1, 2, 5, 10, 20)}, best_bid_covers={f"{L} lots": round(float((bq >= L * 65).mean()), 3) for L in (1, 2, 5, 10, 20)},
                resting_buy=dict(tried=len(H["touch"]), filled=round(float(H["touch"][:, 0].mean()), 3), certainly_filled=round(float(H["through"][:, 0].mean()), 3),
                                 filled_at_a_breakout=round(float(H["touch"][H["touch"][:, 1] == 1, 0].mean()), 3), breakouts=int(H["touch"][:, 1].sum())),
                worth_5_min_later_rs=dict(filled=r2(A[:, 0].mean()), missed=r2(M[:, 0].mean()), filled_breakout=r2(A[A[:, 1] == 1, 0].mean()), missed_breakout=r2(M[M[:, 1] == 1, 0].mean()),
                                          market_buy_all=r2(np.concatenate([A, M])[:, 0].mean() - np.concatenate([A, M])[:, 2].mean())),
                at_the_signals=dict(n=len(sig), ask_over_backtest_price_rs=dict(mean=r2(sig[:, 0].mean()), median=r2(np.median(sig[:, 0])), worst=r2(sig[:, 0].max())), spread_rs=r2(np.median(sig[:, 1]))))


if __name__ == "__main__":
    S_ = E.Store(sys.argv[1])
    T_ = E.trades(S_)
    out_ = dict(slippage=slippage(S_, T_), impact=impact(S_, T_), delay=delay(S_, T_), five_sec=five_sec(S_, T_, sys.argv[3]), book=book(S_, T_, sys.argv[2]))
    json.dump(out_, open(sys.argv[4], "w"), indent=1, default=float)
    print(json.dumps(out_, indent=1, default=float))
