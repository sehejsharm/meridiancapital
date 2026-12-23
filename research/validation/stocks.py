"""Store of real one-minute NSE stock option prices, 2-6 calendar days before each monthly expiry (research only).

    python -I stocks.py <folder with opt/ and spot.parquet> <store dir>

Options: thetrademarkk/india-index-options-1m, stocks_options/. A minute with volume 0 is no trade. The stock's own minutes:
BharathPESU/nifty50-1min-data. That source is adjusted for later splits, bonuses and dividends and the options are not, so each
expiry's prices are brought to the option's scale with put-call parity (the median of strike + call - put over the recorded price, on
minutes when both traded). An expiry without such a minute takes its neighbours' figure when the two agree within 1%, or is left out.

Each stock-day also carries the 90 minutes before its open: the breakout channel runs across sessions, as in the program."""
import glob
import multiprocessing as mp
import os
import sys
from datetime import date

import duckdb
import numpy as np
import pandas as pd

RAW, OUT = (sys.argv + ["", ""])[1:3]
NEAR, OPEN, NM, BACK = .07, 555, 375, 90                       # strikes kept: within 7% of the day's first price
ordn = lambda s: date.fromisoformat(s).toordinal()  # noqa: E731


def scale(o, sp):
    """Median of (strike + call - put) / recorded price for one expiry; nan when no minute has both."""
    w = o.pivot_table(index=["d", "m", "strike"], columns="option_type", values="close").dropna() if len(o) else o
    if not len(w) or not {"CE", "PE"} <= set(w.columns):
        return np.nan
    q = w.reset_index().merge(sp[["d", "m", "c"]], on=["d", "m"])
    return float(np.median((q.strike + q.CE - q.PE) / q.c)) if len(q) else np.nan


def one(s):
    con = duckdb.connect()
    con.execute("SET threads=1")
    sp = con.execute(f"SELECT t,o,h,l,c FROM '{RAW}/spot.parquet' WHERE s='{s}' ORDER BY t").df()
    sp["d"], sp["m"] = sp.t.dt.strftime("%Y-%m-%d"), sp.t.dt.hour * 60 + sp.t.dt.minute
    sp = sp[(sp.m >= OPEN) & (sp.m < OPEN + NM)].reset_index(drop=True)
    g = {d: x for d, x in sp.groupby("d")}
    ds = sorted(g)
    files, opt, ratio = sorted(glob.glob(f"{RAW}/opt/{s}_*.parquet")), {}, {}
    for f in files:
        e = f[-18:-8]
        o = pd.read_parquet(f, columns=["timestamp", "trading_day", "strike", "option_type", "open", "high", "low", "close", "volume"])
        left = (pd.Timestamp(e) - pd.to_datetime(o.trading_day)).dt.days
        o = o[(left >= 2) & (left <= 6) & (o.volume > 0)]
        opt[e] = o.assign(d=o.trading_day.astype(str), m=o.timestamp.dt.hour * 60 + o.timestamp.dt.minute)
        opt[e] = opt[e][(opt[e].m >= OPEN) & (opt[e].m < OPEN + NM)]
        ratio[e] = scale(opt[e], sp)
    es = sorted(opt)
    rows = []
    for j, e in enumerate(es):
        r = ratio[e]
        if not r == r:
            a = next((ratio[q] for q in reversed(es[:j]) if ratio[q] == ratio[q]), np.nan)
            b = next((ratio[q] for q in es[j + 1:] if ratio[q] == ratio[q]), np.nan)
            if not abs(a / b - 1) < .01:
                continue
            r = (a + b) / 2
        for d in [q for q in ds if 2 <= ordn(e) - ordn(q) <= 6]:
            x, i = g[d], ds.index(d)
            first = x.index[0]
            if first < BACK or x.m.values[-1] < 909:          # the source's last day for a stock can stop before the 15:10 sale
                continue
            y = sp.iloc[first - BACK:first + len(x)]          # the 90 candles before the open, then the day
            prev = g[ds[i - 1]] if i else x[:0]
            full = len(prev) >= 300
            a = opt[e][(opt[e].d == d) & ((opt[e].strike / (x.o.values[0] * r) - 1).abs() < NEAR)]
            cs = []
            for (k, t), q in a.groupby(["strike", "option_type"]):
                p, v = np.full((NM, 4), -1, np.int32), np.zeros(NM, np.int64)
                p[q.m.values - OPEN] = np.rint(q[["open", "high", "low", "close"]].values * 100).astype(np.int32)
                v[q.m.values - OPEN] = q.volume.values
                cs.append((float(k), int(t == "PE"), p, v))
            rows.append(dict(s=s, d=d, e=e, dte=ordn(e) - ordn(d), m=y.m.values.astype(np.int32), x=np.rint(y[["o", "h", "l", "c"]].values * r * 100).astype(np.int32),
                             ph=prev.h.max() * r if full else np.nan, pl=prev.l.min() * r if full else np.nan, cs=cs, r=r))
    return rows


def main():
    os.makedirs(OUT, exist_ok=True)
    names = sorted({os.path.basename(f)[:-19] for f in glob.glob(f"{RAW}/opt/*.parquet")})
    with mp.Pool(4) as pool:
        rows = [r for y in pool.imap(one, names) for r in y]
    rows.sort(key=lambda r: (r["d"], r["s"]))
    con = [(i, k, pe) for i, r in enumerate(rows) for k, pe, _, _ in r["cs"]]
    np.savez(f"{OUT}/STOCKS.npz", s=np.array([r["s"] for r in rows]), d=np.array([r["d"] for r in rows]), e=np.array([r["e"] for r in rows]), dte=np.array([r["dte"] for r in rows]),
             ph=np.array([r["ph"] for r in rows]), pl=np.array([r["pl"] for r in rows]), scale=np.array([r["r"] for r in rows]), d0=np.cumsum([0] + [len(r["m"]) for r in rows]),    # a stock-day's rows start here; its own first minute is BACK rows later
            
             back=BACK, m=np.concatenate([r["m"] for r in rows]), x=np.concatenate([r["x"] for r in rows]), con=np.array(con), c0=np.cumsum([0] + [len(r["cs"]) for r in rows]))
    np.save(f"{OUT}/STOCKS_p.npy", np.stack([p for r in rows for _, _, p, _ in r["cs"]]))
    np.save(f"{OUT}/STOCKS_v.npy", np.stack([v for r in rows for _, _, _, v in r["cs"]]))
    print(len(names), "stocks", len(rows), "stock-days", rows[0]["d"], rows[-1]["d"], len(con), "contract-days", len({r["e"] for r in rows}), "expiries")


if __name__ == "__main__":
    main()
