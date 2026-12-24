import sys; sys.path.insert(0, "/lab/val")
from early import *
# 1. how real entry volatility depends on the evening's VIX, the busy ratio, the day's move and the clock: 2021-2026 trades
N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-04-08", stocks=False); dn = {d: i for i, d in enumerate(z["days"])}; N.sd = np.array([dn.get(d, -1) for d in N.date])
F, W = N.entries(); n, p, r = N.run(F, W); ok = r["ok"] & np.isfinite(r["iv"]); b, mv, i = features(N, F, W); v = evening(N.date[N.days]); ok &= np.isfinite(b) & np.isfinite(mv)
X_ = design(b, mv, i, v)[ok]; y = np.log(r["iv"][ok]); w = np.linalg.lstsq(X_, y, rcond=None)[0]; e = y - X_ @ w
print("fit on", ok.sum(), "real trades: R2 %.2f, residual %.1f%%" % (1 - e.var() / y.var(), 100 * e.std()), dict(zip(("const", "log VIX", "log busy", "down %", "up %", "clock"), np.round(w, 3))))
def model(first, last):
    S = Synth(first, last); C = SCtx(S); f, g = C.entries(); fa = np.zeros(len(S.days), int); fa[C.days] = np.where(f > 0, f, S.d0[C.days] + 90); fa = np.where(fa > 0, fa, S.d0[:-1])
    b, mv, i = features(C, fa, None); X = design(np.where(np.isfinite(b) & (b > 0), b, 1.0), np.nan_to_num(mv), i, evening(C.date)); S.price(np.exp(X @ w)); return C
def tab(C, days, tag):
    f, g = C.entries(days=days); p0, _ = C.run(f, g, days); late, _ = C.run(f, g, days, DIN=2); rows = [("v24", p0)]; ev = C.evening()[0][C.day]
    bz = {k: np.where(np.isfinite(q := C.rowstk(BUSY[k])), q, 0) for k in BUSY}
    for nm, c in [("VIX above 12", ev > 12)] + [(f"busy {k[0]} {k[1]} >= {x}", bz[k] >= x) for k in BUSY for x in (.9, 1., 1.1)] + [("VIX + busy shares 20 >= 1", (ev > 12) & (bz["shares", 20] >= 1))]:
        a, h = C.entries([(c, c)], days=days); rows.append((nm, C.run(a, h, days)[0]))
    ib = np.array([bz["shares", 20][q] if q > 0 else np.nan for q in f]); rows += [("v24's trades on busy days", np.where(ib >= 1, p0, np.nan)), ("v24's trades on the other days", np.where(ib < 1, p0, np.nan))]
    print(tag); [print(f"   {nm:32s} trades {np.isfinite(q).sum():4d}  average {100*np.nanmean(q):+5.2f}%  t {t(q):5.2f}  sum {np.nansum(q):6.1f}") for nm, q in rows]; return p0, ib
C = model("2021-04-01", "2026-04-08"); d = C.days[C.date[C.days] >= "2021-05-24"]; pm, _ = tab(C, d, "formula, 2021-2026 (to compare with the real prices)")
f, g = N.entries(); pr = N.run(f, g)[1]; A = dict(zip(N.date[N.days], pr)); B = dict(zip(C.date[d], pm)); both = [k for k in A if k in B and np.isfinite(A[k]) and np.isfinite(B[k])]
print("   same days, real against formula: %d trades, real %+.2f%%, formula %+.2f%%, correlation %.2f" % (len(both), 100 * np.mean([A[k] for k in both]), 100 * np.mean([B[k] for k in both]), np.corrcoef([A[k] for k in both], [B[k] for k in both])[0, 1]))
# 2. 2015-2020 without the judged days: the 2-6 calendar days before a month's last Thursday expiry, 2017-2020
C = model("2015-02-02", "2020-12-28"); od = np.array([date.fromisoformat(k) for k in C.date]); trading = set(C.date); judged = np.zeros(len(od), bool)
import calendar
for y in range(2017, 2021):
    for mo in range(1, 13):
        q = date(y, mo, calendar.monthrange(y, mo)[1])
        while q.weekday() != 3: q = date.fromordinal(q.toordinal() - 1)
        while q.isoformat() not in trading and q.toordinal() > date(y, mo, 1).toordinal(): q = date.fromordinal(q.toordinal() - 1)
        judged |= np.array([2 <= (q - o).days <= 6 for o in od])
d = C.days[~judged[C.days]]; print("left out as judged:", int(judged[C.days].sum()), "days")
tab(C, d, "2015-2020, formula prices, judged days left out")
for a, b_ in (("2015", "2018"), ("2018", "2021")): tab(C, d[(C.date[d] >= a) & (C.date[d] < b_)], f"   {a} to {int(b_)-1}")
print(round(time.time() - t0), "s")
