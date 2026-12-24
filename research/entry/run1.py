"""PLAN_v25.md, all 34 settings on the old years; prints shares and t only."""
import sys, time; sys.path.insert(0, "/lab/val"); t0 = time.time()
from entry import *
N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-05-27", stocks=True)
O = [Ctx(VAL + "/store_all", s, None, "2026-05-27", stocks=(s == "SENSEX")) for s in ("SENSEX", "BANKNIFTY")]
print("setup", round(time.time() - t0), "s")
half = N.date[N.days] < SPLIT; hasstk = N.sd[N.days] >= 0
def full(C, conds=(), **kw):
    F, W = C.entries(conds); return C.run(F, W, **kw)
L = full(N); L2 = full(N, DIN=2)[0]; OL = [full(C) for C in O]
print("v24: trades", np.isfinite(L[1]).sum(), "mean %.2f%%" % (100 * np.nanmean(L[1])), "t %.2f" % t(L[1]), "halves %.2f %.2f" % (t(L[1][half]), t(L[1][~half])), "late keeps %.2f" % (L2.sum() / L[0].sum()),
      "| others:", [(C.sym, int(np.isfinite(r[1]).sum()), "%.2f%%" % (100 * np.nanmean(r[1]))) for C, r in zip(O, OL)])
rng = np.random.default_rng(5)
IDEAS = [("B1", (.5, .6, .7)), ("B2", (.6, .7, .8)), ("B3", (.1, .2, .3)), ("B4", (.9, 1., 1.1)), ("Q1", (11.5, 12, 12.5, 13)), ("Q2", (.15, .2, .25, .3)), ("N1", (.75, 1., 1.25)), ("D1", (0,)), ("S1", (3, 5)), ("S2", (.02, .04, .06))]
def line(tag, n, p, late, base_n, base_p, oth):
    k = np.isfinite(p); b = base_p[np.isfinite(base_p)]; tt = t(p)
    rs = np.mean([t(rng.choice(b, k.sum(), replace=False)) < tt for _ in range(2000)]) if k.sum() < len(b) else np.nan
    print(f"{tag:10s} trades {k.sum():4d} mean {100*np.nanmean(p):5.2f}% win {100*(p[k]>0).mean():3.0f}% pf {E.pf(n[k]):.2f} | t {tt:5.2f} (v24 {t(base_p):.2f}) halves {t(p[half]):5.2f} {t(p[~half]):5.2f} | profit {100*n.sum()/base_n.sum():4.0f}% | late {late/n.sum():.2f} | beats random skips {100*rs:3.0f}% | others {oth}")
for name, xs in IDEAS:
    for x in xs:
        n, p, r = full(N, [N.cond(name, x)]); late = full(N, [N.cond(name, x)], DIN=2)[0]
        bn, bp = L[0].copy(), L[1].copy()
        if name[0] == "B": bad = ~hasstk; bn[bad] = 0; bp[bad] = np.nan
        q = []
        for C, o in zip(O, OL):
            if name[0] == "B" and C.sym != "SENSEX": continue
            u = full(C, [C.cond(name, x)])[1]; ob = o[1].copy()
            if name[0] == "B": ob[C.sd[C.days] < 0] = np.nan
            q.append((u, ob))
        a, b = np.concatenate([z[0] for z in q]), np.concatenate([z[1] for z in q])
        line(f"{name} {x}", n, p, late.sum(), bn, bp, f"{100*np.nanmean(a):+.2f}% of {np.isfinite(a).sum()} (v24 {100*np.nanmean(b):+.2f}% of {np.isfinite(b).sum()})")
F, W = N.entries(); one = N.run(F, W, lots=2)
for k in (5, 10, 15):
    def split(C, F, W, late=0):
        a, pa, ra = C.run(F, W, lots=1, DIN=late); b, pb, rb = C.run(F, W, lots=1, DIN=k + late)
        still = ra["ok"] & rb["ok"] & (ra["xi"] > F + k); e1, e2 = ra["entry"], rb["entry"]
        n = np.where(still, (a + b) / 2, a - 0.0); prem = np.where(still, (e1 + e2) / 2, e1) * C.S.lot; p = np.where(ra["ok"], n / prem, np.nan); return n, p
    n, p = split(N, F, W); late = split(N, F, W, 2)[0].sum(); q = []
    for C in O:
        f, w = C.entries(); q.append((split(C, f, w)[1], C.run(f, w, lots=2)[1]))
    a, b = np.concatenate([z[0] for z in q]), np.concatenate([z[1] for z in q])
    line(f"S3 {k}", n, p, late, one[0], one[1], f"{100*np.nanmean(a):+.2f}% (v24 {100*np.nanmean(b):+.2f}%)")
print(round(time.time() - t0), "s")
