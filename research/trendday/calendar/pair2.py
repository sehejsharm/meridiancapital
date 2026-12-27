"""NIFTY, open days: the same signal on the same day, bought in this week's contract and in next week's. Everything else as v25."""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "/lab/v26")
from opn import *
T = TrendH("store_d14", "NIFTY", "2021-05-24", "2026-05-27")
def go(lo, hi, q=Q, **kw): return tr(T, *T.entry(q=q, t0=T0, days=T.days), "N", DMIN=lo, DMAX=hi, PMAX=1e9, **kw).set_index("date")
HO = dict(BE=99., RUN_AT=99., LTP_LV=99., RB_R=-1, SIG_K=-1, PD_K=-1, W0=9., W1=9., STOP=.50)
def pair(nm, S, L):
    j = S.join(L, how="inner", lsuffix="1", rsuffix="2"); d = (j.p1 - j.p2).values; c, z = chance(d, WK(j.index.values))
    print(f"  {nm:18s} {len(j):4d} days | this week's {100*j.p1.mean():+5.2f}% (t {t(j.p1.values):4.1f})  next week's {100*j.p2.mean():+5.2f}% (t {t(j.p2.values):4.1f}) | difference {100*d.mean():+5.2f}% ({100*z[0]:+.1f} to {100*z[1]:+.1f}), t {t(d):4.1f}")
for ex, kw in (("v25's exits", {}), ("held to 15:09 with a 50% stop", HO)):
    print(ex)
    for q in (1.0, 1.25, 1.5, 1.75, 2.0): pair(f"size {q}: 2-3 days", go(2, 3, q, **kw), go(7, 14, q, **kw))
print("next week's contract on those days: v25's exits against holding (days not used when holding was tried on 4-6 day contracts)")
for q in (1.0, 1.25, 1.5, 1.75, 2.0):
    ok = go(2, 3, q).index; a, b = go(7, 14, q), go(7, 14, q, **HO); a, b = a[a.index.isin(ok)], b[b.index.isin(ok)]; j = a.join(b, rsuffix="_"); d = (j.p_ - j.p).values; c, z = chance(d, WK(j.index.values))
    print(f"  size {q}: {len(j):4d} days  v25's exits {100*j.p.mean():+5.2f}%  held {100*j.p_.mean():+5.2f}%  holding adds {100*d.mean():+5.2f}% ({100*z[0]:+.1f} to {100*z[1]:+.1f})")
