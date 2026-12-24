import sys, pickle, os; sys.path.insert(0, "/lab/val")
from early import *
W_ = np.array([0.368, 1.185, 0.045, -0.121, -0.021, -0.052])
def model(first, last):
    S = Synth(first, last); C = SCtx(S); f, g = C.entries(); fa = np.zeros(len(S.days), int); fa[C.days] = np.where(f > 0, f, S.d0[C.days] + 90); fa = np.where(fa > 0, fa, S.d0[:-1])
    b, mv, i = features(C, fa, None); X = design(np.where(np.isfinite(b) & (b > 0), b, 1.0), np.nan_to_num(mv), i, evening(C.date)); S.price(np.exp(X @ W_)); return C
def judged_days(C):
    import calendar
    od = [date.fromisoformat(k) for k in C.date]; tr = set(C.date); j = np.zeros(len(od), bool)
    for y in range(2015, 2027):
        for mo in range(1, 13):
            q = date(y, mo, calendar.monthrange(y, mo)[1])
            while q.weekday() != 3: q = date.fromordinal(q.toordinal() - 1)
            while q.isoformat() not in tr and q.toordinal() > date(y, mo, 1).toordinal(): q = date.fromordinal(q.toordinal() - 1)
            j |= np.array([2 <= (q - o).days <= 6 for o in od])
    return j
if __name__ == "__main__":
    N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-05-27"); F, G = N.entries(); n, p, r = N.run(F, G); S = N.S; ok = r["ok"]
    dt = N.date[N.days]; exp = np.array([S.blocks[(S.blocks[:, 0] == d) & (S.blocks[:, 2] == q)][0, 1] if o else 0 for d, q, o in zip(N.days, r["dte"], ok)]); al = np.unique(S.blocks[:, 1])
    months = {}
    for e in al: k = date.fromordinal(int(e)); months[(k.year, k.month)] = max(months.get((k.year, k.month), 0), e)
    mon = np.array([e > 0 and months[(date.fromordinal(int(e)).year, date.fromordinal(int(e)).month)] == e for e in exp])
    def pr(tag, k): k = k & ok; print(f"  {tag:26s} {k.sum():4d}  {100*p[k].mean():+6.2f}%  t {t(p[k]):5.2f}  pf {E.pf(n[k]):.2f}")
    print("real prices 2021-2026"); pr("month-end contract", mon); pr("weekly contract", ~mon)
    for y in range(2021, 2027): pr(str(y), np.char.startswith(dt, str(y)))
    for q in range(2, 7): pr(f"{q} days to expiry", r["dte"] == q)
    C = model("2015-02-02", "2020-12-28"); d = C.days; f, g = C.entries(); q, w = C.run(f, g); j = judged_days(C)[d] & (C.date[d] >= "2017"); q[j] = np.nan
    print("formula prices 2015-2020 without the judged days")
    for a, b in (("2015", "2016"), ("2016", "2017"), ("2017", "2018"), ("2018", "2019"), ("2019", "2020"), ("2020", "2021"), ("2015", "2019-02-11"), ("2019-02-11", "2021")):
        k = (C.date[d] >= a) & (C.date[d] < b) & np.isfinite(q); print(f"  {a}..{b:12s} {k.sum():4d}  {100*q[k].mean():+6.2f}%  t {t(q[k]):5.2f}")
    k15 = (C.date[d] < "2017") & np.isfinite(q); me = judged_days(C)[d]; print(f"  2015-16 month-end week {(k15&me).sum()} {100*q[k15&me].mean():+.2f}%, other days {(k15&~me).sum()} {100*q[k15&~me].mean():+.2f}%")
    # how far NIFTY itself goes the trade's way: entry minute's close to 15:09, in units of a typical day's move
    for nm, X, dd in (("2021-2026", N, N.days), ("2015-2020", C, d[~j])):
        f, g = X.entries(days=dd); k = f > 0; end = X.S.d0[X.day[f]] + 354; end = np.minimum(end, X.S.d0[X.day[f] + 1] - 1); mv = g * (X.c[end] / X.c[np.maximum(f, 0)] - 1); mv = mv[k]
        print(f"  NIFTY after the breakout to 15:09, {nm}: {k.sum()} days, {1e4*mv.mean():+.1f} basis points, t {t(mv):.2f}, right side {100*(mv>0).mean():.0f}%, spread {1e4*mv.std():.0f}")
