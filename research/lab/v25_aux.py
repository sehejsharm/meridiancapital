"""v25 auxiliary series: information the exits have never used, aligned to each trade's minutes (entry minute first,
then every minute in t["hm"]); real data only, from the same per-expiry option files and index files as prep_lean.

  bnf, snx        BANKNIFTY and SENSEX index closes (forward-filled); bnf_pre: BANKNIFTY's 60 closes before entry
  ce, pe          the at-the-money (nearest 50 to NIFTY's close) call and put closes, same expiry as the trade
  basis           synthetic future (strike + call - put at the money) minus NIFTY's close: the futures premium
  iv_ce, iv_pe    Black-Scholes IV of those two options
  oi_up, oi_dn    open interest of calls at the five strikes above NIFTY and of puts at the five strikes below
                  (resistance and support being written); oi_ce, oi_pe: calls / puts within +-250 points
  opp             the opposite right at the trade's strike (the put for a call trade), close

    MERIDIAN_LAB_DATA=<dir with index_NIFTY.parquet and options/> python -I v25_aux.py <hfraw dir> OUT.pkl
"""
from __future__ import annotations

import math
import os
import pickle
import sys
from datetime import date, datetime

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import bs_greeks as G  # noqa: E402
import lab  # noqa: E402


def index_closes(path):
    x = pd.read_parquet(path, columns=["timestamp", "close", "trading_day"])
    x["hm"] = x.timestamp.dt.strftime("%H:%M")
    x = x.drop_duplicates(["trading_day", "hm"], keep="last")
    x = x[(x.hm >= "09:15") & (x.hm <= "15:29")]
    return {d: dict(zip(g.hm, g.close.astype(float))) for d, g in x.groupby("trading_day")}


def ffill_at(series: dict, hms, start=None):
    out, last = [], start
    keys = sorted(series)
    j = 0
    for t in hms:
        while j < len(keys) and keys[j] <= t:
            last = series[keys[j]]
            j += 1
        out.append(np.nan if last is None else last)
    return np.array(out, dtype=float)


def iv(prem, spot, strike, day, hm, exp, right):
    if not (prem == prem and spot == spot) or prem <= 0:
        return np.nan
    T = G.years_to_expiry(datetime.fromisoformat(f"{day}T{hm}:00"), date.fromisoformat(exp))
    g = G.greeks(float(prem), float(spot), float(strike), T, right)
    return np.nan if g is None else float(g.iv)


def main():
    hf, out = sys.argv[1], sys.argv[2]
    trades = lab.load()
    bnf = index_closes(os.path.join(hf, "index", "BANKNIFTY.parquet"))
    snx = index_closes(os.path.join(hf, "index", "SENSEX.parquet"))
    res = {}
    for n, t in enumerate(trades):
        d, exp, right, K = t["d"], t["expiry"], t["right"], int(t["strike"])
        hms = [t["ehm"]] + list(t["hm"])
        spot = np.array([t["entry_spot"]] + [float(x) for x in t["sc"]])
        b = bnf.get(d, {})
        a = dict(bnf=ffill_at(b, hms), snx=ffill_at(snx.get(d, {}), hms),
                 bnf_pre=np.array([b[h] for h in sorted(b) if h <= t["ehm"]][-61:], dtype=float))
        x = pd.read_parquet(os.path.join(hf, "options", "NIFTY", exp + ".parquet"),
                            columns=["timestamp", "close", "open_interest", "strike", "option_type"],
                            filters=[("trading_day", "=", d)])
        x["hm"] = x.timestamp.dt.strftime("%H:%M")
        x = x.drop_duplicates(["strike", "option_type", "hm"], keep="last")
        close, oi = {}, {}
        for (k, r), g in x.groupby(["strike", "option_type"]):
            g = g.sort_values("hm")
            close[(int(k), r)] = ffill_at(dict(zip(g.hm, g.close.astype(float))), hms)
            oi[(int(k), r)] = ffill_at(dict(zip(g.hm, g.open_interest.astype(float))), hms)
        m = len(hms)
        ce, pe, basis, ivc, ivp = (np.full(m, np.nan) for _ in range(5))
        oi_up, oi_dn, oi_ce, oi_pe, opp = (np.full(m, np.nan) for _ in range(5))
        nan = np.full(m, np.nan)
        for j in range(m):
            s = spot[j]
            atm = int(math.floor(s / 50 + 0.5) * 50)
            c_, p_ = close.get((atm, "CE"), nan)[j], close.get((atm, "PE"), nan)[j]
            ce[j], pe[j] = c_, p_
            basis[j] = atm + c_ - p_ - s
            ivc[j] = iv(c_, s, atm, d, hms[j], exp, "CE")
            ivp[j] = iv(p_, s, atm, d, hms[j], exp, "PE")
            up = [atm + 50 * i for i in range(1, 6)]
            dn = [atm - 50 * i for i in range(1, 6)]
            oi_up[j] = np.nansum([oi.get((k, "CE"), nan)[j] for k in up])
            oi_dn[j] = np.nansum([oi.get((k, "PE"), nan)[j] for k in dn])
            near = range(atm - 250, atm + 251, 50)
            oi_ce[j] = np.nansum([oi.get((k, "CE"), nan)[j] for k in near])
            oi_pe[j] = np.nansum([oi.get((k, "PE"), nan)[j] for k in near])
            opp[j] = close.get((K, "PE" if right == "CE" else "CE"), nan)[j]
        a.update(ce=ce, pe=pe, basis=basis, iv_ce=ivc, iv_pe=ivp, oi_up=oi_up, oi_dn=oi_dn, oi_ce=oi_ce,
                 oi_pe=oi_pe, opp=opp)
        res[d] = a
        if n % 50 == 0:
            print(f"  {n}/{len(trades)} {d}", flush=True)
    pickle.dump(res, open(out, "wb"))
    print("done", len(res), flush=True)


if __name__ == "__main__":
    main()
