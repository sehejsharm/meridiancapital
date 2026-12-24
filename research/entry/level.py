"""How exact is the 12? One level at a time, on the tuned years, the other two markets, and the days judged."""
import sys; sys.path.insert(0, "/lab/val")
from entry import *
T = pd.read_pickle(VAL + "/judge.pkl"); G = {"NIFTY tuned": T.set == "NIFTY tuned", "SENSEX+BANKNIFTY": T.set.isin(["SENSEX", "BANKNIFTY"]), "NIFTY unseen": T.set.isin(["NIFTY new", "NIFTY 2017-20"])}
print("level  " + "   ".join(f"{g:>44s}" for g in G))
for a in (0, 9.6, 10.8, 11, 11.5, 12, 12.5, 13, 13.2, 14.4, 16):
    out = []
    for g, k in G.items(): x = T[k & (T.vix > a)]; b = T[k]; f = lambda n: (np.maximum.accumulate(np.r_[0, np.cumsum(n)])[1:] - np.cumsum(n)).max(); out.append(f"{len(x):4d} tr {100*x.p.mean():+5.2f}% profit {100*x.n.sum()/b.n.sum():4.0f}% fall {100*f(x.n.values)/f(b.n.values):4.0f}%")
    print(f"{a:5.1f}  " + "   ".join(f"{o:>44s}" for o in out))
x = T[T.set == "NIFTY tuned"]; y = x.date.str[:4]; print("\nby year, tuned: average v24 / with the rule / the trades left out")
for q in sorted(set(T.date.str[:4])):
    x = T[(T.date.str[:4] == q) & T.set.str.startswith("NIFTY")]; a, b = x[x.vix > 12], x[x.vix <= 12]; print(q, f"{len(x):4d} {100*x.p.mean():+5.2f}%  {len(a):4d} {100*a.p.mean() if len(a) else 0:+5.2f}%  left out {len(b):3d} {100*b.p.mean() if len(b) else 0:+6.2f}%")
