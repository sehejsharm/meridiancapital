import sys; sys.path.insert(0, "/lab/edge")
from trend import *
from idx2 import nifty, older, bank, other
Q, T0 = 1.75, 704
def zhist(sym):                                                   # the signal from the whole index history, keyed by (date, minute)
    if sym == "NIFTY": days, T = nifty()
    elif sym == "BANKNIFTY":
        d1, A = older("BANKNIFTY", "2019-11-01", "2020-12-31"); K = Trend("store_kg", "BANKNIFTY"); days, T = d1, A
    else: return None
    return days, T
class TrendH(Trend):
    """as Trend, but the 14 sessions before the store's first day come from the index history, so that its first weeks can trade too"""
    def __init__(s, fold, sym, a=None, b=None):
        super().__init__(fold, sym, a, b); C = s.C; h = zhist(sym)
        first = C.date[0]
        if h is None: k = np.array([], int); H = dict(c=np.zeros((0, 375)))
        else: hd, H = h; H = {q: v * 100.0 for q, v in H.items()}; k = np.flatnonzero(hd < first)[-30:]      # the stores count in paise
        nd = len(C.date); A = np.full((nd, 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = C.c; B = np.c_[H["c"][k], H["c"][k][:, -1:]]; A = np.vstack([B, A]); A = pd.DataFrame(A.T).ffill().to_numpy().T
        pc = np.r_[np.nan, A[:-1, 374]]
        if h is not None:                                          # a session the option files do not have (Diwali evenings): its close is the previous close of the next one
            dd = np.r_[hd[k].astype(str), C.date.astype(str)]; hs = hd.astype(str); hc = pd.DataFrame(H["c"].T).ffill().to_numpy()[-1]
            for i in range(1, len(dd)):
                j = np.searchsorted(hs, dd[i]) - 1
                if j >= 0 and hs[j] > dd[i - 1] and np.isfinite(hc[j]): s.fixed = getattr(s, "fixed", []) + [(str(dd[i]), str(hs[j]), round(float(pc[i]), 1), round(float(hc[j]), 1))]; pc[i] = hc[j]
        R = A / pc[:, None] - 1; ty = pd.DataFrame(np.abs(R)).shift(1).rolling(14, min_periods=10).mean().to_numpy(); Z = (R / ty)[len(k):]; s.z = np.nan_to_num(Z[C.day, (C.m - 555).clip(0, 375)])
V = dict(own=False, back=None)
def trades(T, days, which):
    if which == "trend": F, W = T.entry(q=Q, t0=T0, days=days)
    else: F, W = T.C.entries(days=days); W = np.where(T.evn[days] > 12, W, 0) if which == "v24vix" else W
    n, p, r = T.run(F, W, days=days, **V); ok = np.isfinite(p); return pd.DataFrame(dict(date=T.C.date[days][ok], n=n[ok], p=p[ok], side=W[ok], why=r["why"][ok], entry=r["entry"][ok], min=T.S.m[F[ok]], xmin=T.S.m[r["xi"][ok]]))
def sets():
    from idx import judged
    N = TrendH("store_all", "NIFTY"); O = TrendH("store_1720", "NIFTY"); K = TrendH("store_kg", "NIFTY"); B = TrendH("store_kg", "BANKNIFTY"); S_ = TrendH("store_all", "SENSEX"); M = TrendH("store_all", "BANKNIFTY", "2024-11-01"); dt = lambda T: T.C.date[T.days]
    a1 = O.days[dt(O) < "2020-12-29"]; a2 = N.days[(dt(N) >= "2020-12-29") & (dt(N) < "2021-05-24")]; a3 = N.days[dt(N) > "2026-05-27"]
    done = set()                                                   # A's days in 2020: a month-end contract 2 to 6 days away
    for d in a1:
        q = O.S.blocks[O.S.b0[d]:O.S.b0[d + 1], 2]
        if ((q >= 2) & (q <= 6)).any(): done.add(str(O.C.date[d]))
    b = K.days[(dt(K) < "2020-12-29") & np.array([x not in done for x in dt(K)])]; c = B.days[dt(B) < "2021-05-24"]; d1 = S_.days[dt(S_) > "2026-05-27"]; d2 = M.days[dt(M) > "2026-05-27"]
    return [("A1", O, a1), ("A2", N, a2), ("A3", N, a3), ("B", K, b), ("C", B, c), ("D1", S_, d1), ("D2", M, d2)]
def collect(which): return pd.concat([trades(T, d, which).assign(set=s) for s, T, d in sets()], ignore_index=True)
def line(nm, x, mark=""):
    if len(x) < 5: print(f"  {nm:58s} {len(x)} trades"); return
    s = stat(x.p.values, x.n.values, x.date.values.astype(str)); print(f"  {nm:58s} {s['n']:4d}  {s['avg']:+5.2f}%  ({s['lo']:+.1f} to {s['hi']:+.1f})  won {s['won']:.0%}  pf {s['pf']:.2f}  chance {s['chance']:.1%} {mark}")
