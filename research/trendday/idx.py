"""Real one-minute index prices as (day, minute) tables, 2015 to 2026. Minute k is the candle that starts at 09:15 + k and is known at its close.
DESIGN marks the days that may be looked at: everything except the days the main test is judged on."""
import sys, os, bisect, calendar; sys.path.insert(0, "/lab/val")
from datetime import date
import numpy as np, pandas as pd, duckdb
from entry import vix
VAL = "/lab/val"
def table(q, cols=("o", "h", "l", "c")):
    days = np.unique(np.array(q["d"].tolist())); di = np.searchsorted(days, np.array(q["d"].tolist())); k = q["m"].astype(int) - 555; ok = (k >= 0) & (k < 375); T = {}
    for a in cols: A = np.full((len(days), 375), np.nan); A[di[ok], k[ok]] = q[a][ok]; T[a] = A
    return days, T
def nifty():
    c = duckdb.connect(); q = c.execute(f"""SELECT strftime(date,'%Y-%m-%d') d,(hour(date)*60+minute(date))::INT m,open o,high h,low l,close c FROM read_csv('{VAL}/raw/idx1m/NIFTY 50_minute.csv',
        columns={{'date':'TIMESTAMP','open':'DOUBLE','high':'DOUBLE','low':'DOUBLE','close':'DOUBLE','volume':'BIGINT'}},header=true) WHERE date<'2020-12-29' ORDER BY date""").fetchnumpy()
    d1, A = table(q); z = np.load(VAL + "/store_all/NIFTY.npz"); dd = z["days"].astype(str); day = np.array(z["day"]); x = z["ohlc"] / 100.0; d2, B = table(dict(d=dd[day], m=z["m"], o=x[:, 0], h=x[:, 1], l=x[:, 2], c=x[:, 3]))
    k = d2 >= "2020-12-29"; days = np.r_[d1, d2[k]]; return days, {a: np.vstack([A[a], B[a][k]]) for a in A}
def other(sym):
    z = np.load(VAL + f"/store_all/{sym}.npz"); dd = z["days"].astype(str); x = z["ohlc"] / 100.0; return table(dict(d=dd[np.array(z["day"])], m=z["m"], o=x[:, 0], h=x[:, 1], l=x[:, 2], c=x[:, 3]))
def judged(days):
    """The 268 trades' days: 2-6 days before a month-end expiry in 2017-2020, all of 29 Dec 2020 to 23 May 2021, all after 27 May 2026."""
    tr = set(days); j = ((days >= "2020-12-29") & (days < "2021-05-24")) | (days > "2026-05-27")
    od = np.array([date.fromisoformat(d).toordinal() for d in days])
    for y in range(2017, 2021):
        for mo in range(1, 13):
            q = date(y, mo, calendar.monthrange(y, mo)[1])
            while q.weekday() != 3: q = date.fromordinal(q.toordinal() - 1)
            while q.isoformat() not in tr and q.toordinal() > date(y, mo, 1).toordinal(): q = date.fromordinal(q.toordinal() - 1)
            j |= (q.toordinal() - od >= 2) & (q.toordinal() - od <= 6)
    return j
class Idx:
    def __init__(s, days, T, min_minutes=300):
        full = np.isfinite(T["c"]).sum(1) >= min_minutes; s.days = days[full]; s.T = {a: pd.DataFrame(v[full].T).ffill().to_numpy().T for a, v in T.items()}
        s.c, s.o, s.h, s.l = s.T["c"], s.T["o"], s.T["h"], s.T["l"]; s.n = len(s.days); s.first = s.o[:, 0]; s.last = s.c[:, 374]; s.pc = np.r_[np.nan, s.last[:-1]]
        s.judged = judged(s.days); s.year = np.array([d[:4] for d in s.days]); V = vix(); ds = sorted(V); s.vix = np.array([V[ds[max(0, bisect.bisect_left(ds, d) - 1)]] if d > ds[0] else np.nan for d in s.days])
        s.period = np.where(s.days < "2018", 0, np.where(s.days < "2021-05-24", 1, np.where(s.days < "2024-03-22", 2, 3))); s.wk = np.array([(date.fromisoformat(d).toordinal() - 1) // 7 for d in s.days])
        a = np.abs(s.c / s.pc[:, None] - 1); s.typ = pd.DataFrame(a).shift(1).rolling(14).mean().to_numpy(); b = np.abs(s.c / s.first[:, None] - 1); s.typo = pd.DataFrame(b).shift(1).rolling(14).mean().to_numpy()
    def fwd(s, k, end=354):                                                      # bought at the close of the minute after k, sold at the close of 15:09
        return s.c[:, end] / s.c[:, k + 1] - 1
def tstat(x): x = x[np.isfinite(x)]; return x.mean() / x.std(ddof=1) * len(x) ** .5 if len(x) > 5 else np.nan
