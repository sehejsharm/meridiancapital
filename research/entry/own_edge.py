"""The program file's own fills on the 268 days (armed.py, as in section 10): v24, and v24 without the days after VIX closed at 12 or lower."""
import sys, json, glob; sys.path.insert(0, "/lab/val")
from entry import *
import armed as M, decide as DD, newdata as D
C = Ctx(VAL + "/store_all"); Z = C.S; un = dict(zip(C.date, Z.unseen.tolist()))
rows = {r["day"]: r for f in sorted(glob.glob(VAL + "/own/*.json")) for r in json.load(open(f)) if r["program"] and r["program"]["x"] is not None}
old = [r for d, r in sorted(rows.items()) if d <= M.OLD_LAST]; new = [r for d, r in sorted(rows.items()) if d > M.OLD_LAST and un[d]]
V = vix(); ds = sorted(V); eve = lambda d: V[ds[bisect.bisect_left(ds, d) - 1]]
week = lambda r: (date.fromisoformat(r["day"]).toordinal() - 1) // 7
def line(tag, v, k, e=None):
    p, q = D.chance(np.asarray(v), np.asarray(k)); print(f"  {tag:36s} {len(v):4d} trades  average {100*np.mean(v):+5.2f}%  won {100*np.mean(np.asarray(v)>0):.0f}%" + ("" if e is None else f"  pf {E.pf(np.asarray(v)*np.asarray(e)):.2f}  Rs {65*np.mean(np.asarray(v)*np.asarray(e)):+.0f} a lot") + f"  chance {100*p:.1f}%  range {100*q[0]:+.1f} to {100*q[1]:+.1f}")
print(len(old), "old and", len(new), "new trades; errors", sum(bool(r["errors"]) for r in rows.values()), "left open", sum(r["program"]["held"] != 0 for r in rows.values()))
for nm, R in (("2017-2020", old), ("Dec 2020 - May 2021", [r for r in new if r["day"] < "2022"]), ("since 28 May 2026", [r for r in new if r["day"] > "2026"]), ("all 268", old + new)):
    print(nm)
    for tag, Q in (("v24", R), ("+ no trade at VIX 12 or lower", [r for r in R if eve(r["day"]) > 12])): line(tag, [M.share(r) for r in Q], [week(r) for r in Q], [r["program"]["e"] for r in Q])
# the pooled condition exactly as in armed.edge, with and without the rule
kinds = {}
for r in old + new: kinds.setdefault(r["backtest"]["why"], []).append(M.share(r) - M.share(r, "backtest"))
gap = {k: float(np.mean(q)) for k, q in kinds.items()}; T, own = DD.Trades(VAL + "/store_all"), {r["day"]: M.share(r) for r in old + new}; w, block, ev = [], [], []
for g, (m, window, days, _) in enumerate(T.legs):
    r = E.run(T.S[m], E.cfg(**{**M.RULES, "PMAX": DD.CAP[m], "DMIN": 2, "DMAX": 6, **window}), days=days); q, ok = np.full(len(days), np.nan), r["fail"] == 0
    q[ok] = E.net(r["entry"][ok], r["exit"][ok], DD.SLIP[m], T.S[m].lot) / (r["entry"][ok] * T.S[m].lot); dd = T.S[m].days[days].astype(str)
    if m == "NIFTY": q = np.array([own.get(d, x) for d, x in zip(dd, q)])
    else: q[ok] += np.array([gap[E.WHY[k]] for k in r["why"][ok]])
    w.append(q); block.append(g * 1_000_000 + (T.S[m].dord[days] - 1) // 7); ev.append(np.array([eve(d) for d in dd]))
w, block, ev = map(np.concatenate, (w, block, ev)); j = T.live & ~np.isnan(w); a = [M.share(r) for r in old]; k = [9_000_000 + week(r) for r in old]; ea = np.array([eve(r["day"]) for r in old])
W, B, VX = np.r_[w[j], a], np.r_[block[j], k], np.r_[ev[j], ea]; print("one-lot test: the 268 with the SENSEX and BANKNIFTY trades"); line("v24", W, B); line("+ no trade at VIX 12 or lower", W[VX > 12], B[VX > 12])
sd = np.std([M.share(r) for r in old + new]); print("typical spread of a trade", round(100 * sd, 1), "%")
