"""Do the new option prices (Kaggle) agree with the ones used before? NIFTY's nearest weekly expiry, minute by minute, strikes within 300 points of the index, days both have. Open days only (from 24 May 2021)."""
import sys, numpy as np, duckdb
SP = "/lab"; y = int(sys.argv[1])
z = np.load(SP + "/val/store_all/NIFTY.npz"); B, days = z["blocks"], z["days"].astype(str); p = np.load(SP + "/val/store_all/NIFTY_p.npy", mmap_mode="r"); dord = z["dord"]
c = duckdb.connect(); c.execute("SET threads=1")
have = [r[0] for r in c.execute(f"SELECT DISTINCT date::varchar FROM '{SP}/fresh/kg_mirror/nifty_options_{y}.parquet' ORDER BY 1").fetchall()]; pick = [d for d in have if d in set(days) and d >= "2021-05-24"][::int(sys.argv[2])]
n = same = near = 0; rel = []; miss = 0; bad = []
for d in pick:
    q = c.execute(f"""SELECT strptime(regexp_extract(symbol,'^NIFTY(\\d\\d[A-Z]{{3}}\\d\\d)',1),'%d%b%y')::date::varchar e, regexp_extract(symbol,'^NIFTY\\d\\d[A-Z]{{3}}\\d\\d(\\d+)',1)::int k, (right(symbol,2)='PE')::int r, (hour(time)*60+minute(time)-555)::int m, close c
        FROM '{SP}/fresh/kg_mirror/nifty_options_{y}.parquet' WHERE date='{d}' AND hour(time)*60+minute(time) BETWEEN 555 AND 929 AND close>0""").fetchnumpy()
    i = int(np.flatnonzero(days == d)[0]); e = np.unique(np.array(q["e"].tolist()))
    if len(e) != 1: continue
    dte = int((np.datetime64(e[0]) - np.datetime64(d)).astype(int)); b = [x for x in B if x[0] == i and x[2] == dte]
    if not b: miss += 1; continue
    b = b[0]; k0, nk, first, step = int(b[3]), int(b[4]), int(b[5]), 50; s = (q["k"] - k0) // step; ok = (s >= 0) & (s < nk) & ((q["k"] - k0) % step == 0)
    mid = z["ohlc"][z["day"] == i][:, 3].mean() / 100; ok &= np.abs(q["k"] - mid) <= 300; a = np.asarray(p[first:first + 2 * nk, :, 3])[2 * s[ok] + q["r"][ok], q["m"][ok]] / 100.0; v = q["c"][ok]; g = a > 0; a, v = a[g], v[g]
    n += len(a); same += int((np.abs(a - v) < .006).sum()); near += int((np.abs(a / v - 1) <= .01).sum()); r = np.abs(a / v - 1); rel.append(r[::7]); 
    if np.median(r) > .01: bad.append((d, round(float(np.median(r)), 3)))
r = np.concatenate(rel) if rel else np.array([np.nan]); print(f"{y}: {len(pick)} days, expiry not in the old store on {miss} | {n:,} minute prices in both | identical {100*same/max(n,1):.1f}% | within 1% {100*near/max(n,1):.1f}% | middle gap {100*np.median(r):.2f}%, 99th percentile {100*np.quantile(r,.99):.1f}% | days with a middle gap over 1%: {bad[:6]} ({len(bad)})")
