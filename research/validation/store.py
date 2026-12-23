"""Builds one dense store of real one-minute prices for the validation suite (research only).

    python -I store.py <raw dir> <store dir> NIFTY|BANKNIFTY|SENSEX [fresh]

Index rows and, for every day and every expiry 0-8 calendar days away, both rights of every strike within `band` of the
day's range. Prices are whole paise (int32), so a comparison with a stop level is exact; -1 means no trade that minute.
Each day comes from one source, in this order of preference:

  NIFTY  before 24 May 2021   options artist-23/nifty-options-data (at the money +-10 strikes, nearest week);
                              index BharathPESU/nifty50-1min-data; expiry dates from the exchange's daily file
         24 May 2021 - 27 May 2026  thetrademarkk/india-index-options-1m (what the program's settings were chosen on)
         28 May - 2 Jul 2026        options rissin/nse-options-intraday (the first source has no June weeklies)
         3 Jul - 22 Sep 2026        options manishbaliii/nifty-options-data, index deep776
         23 Sep - 22 Dec 2026       deep776/FYERS_NSE_NIFTY50_INDEX. Its clock is Indian time stored as if it were UTC:
                                    no 5:30 is added. Every other source here is true UTC
  BANKNIFTY, SENSEX   thetrademarkk/india-index-options-1m
  with "fresh"        the same to 27 May 2026, then rissin/nse-options-intraday (SENSEX to 16 July, BANKNIFTY to 30 June) and
                      deep776/FYERS_BSE_SENSEX_INDEX (1 October to 17 December) and FYERS_NSE_NIFTYBANK_INDEX (the September,
                      October and November monthly contracts), 1-minute files, one parquet per run in <raw>/deep1m. That source
                      repeats the last price in a minute without a trade: such minutes (volume 0) count as no trade here
"""
from __future__ import annotations

import glob
import os
import re
import sys
from datetime import date

import duckdb
import numpy as np

RAW, OUT, SYM = sys.argv[1], sys.argv[2], sys.argv[3]
FRESH = sys.argv[4:] == ["fresh"] and SYM != "NIFTY"
STEP = {"NIFTY": 50, "BANKNIFTY": 100, "SENSEX": 100}[SYM]
BAND = {"NIFTY": 500, "BANKNIFTY": 1100, "SENSEX": 1700}[SYM]
OPEN, NM, MAX_DTE = 555, 375, 8              # 09:15, one session, furthest expiry kept
con = duckdb.connect()
con.execute("SET threads=4; SET TimeZone='UTC'")


def ordn(s: str) -> int:
    return date.fromisoformat(s).toordinal()


def paise(x):
    return np.where(np.isfinite(x), np.rint(np.asarray(x, dtype=np.float64) * 100), -1).astype(np.int32)


IST = "INTERVAL '5 hours 30 minutes'"


def frame(sql):
    return con.execute(sql).fetchnumpy()


def index_rows():
    """(day, minute, o, h, l, c) of the session, one row a minute, sorted; and the day of the change of source."""
    main = f"""SELECT strftime(timestamp AT TIME ZONE 'UTC' + {IST},'%Y-%m-%d') d,
        (hour(timestamp AT TIME ZONE 'UTC' + {IST})*60+minute(timestamp AT TIME ZONE 'UTC' + {IST}))::INT m, open o, high h, low l, close c
        FROM '{RAW}/main/index/{SYM}.parquet'"""
    parts = [main]
    if SYM == "NIFTY":
        parts.append(f"""SELECT strftime(date,'%Y-%m-%d') d,(hour(date)*60+minute(date))::INT m, open o, high h, low l, close c
            FROM read_csv('{RAW}/idx1m/NIFTY 50_minute.csv', columns={{'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'}}, header=true)
            WHERE date>='2020-12-01' AND date<'2021-05-24'""")
        f = sorted(glob.glob(f"{RAW}/deep/**/NIFTY50-INDEX_1_*.parquet", recursive=True))
        lst = ",".join(f"'{x}'" for x in f)
        parts.append(f"""SELECT strftime(to_timestamp(time) AT TIME ZONE 'UTC','%Y-%m-%d') d,
            (hour(to_timestamp(time) AT TIME ZONE 'UTC')*60+minute(to_timestamp(time) AT TIME ZONE 'UTC'))::INT m, open o, high h, low l, close c
            FROM read_parquet([{lst}]) WHERE to_timestamp(time)>='2026-07-03' QUALIFY row_number() OVER (PARTITION BY time ORDER BY volume DESC)=1""")
    if FRESH:
        parts.append(f"""SELECT time[1:10] d,(time[12:13]::INT*60+time[15:16]::INT) m,open o,high h,low l,close c
            FROM read_parquet('{RAW}/deep1m/*_{'NIFTYBANK' if SYM == 'BANKNIFTY' else SYM}_INDEX_*.parquet')
            WHERE name LIKE '%-INDEX' AND time>='2026-07-03' QUALIFY row_number() OVER (PARTITION BY time ORDER BY volume DESC)=1""")
    q = " UNION ALL ".join(f"({p})" for p in parts)
    return frame(f"SELECT d,m,last(o) o,last(h) h,last(l) l,last(c) c FROM ({q}) WHERE m>=555 AND m<=930 GROUP BY d,m ORDER BY d,m")


def fresh_sources():
    """BANKNIFTY and SENSEX after 27 May 2026."""
    con.execute(f"""CREATE TEMP TABLE ris AS SELECT date d, expiry e, strike::INT k, option_type r,
        (hour(timestamp AT TIME ZONE 'UTC' + {IST})*60+minute(timestamp AT TIME ZONE 'UTC' + {IST}))::INT m, open o, high h, low l, close c, volume v
        FROM '{RAW}/rissin/upstox_intraday/{SYM}/{SYM}_2026.parquet' WHERE date>='2026-05-28'""")
    for (e,) in con.execute("SELECT DISTINCT e FROM ris ORDER BY 1").fetchall():
        yield "rissin", e, f"SELECT * FROM ris WHERE e='{e}'", "2026-05-28", "2026-07-16"
    for f in sorted(glob.glob(f"{RAW}/deep1m/*_{'NIFTYBANK' if SYM == 'BANKNIFTY' else SYM}_INDEX_*.parquet")):
        exp = con.execute(f"SELECT max(time)[1:10] FROM '{f}' WHERE name LIKE '%E' AND volume>0").fetchone()[0]   # a run ends on its expiry day
        name = r"^[A-Z]+26(?:[OND]\d\d|SEP|OCT|NOV|DEC)(\d+)(CE|PE)$"
        yield "deep", exp, f"""SELECT time[1:10] d,'{exp}' e,regexp_extract(name,'{name}',1)::INT k,regexp_extract(name,'{name}',2) r,
            (time[12:13]::INT*60+time[15:16]::INT) m,open o,high h,low l,close c,volume v FROM '{f}' WHERE volume>0 AND regexp_matches(name,'{name}')""", "2026-07-17", "2026-12-31"


def option_sources():
    """(name, SQL giving d, expiry, strike, right, m, o, h, l, c, v, first day, last day)."""
    fd = f"SELECT trading_day d, expiry e, strike::INT k, option_type r, (hour(timestamp AT TIME ZONE 'UTC' + {IST})*60+minute(timestamp AT TIME ZONE 'UTC' + {IST}))::INT m, open o, high h, low l, close c, volume v FROM read_parquet('{{f}}')"
    folder = "main" if SYM == "NIFTY" else "main2"
    for f in sorted(glob.glob(f"{RAW}/{folder}/options/{SYM}/*.parquet")):
        yield "main", os.path.basename(f)[:10], fd.format(f=f), "2021-05-24", "2026-05-27" if SYM == "NIFTY" or FRESH else "2026-07-02"
    if FRESH:
        yield from fresh_sources()
    if SYM != "NIFTY":
        return
    exps = [x[0] for x in con.execute(f"SELECT DISTINCT expiry FROM read_parquet('{RAW}/rissin/historical_daily/NIFTY/NIFTY_202[01].parquet') WHERE expiry>='2020-12-29' AND expiry<'2021-06-10' ORDER BY 1").fetchall()]
    listed = ",".join(f"('{e}')" for e in exps)
    con.execute(f"CREATE TEMP TABLE xp AS SELECT * FROM (VALUES {listed}) t(e)")
    con.execute(f"""CREATE TEMP TABLE art AS SELECT strftime(datetime + {IST},'%Y-%m-%d') d, strike_price::INT k, CASE option_type WHEN 'CALL' THEN 'CE' ELSE 'PE' END r,
        (hour(datetime + {IST})*60+minute(datetime + {IST}))::INT m, open o, high h, low l, close c, volume v
        FROM read_parquet('{RAW}/artist/NIFTY/{{f}}/*.parquet') WHERE datetime<'2021-05-24'""".replace("TABLE art ", "TABLE week ").format(f="WEEK"))
    con.execute(f"""CREATE TEMP TABLE month AS SELECT strftime(datetime + {IST},'%Y-%m-%d') d, strike_price::INT k, CASE option_type WHEN 'CALL' THEN 'CE' ELSE 'PE' END r,
        (hour(datetime + {IST})*60+minute(datetime + {IST}))::INT m, open o, high h, low l, close c, volume v
        FROM read_parquet('{RAW}/artist/NIFTY/MONTH/*.parquet') WHERE datetime<'2021-05-24'""")
    for i, e in enumerate(exps):
        # this source's WEEK series leaves the monthly contract out: in a month's last week it is the week after.
        # Those weeks come from its MONTH series (checked against the exchange's daily high and low by hygiene.py).
        last = i + 1 == len(exps) or exps[i + 1][:7] != e[:7]
        a = exps[i - 1] if i else "2020-12-24"
        yield "artist", e, f"SELECT d,'{e}' e,k,r,m,o,h,l,c,v FROM {'month' if last else 'week'} WHERE d>'{a}' AND d<='{e}'", "2020-12-29", "2021-05-23"
    con.execute(f"""CREATE TEMP TABLE ris AS SELECT date d, expiry e, strike::INT k, option_type r,
        (hour(timestamp AT TIME ZONE 'UTC' + {IST})*60+minute(timestamp AT TIME ZONE 'UTC' + {IST}))::INT m, open o, high h, low l, close c, volume v
        FROM '{RAW}/rissin/upstox_intraday/NIFTY/NIFTY_2026.parquet' WHERE date>='2026-05-28' AND date<='2026-07-02' AND expiry<='2026-07-14'""")
    for (e,) in con.execute("SELECT DISTINCT e FROM ris ORDER BY 1").fetchall():
        yield "rissin", e, f"SELECT * FROM ris WHERE e='{e}'", "2026-05-28", "2026-07-02"
    con.execute(f"""CREATE TEMP TABLE man AS SELECT substr(timestamp,1,10) d, expiry e, strike::INT k, option_type r,
        (substr(timestamp,12,2)::INT*60+substr(timestamp,15,2)::INT) m, open o, high h, low l, close c, volume v
        FROM '{RAW}/manish/upstox_FINAL_COMPLETE.parquet' WHERE substr(timestamp,1,10)>='2026-07-03'""")
    for (e,) in con.execute("SELECT DISTINCT e FROM man ORDER BY 1").fetchall():
        yield "manish", e, f"SELECT * FROM man WHERE e='{e}'", "2026-07-03", "2026-09-22"
    mon = {"O": 10, "N": 11, "D": 12, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12}
    runs = sorted(glob.glob(f"{RAW}/deep/**/NSE_NIFTY50_INDEX_2026*", recursive=True))
    for run in [r for r in runs if os.path.isdir(r)]:
        sel, exp = [], None
        rd = os.path.basename(run).split("_")[3]
        for f in glob.glob(run + "/NIFTY26*_1_*.parquet"):
            b = os.path.basename(f)
            w = re.match(r"NIFTY26([OND])(\d\d)(\d{5})(CE|PE)_1_", b)
            mm = re.match(r"NIFTY26(SEP|OCT|NOV|DEC)(\d{5})(CE|PE)_1_", b)
            if w:
                exp = f"2026-{mon[w.group(1)]:02d}-{w.group(2)}"
                sel.append((f, int(w.group(3)), w.group(4)))
            elif mm:
                sel.append((f, int(mm.group(2)), mm.group(3)))
        if exp is None:          # a monthly contract: it expires on the last trading day in its own files
            m = max(con.execute(f"SELECT max(time) FROM '{x[0]}'").fetchone()[0] or 0 for x in sel[:60])
            exp = date.fromordinal(date(1970, 1, 1).toordinal() + int(m // 86400)).isoformat()
        print("  deep run", rd, "expiry", exp, len(sel), "contracts", flush=True)
        q = " UNION ALL ".join(f"SELECT time t,{k} k,'{r}' r,open o,high h,low l,close c,volume v FROM '{f}'" for f, k, r in sel)
        yield "deep", exp, f"""SELECT strftime(to_timestamp(t) AT TIME ZONE 'UTC','%Y-%m-%d') d,'{exp}' e,k,r,
            (hour(to_timestamp(t) AT TIME ZONE 'UTC')*60+minute(to_timestamp(t) AT TIME ZONE 'UTC'))::INT m,o,h,l,c,v FROM ({q})""", "2026-09-23", "2026-12-22"


def main():
    os.makedirs(OUT, exist_ok=True)
    ix = index_rows()
    days = np.unique(ix["d"].astype(str))
    dn = {d: i for i, d in enumerate(days)}
    dd = np.array([dn[x] for x in ix["d"].astype(str)], dtype=np.int32)
    lo = np.full(len(days), np.inf)
    hi = np.zeros(len(days))
    np.minimum.at(lo, dd, ix["l"])
    np.maximum.at(hi, dd, ix["h"])
    P, V, blocks = [], [], []
    base = 0
    srcs = ["main", "artist", "manish", "deep", "rissin"]
    for name, exp, sql, a, b in option_sources():
        x = frame(f"SELECT d,k,r='PE' r,m,last(o) o,last(h) h,last(l) l,last(c) c,last(v) v FROM ({sql}) WHERE d>='{a}' AND d<='{b}' AND m>=555 AND m<930 "
                  f"AND date_diff('day', d::DATE, DATE '{exp}') BETWEEN 0 AND {MAX_DTE} AND k%{STEP}=0 GROUP BY d,k,r,m ORDER BY d")
        d = x["d"].astype(str)
        if not len(d):
            continue
        for day in np.unique(d):
            if day not in dn:
                continue
            i = dn[day]
            k0 = int(np.ceil((lo[i] - BAND) / STEP) * STEP)
            k1 = int(np.floor((hi[i] + BAND) / STEP) * STEP)
            n = (k1 - k0) // STEP + 1
            s = slice(np.searchsorted(d, day), np.searchsorted(d, day, side="right"))
            k, r, m = x["k"][s], x["r"][s].astype(int), x["m"][s] - OPEN
            ok = (k >= k0) & (k <= k1)
            p = np.full((n * 2, NM, 4), -1, dtype=np.int32)
            v = np.zeros((n * 2, NM), dtype=np.int32)
            c = ((k - k0) // STEP * 2 + r)[ok]
            for j, col in enumerate("ohlc"):
                p[c, m[ok], j] = paise(x[col][s][ok])
            v[c, m[ok]] = np.minimum(x["v"][s][ok], 2_000_000_000)
            P.append(p)
            V.append(v)
            blocks.append((i, ordn(exp), ordn(exp) - ordn(day), k0, n, base, srcs.index(name)))
            base += 2 * n
    blocks = np.array(sorted(blocks), dtype=np.int64)
    np.savez(f"{OUT}/{SYM}.npz", days=days, dord=np.array([ordn(x) for x in days]), blocks=blocks, day=dd, m=ix["m"].astype(np.int32),
             ohlc=np.stack([paise(ix[c]) for c in "ohlc"], 1), step=STEP, band=BAND)
    np.save(f"{OUT}/{SYM}_p.npy", np.concatenate(P))
    np.save(f"{OUT}/{SYM}_v.npy", np.concatenate(V))
    print(SYM, "days", len(days), days[0], days[-1], "contract-days", base, "blocks", len(blocks), {srcs[s]: int((blocks[:, 6] == s).sum()) for s in range(5)})


if __name__ == "__main__":
    main()
