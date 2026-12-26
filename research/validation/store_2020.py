"""Stores of the weekly options of 2020 to May 2021, which no rule before v25 was run on (research only).

    python -I store_2020.py weekly <folder with the parquet files> <index minutes csv> NIFTY|BANKNIFTY <first day> <last day> <store dir>
    python -I store_2020.py longer <store dir> <index minutes csv> <first day> <new store dir>

weekly: Kaggle, ayushsacri/indian-nifty-and-banknifty-options-data-2020-2024 (parquet copy by mvignesh2k19): the nearest expiry of each
day. Its candles carry the minute they start in. longer: an existing store with more index sessions in front, because v25's signal
needs 15 sessions before the first one it can trade. The index minutes are the ones store.py uses. Same layout as store.py."""
import os
import sys
from datetime import date

import duckdb
import numpy as np

ordn = lambda s: date.fromisoformat(s).toordinal()  # noqa: E731
paise = lambda x: np.rint(np.asarray(x, dtype=np.float64) * 100).astype(np.int32)  # noqa: E731


def before(csv, first, last):
    """The index's one-minute candles of the sessions from first up to, not including, last."""
    q = duckdb.connect().execute(f"""SELECT strftime(date,'%Y-%m-%d') d,(hour(date)*60+minute(date))::INT m,open o,high h,low l,close c FROM read_csv('{csv}',
        columns={{'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'}},header=true)
        WHERE date>='{first}' AND date<'{last}' AND hour(date)*60+minute(date) BETWEEN 555 AND 930 ORDER BY date""").fetchnumpy()
    d = np.array(q["d"].tolist())
    days, n = np.unique(d, return_counts=True)
    k = np.isin(d, days[n >= 300])
    return d[k], q["m"][k].astype(np.int32), np.stack([paise(q[c][k]) for c in "ohlc"], 1)


def weekly(raw, csv, sym, first, last, out):
    step, band = {"NIFTY": (50, 500), "BANKNIFTY": (100, 1100)}[sym]
    low, years = sym.lower(), range(int(first[:4]), int(last[:4]) + 1)
    con = duckdb.connect()
    con.execute("SET threads=2")
    q = con.execute(f"""SELECT date::VARCHAR d,(hour(time)*60+minute(time))::INT m,last(open) o,last(high) h,last(low) l,last(close) c FROM read_parquet([{','.join(f"'{raw}/{low}_spot_{y}.parquet'" for y in years)}])
        WHERE date BETWEEN '{first}' AND '{last}' AND hour(time)*60+minute(time) BETWEEN 555 AND 930 GROUP BY 1,2 ORDER BY 1,2""").fetchnumpy()
    e = before(csv, str(date.fromordinal(ordn(first) - 45)), first)
    d, m = np.r_[e[0], np.array(q["d"].tolist())], np.r_[e[1], q["m"].astype(np.int32)]
    x = np.r_[e[2], np.stack([paise(q[c]) for c in "ohlc"], 1)]
    days, day = np.unique(d, return_inverse=True)
    lo, hi = np.full(len(days), 2**31 - 1), np.zeros(len(days), dtype=np.int64)
    np.minimum.at(lo, day, x[:, 2])
    np.maximum.at(hi, day, x[:, 1])
    P, V, blocks, base, name = [], [], [], 0, rf"^{sym}(\d\d[A-Z]{{3}}\d\d)(\d+)(CE|PE)$"
    for y in years:
        o = con.execute(f"""SELECT date::VARCHAR d,strptime(regexp_extract(symbol,'{name}',1),'%d%b%y')::DATE::VARCHAR e,regexp_extract(symbol,'{name}',2)::INT k,(regexp_extract(symbol,'{name}',3)='PE')::INT r,
            (hour(time)*60+minute(time)-555)::INT m,open o,high h,low l,close c,volume v FROM '{raw}/{low}_options_{y}.parquet'
            WHERE date BETWEEN '{first}' AND '{last}' AND hour(time)*60+minute(time) BETWEEN 555 AND 929 AND close>0 AND volume>0 ORDER BY 1""").fetchnumpy()
        od = np.array(o["d"].tolist())
        cut = np.r_[0, np.flatnonzero(od[1:] != od[:-1]) + 1, len(od)]
        for a, b in zip(cut[:-1], cut[1:]):
            i = np.searchsorted(days, od[a])
            if i >= len(days) or days[i] != od[a]:
                continue
            exp = np.array(o["e"][a:b].tolist())
            for one in np.unique(exp):
                left = ordn(one) - ordn(od[a])
                if not 0 <= left <= 8:
                    continue
                w = a + np.flatnonzero(exp == one)
                k0, k1 = int(np.ceil((lo[i] / 100 - band) / step) * step), int(np.floor((hi[i] / 100 + band) / step) * step)
                n, k = (k1 - k0) // step + 1, o["k"][w]
                ok = (k >= k0) & (k <= k1) & (k % step == 0)
                p, v = np.full((2 * n, 375, 4), -1, np.int32), np.zeros((2 * n, 375), np.int32)
                c, mi = ((k - k0) // step * 2 + o["r"][w])[ok], o["m"][w][ok]
                for j, f in enumerate("ohlc"):
                    p[c, mi, j] = paise(o[f][w][ok])
                v[c, mi] = np.minimum(o["v"][w][ok], 2_000_000_000)
                P.append(p)
                V.append(v)
                blocks.append((i, ordn(one), left, k0, n, base, 0))
                base += 2 * n
    os.makedirs(out, exist_ok=True)
    np.savez(f"{out}/{sym}.npz", days=days, dord=np.array([ordn(z) for z in days]), blocks=np.array(sorted(blocks), dtype=np.int64), day=day.astype(np.int32), m=m, ohlc=x, step=step, band=band)
    np.save(f"{out}/{sym}_p.npy", np.concatenate(P))
    np.save(f"{out}/{sym}_v.npy", np.concatenate(V))
    print(sym, "sessions", len(days), days[0], days[-1], "with options", len({b[0] for b in blocks}), "contract-days", base, "expiries", len({b[1] for b in blocks}))


def longer(store, csv, first, out):
    z = np.load(f"{store}/NIFTY.npz")
    d, m, x = before(csv, first, str(z["days"][0]))
    days, day = np.unique(d, return_inverse=True)
    n, blocks = len(days), z["blocks"].copy()
    blocks[:, 0] += n
    os.makedirs(out, exist_ok=True)
    np.savez(f"{out}/NIFTY.npz", days=np.r_[days, z["days"].astype(days.dtype)], dord=np.r_[[ordn(q) for q in days], z["dord"]], blocks=blocks, day=np.r_[day, z["day"] + n].astype(np.int32),
             m=np.r_[m, z["m"]].astype(np.int32), ohlc=np.r_[x, z["ohlc"]].astype(np.int32), step=z["step"], band=z["band"])
    for f in ("NIFTY_p.npy", "NIFTY_v.npy"):
        if not os.path.exists(f"{out}/{f}"):
            os.link(f"{store}/{f}", f"{out}/{f}")
    print("NIFTY", n, "sessions in front:", days[0], "to", days[-1])


if __name__ == "__main__":
    {"weekly": weekly, "longer": longer}[sys.argv[1]](*sys.argv[2:])
