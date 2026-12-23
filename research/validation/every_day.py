"""Section 9: every day v23.2 could have traded in 2017-2020.   python -I every_day.py <store used before> <raw> <folder written by newdata.py nifty> <out.json>

The archive has NIFTY options near a month-end expiry only. The other days are priced here by the formula of test 3.1
(regimes.modelled), which is first compared with the archive on the days that have both. Formula prices check the real
result: they decide nothing, and nothing may be tuned on them. Prints shares of the premium, no rupees.
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import account as A  # noqa: E402
import engine as E  # noqa: E402
import newdata as D  # noqa: E402
import regimes as R  # noqa: E402

WEEKLY = "2019-02-11"            # NIFTY's first weekly options: until then v23.2 had only the month-end ones


def week(t):
    return (pd.to_datetime(t.date) - pd.Timestamp("1970-01-05")).dt.days.values // 7


def formula(store, raw):
    keep = []
    R.modelled(E.Store(store), raw, R.daily(raw + "/vix"), keep, **D.REAL)
    t = pd.DataFrame(keep, columns=["date", "entry", "exit"])
    t["net"] = E.net(t.entry.values, t.exit.values, E.SLIP, 65) / (t.entry * 65)
    return t


def row(t):
    """Chance: whole weeks resampled. Deepest fall of one lot, in average premiums."""
    t = t.sort_values("date")
    p, z = D.chance(t.net.values, week(t))
    c = np.r_[0, (t.net * t.entry).cumsum()]
    return dict(trades=len(t), win_rate=round(100 * float((t.net > 0).mean()), 1), average_pct=round(100 * float(t.net.mean()), 2), pf=round(float(E.pf((t.net * t.entry).values)), 2),
                chance_it_makes_money=round(p, 3), range_pct=[round(100 * v, 2) for v in z], deepest_fall_premiums=round(float((np.maximum.accumulate(c) - c).max() / t.entry.mean()), 2))


def account(t, sessions, start):
    t = t.sort_values("date").reset_index(drop=True)
    k = A.walk(t.entry.values, t.exit.values, week(t), np.searchsorted(np.union1d(sessions, t.date.values.astype(str)), t.date.values.astype(str)), start, True, np.zeros(len(t)))
    return dict(change_pct=round(100 * float(k[0] / start - 1), 1), deepest_fall_pct=round(100 * float(k[1]), 1), halted_on=t.date[k[2]] if k[2] >= 0 else None)


def main(store, raw, folder, out):
    N = pd.read_csv(folder + "/N.csv", dtype={"date": str})
    sessions = np.loadtxt(folder + "/sessions.txt", dtype=str)
    F = formula(store, raw)
    F = F[(F.date >= "2017") & (F.date <= sessions[sessions < "2020-12-29"][-1])]
    both = F.merge(N[["date", "net"]], on="date", suffixes=("", "_real"))
    miss = F[(F.date >= WEEKLY) & ~F.date.isin(N.date)]
    r = {"days with both prices": {k: dict(days=len(t), real_pct=round(100 * float(t.net_real.mean()), 2), formula_pct=round(100 * float(t.net.mean()), 2), correlation=round(float(np.corrcoef(t.net, t.net_real)[0, 1]), 2))
                                   for k, t in (("2017-2020", both), ("2019-2020", both[both.date >= "2019"]))},
         "the missing days, formula": row(miss)}
    for name, first in (("2 years, 2019-2020", "2019"), ("4 years, 2017-2020", "2017")):
        real = N[N.date >= first]
        full = pd.concat([real[["date", "entry", "exit", "net"]], miss[["date", "entry", "exit", "net"]]])
        r[name] = {"real only": row(real), "with the missing days": row(full), "account, real only": account(real, sessions, 155_000.0), "account, with the missing days": account(full, sessions, 155_000.0)}
    w, block = D.nearest(store)
    p, z = D.chance(np.r_[w, N.net, miss.net], np.r_[block, 9_000_000 + week(N), 9_000_000 + week(miss)])
    r["the 775 nearest to the live trade, the real new ones and the missing days"] = dict(trades=len(w) + len(N) + len(miss), chance_it_makes_money=round(p, 3), range_pct=[round(100 * v, 2) for v in z])
    with open(out, "w") as fh:
        json.dump(r, fh, indent=1)
    print(json.dumps(r, indent=1))
    return N, miss


if __name__ == "__main__":
    main(*sys.argv[1:])
