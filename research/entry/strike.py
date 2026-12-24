import sys, time; sys.path.insert(0, "/lab/val")
import run4
from run4 import *
t1 = time.time(); SL = {1: .3, 2: .3, 3: .45, 4: .6, 5: .9, 6: .9}
N = Ctx(VAL + "/store_old", "NIFTY", "2021-05-24", "2026-05-27"); half = N.date[N.days] < SPLIT; O = [Ctx(VAL + "/store_all", s, None, "2026-05-27") for s in ("SENSEX", "BANKNIFTY")]
def fall(n): c = np.cumsum(n); return (np.maximum.accumulate(np.r_[0, c])[1:] - c).max()
def run(C, k, sl, **kw): C.base = {**(dict(REAL) if C.sym == "NIFTY" else dict(REAL, PMAX=1e9)), "ITM": k}; C.slip = sl if C.sym == "NIFTY" else sl / .3; f, g = C.entries(); return C.run(f, g, **kw)
cont = ["LB", "START", "CUT", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N"]; L = {**E.LIVE, **REAL}
def move(n, f): a = L[n]; return 555 + round((a - 555) * f) if n in ("START", "CUT") else max(1, round(a * f)) if n in ("LB", "WT", "LTP_MIN", "PD_N") else a * f
ev = N.evening()[0][N.days] > 12
print("tuned years, NIFTY; premium = middle price paid; money = rupee profit a lot against v24's")
b = None
for k in SL:
    n, p, r = run(N, k, SL[k]); l = run(N, k, SL[k], DIN=2)[0]; g = np.random.default_rng(3); J = E.many(N.S, np.array([E.cfg(**{**L, "ITM": k, **{q: move(q, 1 + g.uniform(-.2, .2)) for q in cont}}) for _ in range(600)]), N.days, slip=SL[k]).astype(float)
    if k == 2: b = n.sum()
    for tag, w in (("", np.ones(len(n), bool)), ("+VIX", ev)):
        nn, pp = n * w, np.where(w, p, np.nan); j = (J * w).sum(1) / nn.sum(); dl = r["entry"][r["ok"] & w]
        print(f"  {k} strikes {tag:5s} trades {np.isfinite(pp).sum():4d} premium {np.median(dl):4.0f} average {100*np.nanmean(pp):+5.2f}% t {t(pp):5.2f} halves {t(pp[half]):5.2f} {t(pp[~half]):5.2f} pf {E.pf(nn):.2f} money {nn.sum():9.0f} per worst fall {nn.sum()/fall(nn):5.1f} worst day {nn.min():6.0f} late {(l*w).sum()/nn.sum():.2f} moved: keep half {100*(j>=.5).mean():3.0f}% middle {np.median(j):.2f}", flush=True)
A = run4.model("2015-02-02", "2020-12-28"); dA = A.days[~(judged_days(A) & (A.date >= "2017"))[A.days]]; evA = A.evening()[0][dA] > 12
print("elsewhere: SENSEX, BANKNIFTY to May 2026 (real), NIFTY 2015-2020 (formula)")
def boot(x, wk, B=4000):
    u, i = np.unique(wk, return_inverse=True); s, c = np.bincount(i, x), np.bincount(i); q = np.random.default_rng(7).integers(len(u), size=(B, len(u))); return (s[q].sum(1) / c[q].sum(1)).std()
wk = lambda d: np.array([(date.fromisoformat(x).toordinal() - 1) // 7 for x in d])
for k in SL:
    P, W, V_, out = [], [], [], []
    for C in O: n, p, r = run(C, k, SL[k]); q = np.isfinite(p); P.append(p[q]); W.append(wk(C.date[C.days][q])); V_.append((C.evening()[0][C.days] > 12)[q]); out.append(f"{C.sym} {100*np.nanmean(p):+5.2f}%")
    f, g = A.entries(days=dA); p, _ = A.run(f, g, dA, ITM=k); q = np.isfinite(p); P.append(p[q]); W.append(wk(A.date[dA][q])); V_.append(evA[q]); out.append(f"2015-20 {100*np.nanmean(p):+5.2f}%")
    P, W, V_ = map(np.concatenate, (P, W, V_)); print(f"  {k} strikes  " + "  ".join(out) + f"  pooled {100*P.mean():+5.2f}% t {P.mean()/boot(P, W):5.2f} | with VIX {100*P[V_].mean():+5.2f}% t {P[V_].mean()/boot(P[V_], W[V_]):5.2f}", flush=True)
print(round(time.time() - t1), "s")
