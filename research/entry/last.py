import sys, json, glob; sys.path.insert(0, "/lab/val")
from entry import *
import armed as M
V = vix(); ds = sorted(V); eve = lambda d: V[ds[bisect.bisect_left(ds, d) - 1]]; print("India VIX, last closes:", {d: V[d] for d in ds[-6:]})
rows = {r["day"]: r for f in sorted(glob.glob(VAL + "/own/*.json")) for r in json.load(open(f)) if r["program"] and r["program"]["x"] is not None}
R = [r for d, r in sorted(rows.items()) if "2019" <= d <= "2020-12-28"]
for tag, Q in (("v24", R), ("with the rule", [r for r in R if eve(r["day"]) > 12])):
    e = 155000 + np.r_[0, np.cumsum([M.share(r) * r["program"]["e"] * 65 for r in Q])]; p = np.maximum.accumulate(e); print(f"one lot from 1,55,000 in 2019-2020, {tag}: {len(Q)} trades, deepest fall {100*((p-e)/p).max():.1f}%, end {100*(e[-1]/155000-1):+.0f}%")
sd = 24.4 * 1.047
for nm, m in (("like the years it was tuned on, 4.4%", 4.4), ("like these 268 days, 1.6%", 1.62)):
    k = next((k for k in range(0, 4000) if (234 * 1.62 + k * m) / (234 + k) >= 1.645 * sd / (234 + k) ** .5), None); print("new trades until 95%, if they go", nm, ":", k)
T = pd.read_pickle(VAL + "/judge.pkl"); x = T[(T.set.isin(["NIFTY tuned", "NIFTY new"])) & (T.date >= "2026")]; print("2026: v24 trades", len(x), "with the rule", (x.vix > 12).sum(), "over", x.date.min(), x.date.max())
q = T[T.set.isin(["NIFTY tuned", "NIFTY new"])]; f = lambda n: (np.maximum.accumulate(np.r_[0, np.cumsum(n)])[1:] - np.cumsum(n)).max(); y = q.sort_values("date"); a, b = y.n.values, y.n[y.vix > 12].values; print(f"all 881: v24 {len(a)} trades pf {E.pf(a):.2f}, with the rule {len(b)} trades pf {E.pf(b):.2f}, profit {100*b.sum()/a.sum():.0f}%, worst fall {100*f(b)/f(a):.0f}% of v24's")
