"""How much slippage v25's rule can take. b on every buy, s on every sale (share of the price), L lots in one order; the brokerage of Rs 40 is charged once an order, whatever the lots."""
import sys; sys.path.insert(0, "/lab/v26")
from opn import *
a = pd.read_pickle(HF + "v26/raw.pkl"); a = a[a["where"].isin(["open", "unseen"])].copy()
def res(z, b, s, L, rs=0.0): e, x = z.entry.values * (1 + b) + rs, np.maximum(z.exit.values * (1 - s) - rs, .05); q = z.lot.values * L; B_, S_ = e * q, x * q; ex, sb = (B_ + S_) * .0003503, (B_ + S_) * 1e-6; n = S_ - B_ - (40 + ex + sb + B_ * .00003 + S_ * E.STT + .18 * (40 + ex + sb)); return n / L, n / (z.entry.values * q)
J = a[a["where"] == "unseen"]; G = {"main test, 213": J, "main test, NIFTY 128": J[J.sym == "NIFTY"], "open days, 528": a[a["where"] == "open"], "open days, NIFTY 239": a[(a["where"] == "open") & (a.sym == "NIFTY")]}
print(f"{'':52s}" + "".join(f"{k:>24s}" for k in G))
def line(n, f):
    o = f"{n:52s}"
    for z in G.values(): m, p = f(z); o += f"{100*p.mean():+12.2f}%  {chance(p, WK(z.date.values))[0]:7.1%}  "
    print(o)
line("as judged: Rs 0.30 (NIFTY), Rs 1 (others), one lot", lambda z: res(z, 0, 0, 1, z.slip.values)); line("the same, two lots in one order", lambda z: res(z, 0, 0, 2, z.slip.values)); line("the quoted spread, 0.11% each way, two lots", lambda z: res(z, .0011, .0011, 2))
for k in (.005, .010, .015, .020): line(f"{k:.1%} each way, one lot", lambda z: res(z, k, k, 1))
for n, z in G.items():
    lo, hi = 0, .06
    for _ in range(18): m = (lo + hi) / 2; lo, hi = (m, hi) if res(z, m, m, 1)[1].mean() > 0 else (lo, m)
    print(f"  {n}: nothing left at {lo:.2%} each way")
