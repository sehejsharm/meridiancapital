"""Section 4 and test 5.3 of PLAN.md: look-ahead, missing data, prices against other sources, repeatability.

    python -I hygiene.py <store> <raw> <out.json>
"""
from __future__ import annotations

import collections
import hashlib
import json
import subprocess
import sys
from datetime import date

import duckdb
import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402
import regimes as R  # noqa: E402

IST = "INTERVAL '5 hours 30 minutes'"


def look_ahead(S, seed=1):
    """Every price after a decision is replaced by nonsense; the decision must be the same."""
    r = np.random.default_rng(seed)
    t = E.trades(S)
    P = E.cfg()
    wrong_in = wrong_out = early = cuts = 0

    def again(d, last, c0, c1):
        """The day rerun with all index rows after `last` and those minutes of contracts c0..c1 scrambled."""
        a, b = last + 1, S.d0[d + 1]
        ms = S.m[last] + 1 - 555
        x0, p0, l0, h0 = S.x[a:b].copy(), S.p[c0:c1, ms:].copy(), S.lo[d], S.hi[d]
        S.x[a:b] = (x0 * r.uniform(.9, 1.1, x0.shape)).astype(np.int32)
        S.p[c0:c1, ms:] = r.integers(5, 200000, p0.shape)
        z = S.x[S.d0[d]:a]
        S.lo[d], S.hi[d] = z[:, 2].min(), z[:, 1].max()        # the day's range is also from the future: only what was known
        o = E._run(P, np.array([d]), np.array([-1]), np.array([0]), *S.args())[0]
        S.x[a:b], S.p[c0:c1, ms:], S.lo[d], S.hi[d] = x0, p0, l0, h0
        return o
    for j in range(len(t["day"])):
        d, i, xi, c, w = t["day"][j], t["i"][j], t["xi"][j], t["c"][j], t["why"][j]
        bl = S.blocks[S.b0[d]:S.b0[d + 1]]
        o = again(d, i, bl[0, 5], bl[-1, 5] + 2 * bl[-1, 4])
        wrong_in += not (o[1] == 0 and o[2] == t["entry"][j] and o[5] == i and o[7] == t["side"][j] and o[8] == c and (o[11] == t["iv"][j] or t["iv"][j] != t["iv"][j]))
        o = again(d, xi, c, c + 1)
        wrong_out += not (o[3] == t["exit"][j] and o[4] == w and o[6] == xi)
        for _ in range(3):                                      # cut anywhere before the exit: it must not have sold by then
            if xi - i < 3:
                break
            q = int(r.integers(i, xi - 1))
            o = again(d, q, c, c + 1)
            early += int(o[6]) <= q
            cuts += 1
    return dict(trades=len(t["day"]), entry_changed=int(wrong_in), exit_changed=int(wrong_out), cut_mid_trade=cuts, sold_before_the_cut=int(early))


def missing(S, nday):
    r = E.run(S, days=np.arange(len(S.days)))
    first = S.days[np.flatnonzero(S.has)[0]]
    k = S.days >= first
    out = {"days": int(k.sum()), "days without option prices": [str(d) for d in S.days[k & ~S.has]]}
    out["outcomes"] = {E.FAIL[a]: int(b) for a, b in sorted(collections.Counter(r["fail"][k]).items())}
    out["odd ones"] = {str(S.days[r["day"][j]]): E.FAIL[r["fail"][j]] for j in np.flatnonzero(k & (r["fail"] >= 3))}
    # days with a breakout and an expiry in the window that the calendar says should exist but the data lacks
    wd = collections.Counter((np.array([(int(o) + 6) % 7 for o in S.dord])[k & (r["fail"] == 2)]).tolist())
    out["no expiry in the window, by weekday"] = {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][a]: b for a, b in sorted(wd.items())}
    cal = {d for d in nday if first <= d <= S.days[-1]}
    have = set(S.days[k].tolist())
    out["exchange days with no index minutes"] = sorted(cal - have)
    n = np.diff(S.d0)
    out["short sessions"] = {str(S.days[i]): int(n[i]) for i in np.flatnonzero(k & (n < 370))}
    filled = []
    t = E.trades(S)
    for a, b, c in zip(t["i"], t["xi"], t["c"]):
        filled.append((S.p[c, S.m[a + 1:b + 1] - 555, 3] < 0).mean() if b > a else 0)
    out["minutes of held trades with no print"] = f"{np.mean(filled):.3%}"
    return out


def cross(S, raw):
    """The traded contracts' minutes, and the index, against sources that did not build the store."""
    con = duckdb.connect()
    con.execute("SET TimeZone='UTC'")
    t = E.trades(S)
    rows = []
    for d, c, day in zip(t["date"], t["c"], t["day"]):
        b = next(q for q in S.blocks[S.b0[day]:S.b0[day + 1]] if q[5] <= c < q[5] + 2 * q[4])
        k = int(b[3] + (c - b[5]) // 2 * S.step)
        rows.append((d, date.fromordinal(int(b[1])).isoformat(), k, "PE" if (c - b[5]) % 2 else "CE", int(c), int(b[6])))
    con.execute("CREATE TABLE h(d VARCHAR,e VARCHAR,k INT,r VARCHAR,c INT,src INT)")
    con.executemany("INSERT INTO h VALUES (?,?,?,?,?,?)", rows)
    ex = sorted({date.fromordinal(int(o)).isoformat() for o in S.blocks[:, 1]})
    monthly = [e for e, n in zip(ex, ex[1:] + ["9999"]) if n[:7] != e[:7]]
    con.execute("CREATE TABLE mon AS SELECT unnest(?::VARCHAR[]) e", [monthly])
    art = lambda f, cond: f"""SELECT h.d,h.c,(hour(a.datetime+{IST})*60+minute(a.datetime+{IST}))::INT m,a.close x,a.open o,a.high hh,a.low ll FROM read_parquet('{raw}/artist/NIFTY/{f}/*.parquet') a
              JOIN h ON h.d=strftime(a.datetime+{IST},'%Y-%m-%d') AND h.k=a.strike_price AND h.r=(CASE a.option_type WHEN 'CALL' THEN 'CE' ELSE 'PE' END) WHERE h.src<>1 AND h.e {cond} IN (SELECT e FROM mon)"""  # noqa: E731
    srcs = {"artist-23 (2021-2025)": art("WEEK", "NOT") + " UNION ALL " + art("MONTH", ""),
            "rissin (Oct 2024 - Jul 2026)": f"""SELECT h.d,h.c,(hour(a.timestamp AT TIME ZONE 'UTC'+{IST})*60+minute(a.timestamp AT TIME ZONE 'UTC'+{IST}))::INT m,a.close x,a.open o,a.high hh,a.low ll FROM read_parquet(['{raw}/rissin/upstox_intraday/NIFTY/NIFTY_2024.parquet','{raw}/rissin/upstox_intraday/NIFTY/NIFTY_2025.parquet','{raw}/rissin/upstox_intraday/NIFTY/NIFTY_2026.parquet']) a
              JOIN h ON h.d=a.date AND h.k=a.strike AND h.r=a.option_type AND h.e=a.expiry WHERE h.src<>4""",
            "manishbaliii (Oct 2024 - Sep 2026)": f"""SELECT h.d,h.c,(substr(a.timestamp,12,2)::INT*60+substr(a.timestamp,15,2)::INT) m,a.close x,a.open o,a.high hh,a.low ll FROM '{raw}/manish/upstox_FINAL_COMPLETE.parquet' a
              JOIN h ON h.d=substr(a.timestamp,1,10) AND h.k=a.strike AND h.r=a.option_type AND h.e=a.expiry WHERE h.src<>2"""}
    out = {}
    for name, q in srcs.items():
        z = con.execute(q).fetchnumpy()
        ok = (z["m"] >= 555) & (z["m"] < 930)
        c, m, x, d = z["c"][ok], z["m"][ok] - 555, z["x"][ok], z["d"][ok].astype(str)
        mine = S.p[c, m, 3] / 100
        w = (mine > 0) & (x > 0)
        e = np.abs(mine[w] / x[w] - 1)
        bad = collections.Counter(d[w][e > .005].tolist())
        out[name] = dict(trades=len(set(c.tolist())), minutes=int(w.sum()), identical=round(float((e < 1e-9).mean()), 4), within_half_percent=round(float((e <= .005).mean()), 4), within_2_percent=round(float((e <= .02).mean()), 4), days_with_most_differences=bad.most_common(3))
        # the same contracts traded on the other source's prices: does the money come out the same?
        full = [int(q) for q in np.unique(c) if (c == q).sum() >= 300]
        P = S.p.copy()
        P[full] = -1
        use = np.isin(c, full)
        for g, col in enumerate(("o", "hh", "ll", "x")):
            P[c[use], m[use], g] = np.rint(z[col][ok][use] * 100)
        keep, S.p = S.p, P
        o = E.trades(S)
        S.p = keep
        a, b = {q: g for g, q in enumerate(t["day"]) if t["c"][g] in set(full)}, {q: g for g, q in enumerate(o["day"])}
        both = [(a[q], b[q]) for q in a if q in b]
        i, j = np.array(both).T
        out[name]["re-traded"] = dict(trades=len(i), pf_here=round(E.pf(t["net"][i]), 3), pf_there=round(E.pf(o["net"][j]), 3), same_reason=round(float((t["why"][i] == o["why"][j]).mean()), 3), profit_there_vs_here=round(float(o["net"][j].sum() / t["net"][i].sum()), 3),
                                      correlation=round(float(np.corrcoef(t["net"][i], o["net"][j])[0, 1]), 3))
    z = con.execute(f"""SELECT h.c, a.open o,a.high h,a.low l,a.volume v FROM read_parquet('{raw}/rissin/historical_daily/NIFTY/NIFTY_202*.parquet',union_by_name=true) a
        JOIN h ON h.d=strftime(a.date::TIMESTAMP,'%Y-%m-%d') AND h.k=a.strike AND h.r=a.option_type AND h.e=a.expiry WHERE a.high>0""").fetchnumpy()
    p = S.p[z["c"]]
    hi = p[:, :, 1].max(1) / 100
    lo = np.where(p[:, :, 2] < 0, 2**31 - 1, p[:, :, 2]).min(1) / 100
    out["exchange daily file, day's high and low"] = dict(contract_days=len(hi), high_within_half_percent=round(float((np.abs(hi / z["h"] - 1) <= .005).mean()), 4), low_within_half_percent=round(float((np.abs(lo / z["l"] - 1) <= .005).mean()), 4),
                                                           store_goes_outside_the_exchange_range=int(((hi > z["h"] * 1.005) | (lo < z["l"] * .995)).sum()))
    z = con.execute(f"""SELECT strftime(date,'%Y-%m-%d') d,(hour(date)*60+minute(date))::INT m,close x FROM read_csv('{raw}/idx1m/NIFTY 50_minute.csv',
        columns={{'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'}},header=true) WHERE date>='2021-05-24' ORDER BY date""").fetchnumpy()
    dn = {d: i for i, d in enumerate(S.days)}
    mine = {(int(a), int(b)): x for a, b, x in zip(S.day, S.m, S.x[:, 3])}
    v = np.array([(mine.get((dn.get(a, -1), int(b)), -1) / 100, x) for a, b, x in zip(z["d"].astype(str), z["m"], z["x"])])
    v = v[v[:, 0] > 0]
    e = np.abs(v[:, 0] / v[:, 1] - 1)
    out["NIFTY index, second source"] = dict(minutes=len(v), within_1bp=round(float((e < 1e-4).mean()), 4), within_5bp=round(float((e < 5e-4).mean()), 4), worst=f"{e.max():.2%}")
    nd = R.daily(raw + "/nday")
    e = np.array([abs(S.hi[i] / 100 / nd[d][1] - 1) for i, d in enumerate(S.days) if d in nd])
    out["NIFTY daily high against a daily source"] = dict(days=len(e), within_5bp=round(float((e < 5e-4).mean()), 4), worst=f"{e.max():.2%}")
    return out


def clock_and_lots(S):
    first = np.array([S.m[S.d0[i]] for i in range(len(S.days))])
    t = E.trades(S)
    out = {"sessions starting at 09:15": f"{(first == 555).mean():.2%}", "starting otherwise": {str(S.days[i]): f"{first[i] // 60:02d}:{first[i] % 60:02d}" for i in np.flatnonzero(first != 555)}}
    lots = collections.OrderedDict()
    for d, c in zip(t["date"], t["c"]):
        v = np.asarray(S.v[c])
        v = v[v > 0]
        g = int(np.gcd.reduce(v)) if len(v) else 0
        lots.setdefault(d[:7], []).append(g)
    seen, prev = [], None
    for mth, g in lots.items():
        g = collections.Counter(g).most_common(1)[0][0]
        if g != prev:
            seen.append((mth, g))
            prev = g
    out["contract size read from the volumes"] = seen
    q = {n: E.net(t["entry"], t["exit"], E.SLIP, n) for n in (25, 50, 65, 75)}
    out["profit factor at each contract size (flat fee per order)"] = {str(n): round(E.pf(v), 3) for n, v in q.items()}
    return out


def fingerprint(folder):
    S = E.Store(folder)
    t = E.trades(S)
    h = hashlib.sha256()
    for k in E.COLS + ["net"]:
        h.update(np.ascontiguousarray(t[k]).tobytes())
    return h.hexdigest()


if __name__ == "__main__":
    folder = sys.argv[1]
    if len(sys.argv) == 2:
        print(fingerprint(folder))
        sys.exit()
    S_ = E.Store(folder)
    two = [subprocess.run([sys.executable, "-I", __file__, folder], capture_output=True, text=True, check=True).stdout.strip() for _ in range(2)]
    out_ = dict(repeat=dict(runs=two, identical=two[0] == two[1] == fingerprint(folder)), look_ahead=look_ahead(S_), after_look_ahead_store_unchanged=None, missing=missing(S_, R.daily(sys.argv[2] + "/nday")), clock_and_lots=clock_and_lots(S_), cross=cross(S_, sys.argv[2]))
    t_ = E.trades(S_)
    out_["after_look_ahead_store_unchanged"] = bool(abs(t_["net"].sum() - E.trades(E.Store(folder))["net"].sum()) < 1e-9)
    json.dump(out_, open(sys.argv[3], "w"), indent=1, default=str)
    print(json.dumps(out_, indent=1, default=str))
