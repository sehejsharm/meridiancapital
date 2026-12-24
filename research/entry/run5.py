import sys, itertools; sys.path.insert(0, "/lab/val")
from run4 import *
t1 = time.time()
def setup(first, last):
    S = Synth(first, last); full = np.diff(S.d0) >= 300; S.dte[:] = 4; S.has = full.copy(); S.has[0] = False
    C = SCtx(S); f, g = C.entries(); fa = np.zeros(len(S.days), int); fa[C.days] = np.where(f > 0, f, S.d0[C.days] + 90); fa = np.where(fa > 0, fa, S.d0[:-1])
    b, mv, i = features(C, fa, None); X = design(np.where(np.isfinite(b) & (b > 0), b, 1.0), np.nan_to_num(mv), i, evening(C.date)); S.price(np.exp(X @ W_)); return C
A, B = setup("2015-02-02", "2020-12-28"), setup("2021-04-01", "2026-04-08")
dA = A.days[~(judged_days(A) & (A.date >= "2017"))[A.days]]; dB = B.days[B.date[B.days] >= "2021-05-24"]
per = np.concatenate([np.where(A.date[dA] < "2018", 0, 1), np.where(B.date[dB] < SPLIT, 2, 3)])
def prep(C):
    c, m, day = C.c, C.m, C.day; g = pd.Series(c).groupby(day); S = C.S; T = {}
    for L in (30, 45, 60, 75, 90, 105, 120, 150, 180, 240, 300): T["last", L] = (c > roll(c, L, "max"), c < roll(c, L, "min"))
    h, l = C.dayrange(); T["day", 0] = (c > h, c < l); ph, pl = S.ph[day] * 100, S.pl[day] * 100; T["day+yday", 0] = ((c > h) & (c > ph), (c < l) & (c < pl))
    H, Lo = S.x[:, 1].astype(float), S.x[:, 2].astype(float)
    for n in (15, 30, 45, 60, 75):
        k = m < 555 + n; a = pd.Series(np.where(k, H, -np.inf)).groupby(day).transform("max").to_numpy(); b = pd.Series(np.where(k, Lo, np.inf)).groupby(day).transform("min").to_numpy(); T["first", n] = ((c > a) & ~k, (c < b) & ~k)
    pc = np.r_[np.nan, c[S.d0[1:-1] - 1]][day]; ty = C.typical(); up0, dn0 = np.fmax(C.o0, pc), np.fmin(C.o0, pc)
    for k in (.5, .75, 1., 1.25, 1.5, 2.): T["noise", k] = (c > up0 * (1 + k * ty), c < dn0 * (1 - k * ty))
    tw = g.expanding().mean().to_numpy()
    for k in (.5, .75, 1., 1.5): T["average", k] = (c > tw * (1 + k * ty), c < tw * (1 - k * ty))
    dc = c[S.d0[1:] - 1]; ab = np.abs(np.r_[np.nan, dc[1:] / dc[:-1] - 1]); us = pd.Series(ab).shift(1).rolling(14).mean().to_numpy()[day]; mv = c / pc - 1
    for hm in (614, 644, 674, 704, 734):
        for k in (0, .25, .5, .75, 1.): T["clock", (hm, k)] = ((mv > k * us) & (m == hm), (-mv > k * us) & (m == hm))
    q = C.rowstk(BUSY["shares", 20]); q = np.where(np.isfinite(q), q, 0); ev = C.evening()[0][day]
    return T, {"none": np.ones(len(c), bool), "busy 1.0": q >= 1, "busy 1.1": q >= 1.1, "VIX": ev > 12}
TA, FA = prep(A); TB, FB = prep(B)
def ev(trig, st, cut, fl):
    out = []
    for C, T, Fl, d in ((A, TA, FA, dA), (B, TB, FB, dB)):
        w = (C.m >= st) & (C.m < cut) & Fl[fl]; u, v = T[trig]; f, g = C.entries(brk=np.where(u, 1, np.where(v, -1, 0)), win=w, days=d); out.append(C.run(f, g, d)[0])
    return np.concatenate(out)
STARTS, CUTS, FL = (584, 599, 614, 629, 659, 689), (719, 839), ("none", "busy 1.0", "busy 1.1", "VIX")
D = [(tr, st, cu, fl) for tr in TA if tr[0] != "clock" for st in STARTS for cu in CUTS for fl in FL if not (tr[0] == "first" and st < 555 + tr[1])] + [(tr, 555, 930, fl) for tr in TA if tr[0] == "clock" for fl in FL]
R = {}
for q in D: R[q] = ev(*q)
def tt(q): return t(R[q])
def neigh(q):
    tr, st, cu, fl = q; fam = [k for k in TA if k[0] == tr[0]]; out = []
    if tr[0] == "clock":
        hs, ks = (614, 644, 674, 704, 734), (0, .25, .5, .75, 1.); a, b = hs.index(tr[1][0]), ks.index(tr[1][1])
        out = [((("clock", (hs[i], ks[j]))), st, cu, fl) for i, j in ((a - 1, b), (a + 1, b), (a, b - 1), (a, b + 1)) if 0 <= i < 5 and 0 <= j < 5]
    else:
        i = fam.index(tr); s = STARTS.index(st)
        out = [(fam[j], st, cu, fl) for j in (i - 1, i + 1) if 0 <= j < len(fam)] + [(tr, STARTS[j], cu, fl) for j in (s - 1, s + 1) if 0 <= j < 6] + [(tr, st, c2, fl) for c2 in CUTS if c2 != cu]
    return [n for n in out if n in R]
v24 = (("last", 90), 614, 839, "none"); print(len(D), "entries tried in", round(time.time() - t1), "s; sessions", len(per))
rows = []
for q in D:
    p = R[q]; e = [np.nanmean(p[per == i]) if np.isfinite(p[per == i]).sum() > 20 else -1 for i in range(4)]; rows.append((np.mean([tt(q)] + [tt(n) for n in neigh(q)]), tt(q), min(e), e, int(np.isfinite(p).sum()), 100 * np.nanmean(p), np.nansum(p), q))
fm = lambda r: f"  {str(r[7][0]):24s} from {(r[7][1]+1)//60}:{(r[7][1]+1)%60:02d} to {r[7][2]//60}:{r[7][2]%60:02d} {r[7][3]:9s} trades {r[4]:4d} average {r[5]:+5.2f}% t {r[1]:5.2f} with neighbours {r[0]:5.2f} | A {100*r[3][0]:+5.2f} B {100*r[3][1]:+5.2f} C {100*r[3][2]:+5.2f} D {100*r[3][3]:+5.2f} | sum {r[6]:.0f}"
print("v24:"); print(fm([r for r in rows if r[7] == v24][0])); good = sorted([r for r in rows if r[2] > 0], reverse=True)
print(len(good), "earn in all four periods; the best by neighbours:"); [print(fm(r)) for r in good[:14]]
print("best of all by their own t:"); [print(fm(r)) for r in sorted(rows, key=lambda r: -r[1])[:6]]
print("by family, no filter: median t"); 
for fam in ("last", "day", "day+yday", "first", "noise", "average", "clock"): print("  ", fam, {f: round(float(np.median([r[1] for r in rows if r[7][0][0] == fam and r[7][3] == f])), 2) for f in FL})
pickle.dump((rows, per), open(VAL + "/run5.pkl", "wb")); print(round(time.time() - t1), "s")
