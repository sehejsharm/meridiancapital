"""Store of NIFTY's own one-minute option prices, January 2017 to December 2020 (research only).

    python -I nifty_old.py <folder with the two zip files of Zenodo record 10899828> <store dir>

Monthly expiries only: the archive has no weekly contracts and no January 2018. Its index candles carry the minute they end in, its
option candles the minute they start in; put-call parity confirms both in all 47 months. Same layout as store.py.

Two faults in the archive are repaired: on 2020-02-25 at 12:44 the open of 37 February 2020 options is stored divided by 100 (off the Rs 0.05 grid), and
the April 2017 files mix in the March contract up to its expiry on 30 March 2017, so those rows are left out."""
import io
import os
import re
import sys
import zipfile
from datetime import date
from multiprocessing import Pool

import numpy as np
import pandas as pd

RAW, OUT = (sys.argv + ["", ""])[1:3]
OPEN, NM, STEP, BAND, FAR = 555, 375, 50, 500, 45    # strikes within 500 points of the day's range, up to 45 days to expiry
ordn = lambda s: date.fromisoformat(s).toordinal()  # noqa: E731


def leaves(b, chain):
    z = zipfile.ZipFile(b)
    for i in z.infolist():
        if i.is_dir():
            continue
        if i.filename.lower().endswith(".zip"):
            yield from leaves(io.BytesIO(z.read(i)), chain + [i.filename])
        else:
            yield chain, i.filename.split("/")[-1], z.read(i)


def contract(name):
    b = name.rsplit(".", 1)[0]
    a = re.fullmatch(r"(CE|PE) ?(\d{4,5})", b, re.I)
    if a:
        return int(a[2]), a[1].upper()
    a = re.fullmatch(r"NIFTY(?:\d{2}[A-Z]{3}\d{2})?(\d{4,5})(CE|PE)", b, re.I)
    return int(a[1]), a[2].upper()


def month(job):
    """One expiry month: its rows as arrays (day, minute, strike, put, o, h, l, c, v), and its last day."""
    x = []
    for (k, r), d in job.items():
        q = pd.read_csv(io.BytesIO(d), header=None).iloc[:, 1:8].set_axis(list("dtohlcv"), axis=1)
        q["k"], q["r"] = k, int(r == "PE")
        x.append(q)
    x = pd.concat(x, ignore_index=True)
    x["d"] = x.d.str.replace("/", "-")
    x["m"] = x.t.str[:2].astype(int) * 60 + x.t.str[3:5].astype(int)
    e = x.d.max()
    left = (pd.Timestamp(e) - pd.to_datetime(x.d)).dt.days
    x = x[(x.m >= OPEN) & (x.m < OPEN + NM) & (left <= FAR) & (x.v > 0)]
    if e == "2017-04-27":
        x = x[x.d > "2017-03-30"]
    bad = (x.d == "2020-02-25") & (x.m == 764) & (e == "2020-02-27") & (x.c > 50 * x.o)
    x.loc[bad, "o"] = (x.o[bad] * 100).round(2)
    x.loc[bad, "l"] = x.loc[bad, ["o", "c"]].min(axis=1)
    p = x[["o", "h", "l", "c"]].values * 20
    assert np.abs(p - np.rint(p)).max() < 1e-6, "a price off the Rs 0.05 grid"
    assert not bad.any() or (x.o[bad] <= x.h[bad] + 1e-9).all()
    return e, x.drop(columns="t")


def index():
    x = []
    for _, name, d in leaves(f"{RAW}/spot.zip", []):
        if name.upper() == "NIFTY.CSV":
            x.append(pd.read_csv(io.BytesIO(d), header=None).iloc[:, 1:7].set_axis(list("dtohlc"), axis=1))
    x = pd.concat(x)
    x["d"] = x.d.str.replace("/", "-")
    x["m"] = x.t.str[:2].astype(int) * 60 + x.t.str[3:5].astype(int) - 1
    return x[(x.m >= OPEN) & (x.m <= OPEN + NM)].sort_values(["d", "m"])


def main():
    os.makedirs(OUT, exist_ok=True)
    ix = index()
    n = ix.groupby("d").d.transform("size")
    ix = ix[n >= 300]                                    # leaves out the one-hour Diwali sessions and one broken day
    days = np.unique(np.array(ix.d.tolist()))
    dn = {d: i for i, d in enumerate(days)}
    lo, hi = ix.groupby("d").l.min(), ix.groupby("d").h.max()
    jobs = {}
    for year in leaves(f"{RAW}/opt.zip", []):
        chain, name, d = year
        q = jobs.setdefault((chain[0].split("/")[-1], chain[1]), {})
        q.setdefault(contract(name), d)                  # CSV and TXT copies are the same
    P, V, blocks, base = [], [], [], 0
    with Pool(4) as pool:
        for e, x in pool.imap(month, list(jobs.values())):
            for day, g in x.groupby("d"):
                if day not in dn:
                    continue
                k0, k1 = int(np.ceil((lo[day] - BAND) / STEP) * STEP), int(np.floor((hi[day] + BAND) / STEP) * STEP)
                s = (k1 - k0) // STEP + 1
                g = g[(g.k >= k0) & (g.k <= k1) & (g.k % STEP == 0)]
                p, v = np.full((s * 2, NM, 4), -1, np.int32), np.zeros((s * 2, NM), np.int32)
                c, m = ((g.k - k0) // STEP * 2 + g.r).values, g.m.values - OPEN
                p[c, m] = np.rint(g[["o", "h", "l", "c"]].values * 100).astype(np.int32)
                v[c, m] = np.minimum(g.v.values, 2_000_000_000)
                P.append(p)
                V.append(v)
                blocks.append((dn[day], ordn(e), ordn(e) - ordn(day), k0, s, base, 0))
                base += 2 * s
    np.savez(f"{OUT}/NIFTY.npz", days=days, dord=np.array([ordn(x) for x in days]), blocks=np.array(sorted(blocks), dtype=np.int64), day=np.array([dn[x] for x in ix.d], dtype=np.int32),
             m=ix.m.values.astype(np.int32), ohlc=np.rint(ix[["o", "h", "l", "c"]].values * 100).astype(np.int32), step=STEP, band=BAND)
    np.save(f"{OUT}/NIFTY_p.npy", np.concatenate(P))
    np.save(f"{OUT}/NIFTY_v.npy", np.concatenate(V))
    print("days", len(days), days[0], days[-1], "expiries", len(jobs), "contract-days", base)


if __name__ == "__main__":
    main()
