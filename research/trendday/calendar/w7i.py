"""the index alone, 2008 to 2026, by weekday group: is the signal itself weaker from Wednesday to Friday? Days already open only."""
import sys; sys.path.insert(0, "/lab/edge")
from idx2 import *
def study(days, T, nm):
    X = Idx(days, T); op = ~closed(X.days); z = (X.c / X.pc[:, None] - 1) / X.typ; w = z[:, 149:284]; hit = np.abs(w) >= 1.75; F = np.where(hit.any(1), hit.argmax(1) + 149, -1); i = np.flatnonzero((F >= 0) & op & np.isfinite(X.typ[:, 200])); f = np.array([np.sign(z[a, F[a]]) * X.fwd(F[a])[a] * 1e4 for a in i]); wd = pd.to_datetime(X.days[i].astype(str)).dayofweek.values
    for lab, k in (("Mon, Tue", wd <= 1), ("Wed to Fri", wd >= 2), ("Wed", wd == 2), ("Thu", wd == 3), ("Fri", wd == 4)): print(f"  {nm} {lab:10s} {k.sum():4d}  {f[k].mean():+5.1f} bp  t {tstat(f[k]):4.1f}   | days that moved over 50 bp our way {np.mean(f[k]>50):.0%}, against us {np.mean(f[k]<-50):.0%}")
d0, A0 = older("NIFTY", "2008-01-01", "2014-12-31"); d1, A1 = nifty(); k = d1 >= "2015-01-01"; study(np.r_[d0, d1[k]], {a: np.vstack([A0[a], A1[a][k]]) for a in A0}, "NIFTY    ")
d0, A0 = older("BANKNIFTY", "2010-01-01", "2014-12-31"); d1, A1 = bank(); study(np.r_[d0, d1], {a: np.vstack([A0[a], A1[a]]) for a in A0}, "BANKNIFTY")
