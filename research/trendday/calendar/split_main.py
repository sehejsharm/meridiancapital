"""The main test of 24 December by weekday, costs exactly as judged"""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "/lab/v26")
from opn import *
a = pd.read_pickle(HF + "v26/dte2.pkl"); w = pd.to_datetime(a.date).dt.dayofweek; J = a["where"] == "unseen"; N = a.sym == "NIFTY"
def r(nm, x): c, z = chance(x.p.values, WK(x.date.values)); print(f"  {nm:52s} {len(x):4d}  {100*x.p.mean():+5.2f}%  ({100*z[0]:+.1f} to {100*z[1]:+.1f})  pf {E.pf(x.n.values):.2f}  {c:6.1%}")
print("main test"); r("all", a[J]); r("Monday and Tuesday", a[J & (w <= 1)]); r("Wednesday to Friday", a[J & w.isin([2, 3, 4])]); r("without the special weekend sessions", a[J & (w <= 4)]); print("  weekend trades:", a[J & (w > 4)][["date", "sym", "p"]].round(3).to_string(index=False, header=False).replace("\n", "; "))
r("NIFTY, Monday and Tuesday", a[J & N & (w <= 1)]); r("NIFTY, Wednesday to Friday", a[J & N & w.isin([2, 3, 4])])
print("every trade, judged and open"); r("Monday and Tuesday", a[w <= 1]); r("Wednesday to Friday", a[w.isin([2, 3, 4])]); r("NIFTY, Monday and Tuesday", a[N & (w <= 1)]); r("NIFTY, Wednesday to Friday", a[N & w.isin([2, 3, 4])]); r("NIFTY, Wednesday to Friday, before Sep 2025", a[N & w.isin([2, 3, 4]) & (a.date < "2025-09-01")]); r("NIFTY, Wednesday to Friday, since Sep 2025", a[N & w.isin([2, 3, 4]) & (a.date >= "2025-09-01")])
g = np.random.default_rng(4); k = w <= 4; x, l = a[k].p.values, w[k].isin([2, 3, 4]).values; d = x[~l].mean() - x[l].mean(); s = np.array([(lambda q: x[~q].mean() - x[q].mean())(g.permutation(l)) for _ in range(20000)]); print(f"  difference {100*d:.1f}% a trade; shuffled trades give that much either way in {np.mean(np.abs(s) >= d):.2%}")
