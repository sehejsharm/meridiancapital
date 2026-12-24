import sys, json; sys.path.insert(0, "/lab/val")
from entry import *
from newdata import chance
wk = lambda d: np.array([(date.fromisoformat(x) - date(1970, 1, 5)).days // 7 for x in d])
def day_trades(C, days, tag):
    f, g = C.entries(days=days); n, p, r = C.run(f, g, days); l = C.run(f, g, days, DIN=1); l2 = C.run(f, g, days, DIN=2); ev = C.evening()[0][days]; k = np.isfinite(p)
    return pd.DataFrame(dict(set=tag, date=C.date[days], n=n, p=p, late1=l[1], late=l2[1], nlate1=l[0], nlate=l2[0], vix=ev, entry=r["entry"], side=g))[k]
def main():
    A = Ctx(VAL + "/store_all", "NIFTY"); un = A.days[A.S.unseen[A.days]]; T = [day_trades(A, un, "NIFTY new")]
    old = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-05-27"); T.append(day_trades(old, old.days, "NIFTY tuned"))
    for s in ("SENSEX", "BANKNIFTY"): C = Ctx(VAL + "/store_all", s); T.append(day_trades(C, C.days, s))
    import os
    if os.path.exists(VAL + "/store_1720/NIFTY.npz"): C = Ctx(VAL + "/store_1720", "NIFTY"); d = C.days[C.date[C.days] < A.date[A.S.has][0]]; T.append(day_trades(C, d, "NIFTY 2017-20"))
    T = pd.concat(T, ignore_index=True); T.to_pickle(VAL + "/judge.pkl"); return T
def show(x, tag):
    if len(x) < 5: print(f"  {tag:34s} {len(x)} trades"); return
    c, z = chance(x.p.values, wk(x.date) + 1_000_000 * pd.factorize(x.set.str[:5])[0]); print(f"  {tag:34s} {len(x):4d} trades  average {100*x.p.mean():+5.2f}%  Rs {x.n.mean():+5.0f} a lot  pf {E.pf(x.n):.2f}  chance {100*c:.1f}%  range {100*z[0]:+.1f} to {100*z[1]:+.1f}")
if __name__ == "__main__":
    T = main(); q = T.vix > 12
    for nm, k in (("NIFTY new, Dec 2020 - May 2021", (T.set == "NIFTY new") & (T.date < "2021-06")), ("NIFTY new, Jun - Dec 2026", (T.set == "NIFTY new") & (T.date > "2026")), ("NIFTY new, both", T.set == "NIFTY new"), ("NIFTY 2017-20", T.set == "NIFTY 2017-20"), ("NIFTY, all unseen", T.set.isin(["NIFTY new", "NIFTY 2017-20"])),
                  ("SENSEX after 27 May 2026", (T.set == "SENSEX") & (T.date > "2026-05-27")), ("BANKNIFTY after 27 May 2026", (T.set == "BANKNIFTY") & (T.date > "2026-05-27")), ("SENSEX + BANKNIFTY, all", T.set.isin(["SENSEX", "BANKNIFTY"])), ("everything but the tuned years", T.set != "NIFTY tuned")):
        if k.sum() == 0: continue
        print(nm); show(T[k], "v24"); show(T[k & q], "+ no trade at VIX 12 or lower"); show(T[k & ~q], "   the trades it leaves out")
