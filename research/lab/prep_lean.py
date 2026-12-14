"""Builds the trades: the v16 backtest's entries and, for each, every minute after entry until 15:24 of the held
contract and of the NIFTY index, with the contract's Black-Scholes IV / delta / gamma / theta / vega at each minute's
close. Read straight from the source's per-expiry files, one contract at a time. Real data only.

    python -I prep_lean.py <hf dir> <out.pkl> <lab dir> <start day> <end day>

Entry: first 1-minute close outside the previous 90 closes' channel between 10:15 and 14:00; 2 strikes ITM; nearest
expiry 2-6 calendar days away among the expiry files 0-8 days ahead with rows on that day; premium <= 600.
"""
import sys, os, glob, math, pickle
from datetime import datetime, date
import numpy as np, pandas as pd
sys.path.insert(0, sys.argv[3])
import bs_greeks as G

HF, OUT, START, END = sys.argv[1], sys.argv[2], sys.argv[4], sys.argv[5]
LB, S_HM, CUT, OFF, DMIN, DMAX, PMAX, MAX_DTE, BAND = 90, "10:15", "14:00", -2, 2, 6, 600.0, 8, 500
if len(sys.argv) > 6:
    DMIN, DMAX = int(sys.argv[6]), int(sys.argv[7])

idx = pd.read_parquet(HF + "/index_NIFTY.parquet")
idx = idx[(idx.trading_day >= START) & (idx.trading_day <= END)].copy()
idx["hm"] = idx.timestamp.dt.strftime("%H:%M")
idx["ts"] = idx.timestamp.dt.strftime("%Y-%m-%d %H:%M")
idx = idx.drop_duplicates("ts", keep="last").sort_values("ts")
sess = idx[(idx.hm >= "09:15") & (idx.hm <= "15:30")]
day_lo, day_hi = sess.groupby("trading_day").low.min().to_dict(), sess.groupby("trading_day").high.max().to_dict()
ix = idx[(idx.hm >= "09:15") & (idx.hm <= "15:29")]
c = ix.close.to_numpy(float); d = ix.trading_day.to_numpy(); hm = ix.hm.to_numpy()
ixo, ixh, ixl = ix.open.to_numpy(float), ix.high.to_numpy(float), ix.low.to_numpy(float)
s = pd.Series(c); hi = s.shift(1).rolling(LB).max().to_numpy(); lo = s.shift(1).rolling(LB).min().to_numpy()

files = {os.path.basename(f)[:10]: f for f in glob.glob(HF + "/options/*.parquet")}
_days: dict = {}


def days_of(exp):
    if exp not in _days:
        _days[exp] = set(pd.read_parquet(files[exp], columns=["trading_day"]).trading_day.unique())
    return _days[exp]


def quoted(day):
    out = []
    for exp in files:
        dte = (pd.Timestamp(exp) - pd.Timestamp(day)).days
        if 0 <= dte <= MAX_DTE and day in days_of(exp):
            out.append(exp)
    return out


def greeks_at(prem, spot, strike, day, t_hm, exp, right):
    now = datetime.fromisoformat(f"{day}T{t_hm}:00")
    T = G.years_to_expiry(now, date.fromisoformat(exp))
    g = G.greeks(prem, spot, strike, T, right)
    if g is None:
        return (math.nan,) * 5 + (T,)
    return (g.iv, g.delta, g.gamma, g.theta, g.vega, T)


trades, decided = [], set()
for i in range(len(c)):
    day = d[i]
    if day in decided or not (S_HM <= hm[i] < CUT) or np.isnan(hi[i]):
        continue
    right = "CE" if c[i] > hi[i] else "PE" if c[i] < lo[i] else None
    if right is None:
        continue
    decided.add(day)
    window = sorted(e for e in quoted(day) if DMIN <= (pd.Timestamp(e) - pd.Timestamp(day)).days <= DMAX)
    if not window:
        continue
    exp = window[0]
    dte = (pd.Timestamp(exp) - pd.Timestamp(day)).days
    atm = int(math.floor(c[i] / 50 + 0.5) * 50)
    strike = atm + OFF * 50 if right == "CE" else atm - OFF * 50
    if not (day_lo[day] - BAND <= strike <= day_hi[day] + BAND):
        continue
    x = pd.read_parquet(files[exp], filters=[("trading_day", "=", day), ("strike", "=", strike), ("option_type", "=", right)])
    if x.empty:
        continue
    x["hm"] = x.timestamp.dt.strftime("%H:%M")
    x = x.drop_duplicates("hm", keep="last").sort_values("hm")
    px = dict(zip(x.hm, zip(x.open, x.high, x.low, x.close, x.volume, x.open_interest)))
    if hm[i] not in px:
        continue
    entry = float(px[hm[i]][3])
    if entry > PMAX:
        continue
    dayidx = np.where(d == day)[0]
    spot_by = {hm[j]: (ixo[j], ixh[j], ixl[j], c[j]) for j in dayidx}
    rows, lastc = [], entry
    for j in dayidx:
        t = hm[j]
        if t <= hm[i] or t > "15:24":
            continue
        if t in px:
            o, h, l, cc, vol, oi = px[t]; lastc = cc; filled = False
        else:
            o = h = l = cc = lastc; vol, oi = 0.0, math.nan; filled = True
        so, sh, sl, sc = spot_by[t]
        iv, de, ga, th, ve, T = greeks_at(float(cc), float(sc), strike, day, t, exp, right)
        rows.append((t, float(o), float(h), float(l), float(cc), float(so), float(sh), float(sl), float(sc),
                     iv, de, ga, th, ve, T, float(vol), float(oi) if oi == oi else math.nan, filled))
    if len(rows) < 5:
        continue
    e_iv, e_de, e_ga, e_th, e_ve, e_T = greeks_at(entry, float(c[i]), strike, day, hm[i], exp, right)
    cols = list(zip(*rows))
    tr = {"d": day, "expiry": exp, "dte": dte, "right": right, "strike": strike, "ehm": hm[i], "entry": entry,
          "entry_spot": float(c[i]), "entry_iv": e_iv, "entry_delta": e_de, "entry_gamma": e_ga,
          "entry_theta": e_th, "entry_vega": e_ve, "entry_T": e_T,
          "channel_high": float(hi[i]), "channel_low": float(lo[i])}
    names = ["hm", "o", "h", "l", "c", "so", "sh", "sl", "sc", "iv", "delta", "gamma", "theta", "vega", "T", "vol", "oi", "filled"]
    for n_, col in zip(names, cols):
        tr[n_] = np.array(col, dtype=object if n_ == "hm" else (bool if n_ == "filled" else float))
    pre = [j for j in dayidx if hm[j] <= hm[i]]
    tr["pre_hm"] = np.array([hm[j] for j in pre], dtype=object)
    tr["pre_sc"] = np.array([c[j] for j in pre], dtype=float)
    trades.append(tr)
with open(OUT, "wb") as fh:
    pickle.dump(trades, fh)
print("trades", len(trades), trades[0]["d"], "->", trades[-1]["d"])
