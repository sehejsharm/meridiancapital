"""v25's own trading loop on real recorded prices, day after day, against the engine's trades of the frozen rule.
    python -I prog25.py PROGRAM OUT.json path|worst all|signal|quiet [set,set..] [start HH:MM]
Sets: O = NIFTY 24 May 2021 to 27 May 2026 (open), A1 A2 A3 B = the NIFTY days the rule was judged on.   signal: days with a signal; quiet: the others"""
import sys, os, json; sys.path.insert(0, "/lab/v25/bench"); from hist import *
sys.path.insert(0, "/lab/val/code"); import program as R
from multiprocessing import get_context
class Angel(R.Angel):
    D = X = None; quoted = True
    made = {}
    def rows(self, q):                                       # a session's candles, written out once
        k = (id(self.D), q)
        if k not in self.made:
            if len(self.made) > 60: self.made.clear()
            v = self.X[q]; g = str(self.D[q]); self.made[k] = [(555 + int(j), [f"{g}T{(555 + j) // 60:02d}:{(555 + j) % 60:02d}:00+05:30", *map(float, v[j]), 0]) for j in np.flatnonzero(np.isfinite(v[:, 3]))]
        return self.made[k]
    def getCandleData(self, p):
        lo, hi = (datetime.strptime(p[k], "%Y-%m-%d %H:%M") for k in ("fromdate", "todate")); D, today, now = self.D, str(self.S.days[self.d]), self.clock.now(); out = []
        a, b, n = lo.hour * 60 + lo.minute, hi.hour * 60 + hi.minute, now.hour * 60 + now.minute
        for q in range(np.searchsorted(D, lo.date().isoformat()), np.searchsorted(D, min(hi.date().isoformat(), today), side="right")):
            g = str(D[q]); first = a if g == lo.date().isoformat() else 0; last = b if g == hi.date().isoformat() else 9999
            if g == today: last = min(last, n - 1, 9999 if self.bars_until is None else self.bars_until)
            out += [r for m, r in self.rows(q) if first <= m <= last]
        return {"status": bool(out), "data": out}
    def ltpData(self, exch, tsym, token):
        r = super().ltpData(exch, tsym, token)
        if exch == "NSE" and r.get("data") and self.quoted:
            y = self.X[np.searchsorted(self.D, str(self.S.days[self.d])) - 1][:, 3]; y = y[np.isfinite(y)]; r["data"]["close"] = float(y[-1] if str(self.S.days[self.d]) > "2026-08-03" else y[-30:].mean())
        return r
R.Angel = Angel
dt = lambda T: T.C.date[T.days].astype(str)
def reference(name, T, days):
    F, W = T.entry(q=Q, t0=T0, t1=839, days=days); n, p, r = T.run(F, W, days=days, **V); S = T.S; out = []
    for g, d in enumerate(days):
        e = dict(set=name, d=int(d), day=str(S.days[d]), side=int(W[g]), at=int(S.m[F[g]]) if W[g] else None, fail=int(r["fail"][g]))
        if W[g] and r["fail"][g] == 0: e["bt"] = dict(m=int(S.m[r["i"][g]]) + 1, c=int(r["c"][g]), e=float(r["entry"][g]), x=float(r["exit"][g]), xm=int(S.m[r["xi"][g]]), why=E.WHY[r["why"][g]] if r["why"][g] < len(E.WHY) else "BACK", p=float(p[g]), n=float(n[g]))
        out.append(e)
    return out
def one(a):
    (src, e, start), S = a, STORE[a[1]["set"]]; Angel.D, Angel.X = FEED[e["set"]]; global P_
    if P_ is None: P_ = R.load(src)
    api, lines, rows = R.session(P_, S, e["d"], start); at = lambda o: R.DAY0 + timedelta(seconds=o["at"]) + R.IST; day0 = datetime.fromisoformat(e["day"])
    buy = next((o for o in api.book if o["transactiontype"] == "BUY" and int(o["filledshares"])), None); sells = [o for o in api.book if o["transactiontype"] == "SELL" and int(o["filledshares"])]; mine = None
    if buy:
        n = sum(int(o["filledshares"]) for o in sells); mine = dict(sec=(at(buy) - day0).total_seconds(), c=int(buy["symboltoken"]), e=buy["averageprice"], qty=int(buy["quantity"]), x=sum(int(o["filledshares"]) * o["averageprice"] for o in sells) / n if n else None,
                    xsec=(at(sells[-1]) - day0).total_seconds() if n else None, why=rows[-1].get("reason") if rows else None, held=api.held())
    return {**e, "program": mine, "orders": len(api.asked), "ready": next((x for x in lines if "USUAL MOVE ready" in x), None), "said": [x for x in lines if any(k in x for k in ("NO TRADE", "PRICE FROZEN", "best offer"))][:3], "errors": [x for x in lines if "loop error" in x or "SystemExit" in x][:2], "enter": next((x for x in lines if "ENTER BUY" in x), None)}
P_, STORE, FEED = None, {}, {}
if __name__ == "__main__":
    src, out, fills, what = sys.argv[1:5]; want = sys.argv[5].split(",") if len(sys.argv) > 5 else ["O", "A1", "A2", "A3", "B"]; start = sys.argv[6] if len(sys.argv) > 6 else "11:40"; Angel.path = fills == "path"; todo = []
    N = TrendH("store_all", "NIFTY") if set(want) & {"O", "A2", "A3"} else None; sel = []
    if "O" in want: sel.append(("O", N, N.days[(dt(N) >= "2021-05-24") & (dt(N) <= "2026-05-27")]))
    if "A2" in want: sel.append(("A2", N, N.days[(dt(N) >= "2020-12-29") & (dt(N) < "2021-05-24")]))
    if "A3" in want: sel.append(("A3", N, N.days[dt(N) > "2026-05-27"]))
    if set(want) & {"A1", "B"}:
        U = {s: (s, T, d) for s, T, d in sets() if s in ("A1", "B")}; sel += [U[s] for s in ("A1", "B") if s in want]
    for s, T, d in sel:
        T.S.blocks[:, 1] = T.S.dord[T.S.blocks[:, 0]] + T.S.blocks[:, 2]            # the 2020 weekly store holds the day itself there; the engine reads only the days to expiry
        STORE[s] = T.S; FEED[s] = feed(T, True)[:2]; todo += [e for e in reference(s, T, d) if what == "all" or (what == "signal") == bool(e["side"])]
    import gc; gc.collect(); gc.freeze(); print(len(todo), "days", flush=True)
    with get_context("fork").Pool(4) as pool: res = pool.map(one, [(src, e, start) for e in todo], chunksize=2)
    json.dump(res, open(out, "w")); print("done", len(res))
