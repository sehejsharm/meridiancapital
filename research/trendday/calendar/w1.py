import sys; sys.path.insert(0, "/lab/v26")
from opn import *
Ts = load(); b = allsets(Ts, base); print("average trade as a share of the premium, open days\n"); row("v25", b)
print("\n1. MORE DAYS: contracts of 7 or 8 days when there is none of 2 to 6"); a8 = allsets(Ts, base, DMAX=8); new = a8[a8.dte > 6]; row("v25 + those days", a8); row("  the added trades alone", new); row("  added, expiry day (7 days)", new[new.dte == 7]); row("  added, the day before (8 days)", new[new.dte == 8])
print("   entry premium of the added trades on NIFTY, median", round(new[new.set == "N"].entry.median(), 0), "against", round(b[b.set == "N"].entry.median(), 0), "| sells by", new.why.map(dict(enumerate(E.WHY))).value_counts().to_dict())
print("\n2. STAYING POWER: at least 1.75 x usual for k minutes in a row")
def stay(k):
    def f(s, T):
        z = T.z; up, dn = z >= Q, z <= -Q; u, d = up.copy(), dn.copy(); day = T.C.day
        for j in range(1, k): same = np.r_[np.zeros(j, bool), day[j:] == day[:-j]]; u &= np.r_[np.zeros(j, bool), up[:-j]] & same; d &= np.r_[np.zeros(j, bool), dn[:-j]] & same
        return T.C.entries(brk=np.where(u, 1, np.where(d, -1, 0)), win=(T.C.m >= T0) & (T.C.m < 839), days=T.days)
    return f
for k in (1, 2, 3, 5, 10): row(f"  {k} minutes", allsets(Ts, stay(k)))
print("\n3. BREADTH: the other index has moved at least x times its usual size the same way"); ZO = {s: zother(s) for s in ("NIFTY", "BANKNIFTY")}
def other_z(k, T):
    ix, Z = ZO["NIFTY" if k in ("BN", "BM") else "BANKNIFTY"]; i = np.array([ix.get(d, -1) for d in T.C.date.astype(str)])[T.C.day]; m = (T.C.m - 555).clip(0, 374); return np.where(i >= 0, Z[i, m], np.nan)
OZ = {k: other_z(k, T) for k, T in Ts.items()}
def first_only(x):              # the first signal decides; no trade that day when the other index does not agree at that minute
    def f(k, T): F, W = base(k, T); o = OZ[k][F] * W; return F, np.where(np.isfinite(o) & (o >= x), W, 0)
    return f
def wait(x):                    # the first minute at which both hold
    def f(k, T): z, o = T.z, np.nan_to_num(OZ[k]); return T.C.entries(brk=np.where((z >= Q) & (o >= x), 1, np.where((z <= -Q) & (o <= -x), -1, 0)), win=(T.C.m >= T0) & (T.C.m < 839), days=T.days)
    return f
for x in (0.0, .5, 1.0, 1.5): row(f"  first signal, other at least {x}", allsets(Ts, first_only(x))); row(f"  waits until the other is at {x}", allsets(Ts, wait(x)))
def not_agree(x):
    def f(k, T): F, W = base(k, T); o = OZ[k][F] * W; return F, np.where(np.isfinite(o) & (o < x), W, 0)
    return f
row("  the trades left out below 1.0", allsets(Ts, not_agree(1.0)))
