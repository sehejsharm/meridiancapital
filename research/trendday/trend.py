"""The trend-day entry on real options. T = Trend(folder, symbol, first, last); T.trades(exits, strikes) -> one row a trade."""
import sys; sys.path.insert(0, "/lab/edge")
from legs import *
import engine3 as E3
OWN = dict(STOP=.30, BE=99, RUN_AT=99, LTP_LV=99, RB_R=-1, SIG_K=-1, PD_K=-1)      # only the 30% stop, the end of the signal and 15:09
WK = lambda d: np.array([(date.fromisoformat(q).toordinal() - 1) // 7 for q in d])
class Trend:
    def __init__(s, fold, sym, a=None, b=None):
        C = s.C = Ctx(f"{VAL}/{fold}", sym, a, b); s.S = C.S; nd = len(C.date); A = np.full((nd, 376), np.nan); A[C.day, (C.m - 555).clip(0, 375)] = C.c; A = pd.DataFrame(A.T).ffill().to_numpy().T
        pc = np.r_[np.nan, A[:-1, 374]]; R = A / pc[:, None] - 1; s.R, s.typ = R, pd.DataFrame(np.abs(R)).shift(1).rolling(14).mean().to_numpy(); s.z = np.nan_to_num((R / s.typ)[C.day, (C.m - 555).clip(0, 375)]); s.days = C.days; s.evn = C.evening()[0]
    def entry(s, q=1.75, t0=719, t1=839, days=None, cond=None):
        k = np.where(s.z >= q, 1, np.where(s.z <= -q, -1, 0)); return s.C.entries(brk=k, win=(s.C.m >= t0) & (s.C.m < t1), days=s.days if days is None else days)
    def run(s, F, W, days=None, itm=2, own=True, back=.7 * 1.75, slip=None, **kw):
        days = s.days if days is None else days; slip = s.C.slip if slip is None else slip; P = {**s.C.base, **(OWN if own else {}), "ITM": itm, "BACK": back if back else -99, **kw}
        if itm > 2: P["PMAX"] = 1e9
        r = E3.run(s.S, E3.cfg(**P), days=days, fi=np.where(W != 0, F, 0), fs=W, zx=s.z); ok = (r["fail"] == 0) & (W != 0); lot = s.S.lot
        n = np.full(len(days), np.nan); p = n.copy(); n[ok] = E.net(r["entry"][ok], r["exit"][ok], slip, lot); p[ok] = n[ok] / (r["entry"][ok] * lot); return n, p, r
MK = {"BN": ("store_kg", "BANKNIFTY", "2021-05-24", "2024-10-31"), "N": ("store_all", "NIFTY", "2021-05-24", "2026-05-27"), "S": ("store_all", "SENSEX", "2023-08-01", "2026-05-27"), "BM": ("store_all", "BANKNIFTY", "2024-11-01", "2026-05-27")}
def stat(p, n, d):
    ok = np.isfinite(p); x, y, d = p[ok], n[ok], np.asarray(d)[ok]; c, z = chance(x, WK(d)); return dict(n=len(x), avg=100 * x.mean(), sd=100 * x.std(ddof=1), t=t(x), chance=c, pf=E.pf(y), rs=y.mean(), won=(x > 0).mean(), lo=100 * z[0], hi=100 * z[1])
def show(nm, s): print(f"  {nm:52s} {s['n']:4d}  {s['avg']:+5.2f}%  SD {s['sd']:3.0f}%  t {s['t']:5.2f}  won {s['won']:.0%}  pf {s['pf']:.2f}  Rs {s['rs']:+5.0f}  chance {s['chance']:.1%}")
