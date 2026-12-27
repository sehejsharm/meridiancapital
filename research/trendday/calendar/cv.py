"""How big is the edge really? The option trades (367 on NIFTY) next to every signal of the index since 2008. If the index moved further than usual on the days with option prices, the
trades flatter the rule; the usual correction (a control variate) takes that part out. Same rule, same trades, no new look: set E is not touched."""
import sys, warnings; warnings.filterwarnings("ignore"); sys.path[:0] = ["/lab/v26", "/lab/edge"]
from idx2 import *
import idx2 as I2
def hist(days, T):
    X = Idx(days, T); op = ~closed(X.days); z = (X.c / X.pc[:, None] - 1) / X.typ; w = z[:, 149:284]; hit = np.abs(w) >= 1.75; F = np.where(hit.any(1), hit.argmax(1) + 149, -1); i = np.flatnonzero((F >= 0) & op & np.isfinite(X.typ[:, 200])); c = pd.DataFrame(X.c.T).ffill().to_numpy().T
    return pd.DataFrame(dict(date=X.days[i].astype(str), ix=[np.sign(z[a, F[a]]) * (c[a, 354] / c[a, F[a]] - 1) * 1e4 for a in i]))
d0, A0 = older("NIFTY", "2008-01-01", "2014-12-31"); d1, A1 = nifty(); k = d1 >= "2015-01-01"; HN = hist(np.r_[d0, d1[k]], {a: np.vstack([A0[a], A1[a][k]]) for a in A0})
d0, A0 = older("BANKNIFTY", "2010-01-01", "2014-12-31"); d1, A1 = bank(); HB = hist(np.r_[d0, d1], {a: np.vstack([A0[a], A1[a]]) for a in A0})
a = pd.read_pickle("/lab/v26/dte2.pkl"); STT = .0015
e, x, q = a.entry.values * 1.0011, a.exit.values * .9989, a.lot.values * 2; B_, S_ = e * q, x * q; ex, sb = (B_ + S_) * .0003503, (B_ + S_) * 1e-6; a["pr"] = (S_ - B_ - (40 + ex + sb + B_ * .00003 + S_ * STT + .18 * (40 + ex + sb))) / (a.entry.values * q)
wk = lambda d: np.array([(date.fromisoformat(s).toordinal() - 1) // 7 for s in d]); from datetime import date
def est(nm, o, H, days=None):
    H = pd.concat([H, o[~o.date.isin(H.date)][["date", "ix"]]], ignore_index=True)
    if days is not None: H = H[pd.to_datetime(H.date).dt.dayofweek.isin(days)]; o = o[pd.to_datetime(o.date).dt.dayofweek.isin(days)]
    b = np.polyfit(o.ix, o.pr, 1)[0]; r = np.corrcoef(o.ix, o.pr)[0, 1]; f = lambda p, s, l: p - b * (s - l); m = f(o.pr.mean(), o.ix.mean(), H.ix.mean())
    W = np.unique(np.r_[wk(o.date), wk(H.date)]); io, ih = np.searchsorted(W, wk(o.date)), np.searchsorted(W, wk(H.date)); g = np.random.default_rng(7); c = g.multinomial(len(W), np.ones(len(W)) / len(W), 10000); A = lambda v, i: np.bincount(i, v, len(W)); no, nh = A(np.ones(len(o)), io), A(np.ones(len(H)), ih)
    P, S, L = (c @ A(o.pr.values, io)) / (c @ no), (c @ A(o.ix.values, io)) / (c @ no), (c @ A(H.ix.values, ih)) / (c @ nh); z = f(P, S, L); print(f"  {nm:26s} option trades {len(o):3d}: {100*o.pr.mean():+.2f}% ({np.mean(P>0):.1%}), index {o.ix.mean():+.1f} bp | all {len(H):4d} index signals: {H.ix.mean():+.1f} bp | correlation {r:.2f}, {100*b:.2f}% a bp | corrected {100*m:+.2f}% ({100*np.quantile(z,.05):+.1f} to {100*np.quantile(z,.95):+.1f}), chance {np.mean(z>0):.1%}")
print("at the quoted spread (0.11% each way), 2 lots in one order"); N, B = a[a.sym == "NIFTY"], a[a.sym == "BANKNIFTY"]
est("NIFTY, all days", N, HN); est("NIFTY, Wed to Fri", N, HN, [2, 3, 4]); est("NIFTY, Mon and Tue", N, HN, [0, 1]); est("BANKNIFTY, all days", B, HB); est("BANKNIFTY, Wed to Fri", B, HB, [2, 3, 4])
print("\nthe index after a signal, basis points, all signals since 2008, by period:"); H = pd.concat([HN, N[~N.date.isin(HN.date)][["date", "ix"]]]); print("  NIFTY " + "  ".join(f"{p0}-{p1}: {z.ix.mean():+.1f} ({len(z)}, t {tstat(z.ix.values):.1f})" for p0, p1 in ((2008, 2011), (2012, 2016), (2017, 2020), (2021, 2023), (2024, 2026)) for z in [H[H.date.str[:4].astype(int).between(p0, p1)]]))
