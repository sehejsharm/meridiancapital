"""The 50 stocks' closes and volumes on NIFTY's own minutes: (stock, day, minute from 09:15), NaN where the stock did not trade."""
import duckdb, numpy as np, os, sys, time
from concurrent.futures import ThreadPoolExecutor
R = "/lab/val/raw/stk"; t0 = time.time()
names = sorted(f[:-4] for f in os.listdir(R) if f.endswith(".csv"))
con = duckdb.connect(); con.execute("SET threads=2")
days = [r[0] for r in con.execute("SELECT DISTINCT strftime(date,'%Y-%m-%d') FROM read_csv('/lab/val/raw/idx1m/NIFTY 50_minute.csv', columns={'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'}, header=true) ORDER BY 1").fetchall()]
dn = {d: i for i, d in enumerate(days)}
C = np.full((len(names), len(days), 375), np.nan, np.float32); V = np.zeros_like(C)
def one(i):
    c = duckdb.connect(); c.execute("SET threads=1")
    x = c.execute(f"SELECT strftime(date,'%Y-%m-%d') d, (hour(date)*60+minute(date)-555)::INT m, close c, volume v FROM read_csv('{R}/{names[i]}.csv', columns={{'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'}}, header=true)").fetchnumpy()
    d = np.array([dn.get(a, -1) for a in x["d"].tolist()]); m = x["m"]; k = (d >= 0) & (m >= 0) & (m < 375)
    C[i, d[k], m[k]] = x["c"][k]; V[i, d[k], m[k]] = x["v"][k]
    return names[i], int(k.sum()), x["d"][0], x["d"][-1]
with ThreadPoolExecutor(2) as ex: L = list(ex.map(one, range(len(names))))
np.savez("/lab/val/stk.npz", names=np.array(names), days=np.array(days), C=C, V=V)
for l in L: print(*l, end=" | ")
print(); print("stock-days", (np.isfinite(C).sum(2) > 300).sum(0)[[0, 600, 1200, 1600, 2000, 2400, -1]], days[0], days[-1], len(days), round(time.time() - t0), "s")
