"""python -I store_kg.py <mirror dir> <out dir> NIFTY|BANKNIFTY : the same dense store as val/code/store.py, from the Kaggle set (nearest expiry only)."""
import sys, duckdb, numpy as np
D, OUT, SYM = sys.argv[1:4]; STEP = {"NIFTY": 50, "BANKNIFTY": 100}[SYM]; BAND = {"NIFTY": 500, "BANKNIFTY": 1100}[SYM]; low = SYM.lower(); yrs = {"NIFTY": (2020, 2021), "BANKNIFTY": (2020, 2021, 2022, 2023, 2024)}[SYM]
c = duckdb.connect(); c.execute("SET threads=2"); pa = lambda x: np.where(np.isfinite(x), np.rint(np.asarray(x, float) * 100), -1).astype(np.int32)
ls = ",".join(f"'{D}/{low}_spot_{y}.parquet'" for y in yrs)
q = c.execute(f"SELECT date::varchar d,(hour(time)*60+minute(time))::int m,last(open) o,last(high) h,last(low) l,last(close) c FROM read_parquet([{ls}]) WHERE hour(time)*60+minute(time) BETWEEN 555 AND 930 GROUP BY 1,2 ORDER BY 1,2").fetchnumpy()
ds = np.array(q["d"].tolist()); days = np.unique(ds); day = np.searchsorted(days, ds); ohlc = np.c_[pa(q["o"]), pa(q["h"]), pa(q["l"]), pa(q["c"])]; dord = np.array([np.datetime64(x).astype("datetime64[D]").astype(int) + 719163 for x in days])
lo = np.full(len(days), 10**9); hi = np.zeros(len(days), int); np.minimum.at(lo, day, ohlc[:, 2]); np.maximum.at(hi, day, ohlc[:, 1]); lo, hi = lo / 100, hi / 100
blocks, P, V, n = [], [], [], 0
for y in yrs:
    o = c.execute(f"""SELECT date::varchar d, strptime(regexp_extract(symbol,'^{SYM}(\\d\\d[A-Z]{{3}}\\d\\d)',1),'%d%b%y')::date::varchar e, regexp_extract(symbol,'^{SYM}\\d\\d[A-Z]{{3}}\\d\\d(\\d+)',1)::int k, (right(symbol,2)='PE')::int r,
        (hour(time)*60+minute(time)-555)::int m, open o, high h, low l, close c, volume v FROM '{D}/{low}_options_{y}.parquet' WHERE hour(time)*60+minute(time) BETWEEN 555 AND 929 AND close>0 ORDER BY 1""").fetchnumpy()
    dd = np.array(o["d"].tolist()); b = np.r_[0, np.flatnonzero(dd[1:] != dd[:-1]) + 1, len(dd)]
    for a, z in zip(b[:-1], b[1:]):
        w = np.flatnonzero(days == dd[a])
        if not len(w): continue
        i = int(w[0]); e = o["e"][a]; dte = (np.datetime64(e) - np.datetime64(dd[a])).astype(int)
        if not 0 <= dte <= 8: continue
        k0 = int(np.floor((lo[i] - BAND) / STEP) * STEP); nk = int((np.ceil((hi[i] + BAND) / STEP) * STEP - k0) // STEP) + 1; k = o["k"][a:z]; s = (k - k0) // STEP; ok = (s >= 0) & (s < nk) & ((k - k0) % STEP == 0)
        p = np.full((2 * nk, 375, 4), -1, np.int32); v = np.zeros((2 * nk, 375), np.int32); row, mi = (2 * s + o["r"][a:z])[ok], o["m"][a:z][ok]
        for j, f in enumerate("ohlc"): p[row, mi, j] = pa(o[f][a:z][ok])
        v[row, mi] = np.minimum(o["v"][a:z][ok], 2**31 - 1); blocks.append((i, int(dord[i]), int(dte), k0, nk, n, 0)); P.append(p); V.append(v); n += 2 * nk
np.savez(f"{OUT}/{SYM}.npz", days=days, dord=dord, blocks=np.array(blocks, dtype=np.int64), day=day.astype(np.int32), m=q["m"].astype(np.int32), ohlc=ohlc, step=STEP, band=BAND); np.save(f"{OUT}/{SYM}_p.npy", np.concatenate(P)); np.save(f"{OUT}/{SYM}_v.npy", np.concatenate(V)); print(SYM, len(days), "sessions", len(blocks), "option days", n, "contracts")
