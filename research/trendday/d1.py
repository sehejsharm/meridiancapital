import sys; sys.path.insert(0, "/lab/edge")
from legs import *
which = sys.argv[1]
fold, sym, a, b = {"BN": ("store_kg", "BANKNIFTY", "2021-05-24", "2024-10-31"), "N": ("store_all", "NIFTY", "2021-05-24", "2026-05-27"), "S": ("store_all", "SENSEX", "2023-08-01", "2026-05-27")}[which]
C = Ctx(f"{VAL}/{fold}", sym, a, b); days = C.days; S = C.S; ev = C.evening()[0][days]
nd = len(C.date); A = np.full((nd, 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = C.c; A = pd.DataFrame(A.T).ffill().to_numpy().T; pc = np.r_[np.nan, A[:-1, 374]]; R = A / pc[:, None] - 1; O = A / C.o0[np.unique(C.day, return_index=True)[1]][:, None] - 1
typ = pd.DataFrame(np.abs(R)).shift(1).rolling(14).mean().to_numpy(); typo = pd.DataFrame(np.abs(O)).shift(1).rolling(14).mean().to_numpy()
rows = lambda M: M[C.day, (C.m - 555).clip(0, 375)]
zpc, zo = rows(R / typ), rows(O / typo)
def st(nm, p, n):
    ok = np.isfinite(p); x, y = p[ok], n[ok]; d = C.date[days[ok]]; wk = np.array([(date.fromisoformat(q).toordinal() - 1) // 7 for q in d]); cut = np.median(np.arange(len(x))); c, z = chance(x, wk); e = np.arange(len(x)) < cut; cu = np.cumsum(y); 
    print(f"  {nm:44s} {len(x):4d}  {100*x.mean():+5.2f}%  SD {100*x.std():3.0f}%  t {t(x):5.2f}  halves {t(x[e]):5.2f} {t(x[~e]):5.2f}  pf {E.pf(y):.2f}  Rs {y.mean():+5.0f}  chance {c:.0%}")
print(which, sym, a, b, "days", len(days)); F, W = C.entries(days=days); n, p, r = C.run(F, W, days); st("v24", p, n); q = np.where(ev > 12, p, np.nan); st("v24 + VIX above 12", q, n)
for nm, z, x, T0 in (("noise 1.5 since 09:15, from 10:30", zo, 1.5, 629), ("move since yesterday 1.5, from 11:45", zpc, 1.5, 704), ("move since yesterday 1.0, from 11:45", zpc, 1.0, 704), ("move since yesterday 1.5, from 10:45", zpc, 1.5, 644)):
    brk = np.where(z >= x, 1, np.where(z <= -x, -1, 0)); F2, W2 = C.entries(brk=brk, win=(C.m >= T0) & (C.m < 839), days=days); n2, p2, r2 = C.run(F2, W2, days); st(nm, p2, n2)
for nm, z, x in (("v24 only with the move since yesterday > 0", zpc, 0), ("v24 only with the move since yesterday > 0.5", zpc, .5), ("v24 only with the move since yesterday > 1", zpc, 1)):
    F3, W3 = C.entries(conds=[(z >= x, z <= -x)], days=days); n3, p3, r3 = C.run(F3, W3, days); st(nm, p3, n3)
