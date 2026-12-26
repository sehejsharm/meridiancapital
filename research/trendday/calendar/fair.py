"""What to expect on the days v25 can trade now, and how long a real check would take"""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path.insert(0, "/lab/v26")
from opn import *
a = pd.read_pickle(HF + "v26/dte2.pkl"); a["wd"] = pd.to_datetime(a.date).dt.dayofweek
def real(z, L=2, b=.0011, s=.0011): e, x = z.entry.values * (1 + b), z.exit.values * (1 - s); q = z.lot.values * L; B_, S_ = e * q, x * q; ex, sb = (B_ + S_) * .0003503, (B_ + S_) * 1e-6; n = S_ - B_ - (40 + ex + sb + B_ * .00003 + S_ * E.STT + .18 * (40 + ex + sb)); return n / L, n / (z.entry.values * q)
def r(nm, x):
    o = f"  {nm:46s} {len(x):4d}"
    for f in (lambda z: (z.n.values, z.p.values), real): n, p = f(x); c, z = chance(p, WK(x.date.values)); o += f"  | {100*p.mean():+5.2f}% ({100*z[0]:+.1f} to {100*z[1]:+.1f}) pf {E.pf(n):.2f} {c:6.1%}"
    print(o)
print(f"  {'':46s}        | as judged                              | the quoted spread, 2 lots"); w = a.wd.isin([2, 3, 4]); wk_ = a.wd <= 1; N = a.sym == "NIFTY"; J = a["where"] == "unseen"
r("all days, all markets", a); r("Wed to Fri, all markets", a[w]); r("Wed to Fri, all markets, judged days", a[w & J]); r("Wed to Fri, NIFTY", a[w & N]); r("Wed to Fri, NIFTY, judged days", a[w & N & J]); r("Wed to Fri, NIFTY, since 1 Sep 2025", a[w & N & (a.date >= "2025-09-01")]); r("Mon and Tue, all markets", a[wk_]); r("Mon and Tue, NIFTY", a[wk_ & N])
r("special weekend sessions, all markets", a[a.wd >= 5]); n, p = real(a[w & N]); sd = p.std(ddof=1); yr = (a[w & N & (a.date >= "2025-09-01")].shape[0]) / ((pd.Timestamp("2026-12-22") - pd.Timestamp("2025-09-01")).days / 365.25)
print(f"\nNIFTY Wed-Fri: spread of one trade {100*sd:.0f}% of the premium; trades a year under today's calendar {yr:.0f}")
for m in (.015, .03, .045): k = (1.645 * sd / m) ** 2; print(f"  if the true average is {100*m:.1f}%: about {k:.0f} trades ({k/yr:.1f} years) until 95% is expected")
g = np.random.default_rng(1)
for m, lab in ((p.mean(), "NIFTY Wed-Fri average"), (real(a)[1].mean(), "average of all days and markets"), (0.0, "no edge at all")):
    q = p - p.mean() + m; s = g.choice(q, (20000, int(round(yr)))).sum(1); print(f"  a year of {round(yr)} trades with the {lab} ({100*m:+.1f}%): chance of a losing year {np.mean(s<0):.0%}")
print("\na year at 2 lots on Rs 2,00,000 (premium as on NIFTY since Sep 2025), in % of the account")
prem = a[N & (a.date >= "2025-09-01")].entry.median() * 130 / 2e5
for m, lab in ((p.mean(), "Wed-Fri average"), (.024, "corrected all-day average"), (0.0, "no edge")):
    q = (p - p.mean() + m) * prem; s = g.choice(q, (20000, 45)); y = s.sum(1); w = np.cumsum(s, 1); dd = (np.maximum.accumulate(np.c_[np.zeros(20000), w], 1)[:, 1:] - w).max(1); print(f"  {lab:28s} {100*m:+.1f}% a trade: average year {100*y.mean():+.0f}%, middle two thirds {100*np.quantile(y,.16):+.0f}% to {100*np.quantile(y,.84):+.0f}%, losing year {np.mean(y<0):.0%}, deepest fall in the year {100*np.median(dd):.0f}% (1 in 20: {100*np.quantile(dd,.95):.0f}%)")
print(f"  premium at risk {prem:.1%} of the account")
