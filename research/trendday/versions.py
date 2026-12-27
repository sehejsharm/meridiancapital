"""Every set of trading rules the program has had, v5 to v25, one lot each, on the days they were built on and on days none was built on (26 December 2026,
asked for by the owner). Prints shares of the premium and profit factors only.

Seen: NIFTY, 24 May 2021 to 27 May 2026. Unseen: sets A to D of v25's main test (t2.py). Only unseen sessions with a contract 2 to 6 days from expiry are used:
the sessions with nothing but a 7 or 8 day contract are the closed reserve (set E), and v5 to v10, which bought those too, would open them. Rules from
docs/PROGRAM_CHANGELOG.md; nothing is on record for v1 to v4. The rest changed sizing, order handling or the display: v6 = v5, v8 = v7, v13 to v16 = v12,
v21, v23 and v24 = v20. v22 was never used."""
import sys; sys.path.insert(0, "/lab/edge")
from t2 import *
NONE = dict(LTP_LV=99, RUN_AT=99, RB_R=-1, SIG_K=-1, PD_K=-1)
V7 = dict(NONE, STOP=.45, W0=.20, ITM=1, DMAX=8); V9 = {**V7, "LTP_LV": .40}; V10 = {**V9, "RUN_AT": .90}; V11 = {**V10, "DMAX": 6}
V12 = {**V11, "ITM": 2}; V17 = {**V12, "STOP": .30}; V18 = {**V17, "W0": .275}; V19 = {**V18, "RB_R": 1, "SIG_K": 1}
V6 = dict(NONE, STOP=.45, BE=.25, W0=.35, W1=.35, ITM=1, DMAX=8)
RULES = {"v5-v6": V6, "v7-v8": V7, "v9": V9, "v10": V10, "v11": V11, "v12-v16": V12, "v17": V17, "v18": V18, "v19": V19, "v20-v24": {}, "v22": {}, "v25": {}}
RATIO = {"NIFTY": 1.0, "BANKNIFTY": 2.25, "SENSEX": 3.25}        # the +90 NIFTY points of v5-v6, scaled to the size of the other two indices
def strike_of(S, c):
    b = S.blocks[np.searchsorted(S.blocks[:, 5], c, "right") - 1]; return int(b[3] + S.step * ((c - b[5]) // 2))
def extra(S, name, r, ok, late):
    """the exits the engine does not have: the +90 point index target (v5-v6), v22's profit floor and IV_GAIN"""
    if name not in ("v5-v6", "v22"): return r
    tgt = 9000 * RATIO[S.sym]
    for g in np.flatnonzero(ok):
        i, xi, c, e, sg = int(r["i"][g]), int(r["xi"][g]), int(r["c"][g]), float(r["entry"][g]), int(r["side"][g])
        first = i + 1 + late; peak, hit, spot0, iv0 = e, False, S.x[i, 3], float(r["iv"][g]); strike = strike_of(S, c)
        floor = e + 625 / S.lot; floor += E.charges(e, floor, S.lot, E.STT) / S.lot; arm, good = e + 2500 / S.lot, not iv0 > .20
        for j in range(first, xi + 1):
            q = S.p[c, S.m[j] - 555]
            if q[3] < 0: continue
            o, h, lo, cl = q / 100.0
            if name == "v5-v6":
                if (S.x[j, 1] - spot0 if sg > 0 else spot0 - S.x[j, 2]) >= tgt and j < xi: r["exit"][g], r["xi"][g], r["why"][g] = cl, j, 20; break
                continue
            lvl = min(floor, peak)
            if good and peak >= arm - 1e-6 and lo <= lvl and (j < xi or r["exit"][g] < lvl): r["exit"][g], r["xi"][g], r["why"][g] = min(o, lvl), j, 21; break
            peak = max(peak, h)
            if not hit and peak >= 1.25 * e:
                hit = True
                if j < xi and S.m[j] < 909 and cl > e:
                    t_ = (r["dte"][g] * 1440 + 930 - S.m[j]) / 525600.0
                    if E.implied(cl, S.x[j, 3] / 100.0, float(strike), t_, sg > 0) - iv0 >= .04: r["exit"][g], r["xi"][g], r["why"][g] = cl, j, 22; break
    return r
def near(T, days):
    """sessions with a contract 2 to 6 days from expiry"""
    S = T.S; k = np.zeros(len(days), bool)
    for a, d in enumerate(days): q = S.blocks[S.b0[d]:S.b0[d + 1], 2]; k[a] = ((q >= 2) & (q <= 6)).any()
    return days[k]
def play(T, days, name, din=0):
    if name == "v25": F, W = T.entry(q=Q, t0=T0, days=days)
    else: F, W = T.C.entries(days=days)
    S = T.S; P = {**T.C.base, "BACK": -99, **RULES[name]}
    if din: P["DIN"] = din
    r = E3.run(S, E3.cfg(**P), days=days, fi=np.where(W != 0, F, 0), fs=W, zx=T.z); ok = (r["fail"] == 0) & (W != 0)
    r = extra(S, name, r, ok, max(0, din - 1)); q = S.lot; e, x = r["entry"][ok], r["exit"][ok]
    d = pd.DataFrame(dict(ver=name, date=T.C.date[days][ok], sym=S.sym, side=W[ok], entry=e, exit=x, why=r["why"][ok], min=S.m[F[ok]], xmin=S.m[r["xi"][ok]], dte=r["dte"][ok]))
    d["n"] = E.net(e, x, T.C.slip, q); d["p"] = d.n / (e * q); hi = 1.0 if S.sym == "NIFTY" else 3.3; d["n1"] = E.net(e, x, hi, q); d["p1"] = d.n1 / (e * q)
    return d, r["fail"], W
def pf(v): return float(v[v > 0].sum() / max(1e-9, -v[v < 0].sum()))
def boot(v, w): u, k = np.unique(w, return_inverse=True); s, c = np.bincount(k, v), np.bincount(k); g = np.random.default_rng(7).integers(0, len(s), (20000, len(s))); return float(100 * ((s[g].sum(1) / c[g].sum(1)) > 0).mean())
def tries(D, nb=20000):
    """the chance of each rule set after counting that all of them were compared: weeks redrawn together, studentized maximum"""
    wk = np.unique(D.wk); g = np.random.default_rng(5).integers(0, len(wk), (nb, len(wk))); M, m = [], []
    for v in RULES: d = D[D.ver == v]; q = np.searchsorted(wk, d.wk.values); s, c = np.bincount(q, d.p, len(wk)), np.bincount(q, minlength=len(wk)); M.append(s[g].sum(1) / c[g].sum(1)); m.append(d.p.mean())
    M, m = np.array(M), np.array(m); se = M.std(1); z = ((M - m[:, None]) / se[:, None]).max(0); return {v: 100 * float((z < (m / se)[i]).mean()) for i, v in enumerate(RULES)}
def show(nm, D, col="n", adj=False):
    a = tries(D) if adj else {}; print(f"\n{nm}")
    for v, g in D.groupby("ver", sort=False): print(f"   {v:8s} {len(g):5d} trades  {100*g[col.replace('n', 'p')].mean():+5.2f}% a trade  pf {pf(g[col]):.2f}  won {100*(g[col] > 0).mean():3.0f}%  chance {boot(g[col.replace('n', 'p')].values, g.wk.values):5.1f}%" + (f"  after 12 tries {a[v]:5.1f}%" if a else ""))
if __name__ == "__main__":
    Z = sets(); N = Z[1][1]; dn = N.C.date[N.days]; seen = N.days[(dn >= "2021-05-24") & (dn <= "2026-05-27")]; Y = [("seen", N, seen)] + [(s, T, near(T, d)) for s, T, d in Z]
    print("sessions:", {s: len(d) for s, T, d in Y}); X = pd.concat([play(T, d, v)[0].assign(set=s) for s, T, d in Y for v in RULES], ignore_index=True)
    o = np.array([date.fromisoformat(d).toordinal() - 1 for d in X.date]); X["wk"], X["wd"] = o // 7, o % 7; un, ni, wf = X.set != "seen", X.sym == "NIFTY", X.wd.between(2, 4)
    for v, f in (("v25", "t2_trend.csv"), ("v20-v24", "t2_v24.csv")):
        a = X[un & (X.ver == v)].merge(pd.read_csv("/lab/edge/" + f), on=["set", "date"], how="outer", suffixes=("", "_b")); print(f"check, {v}: {len(a)} trades, all the same as in the main test: {bool(((a.n - a.n_b).abs() < 1e-6).all())}")
    show("SEEN, NIFTY", X[~un]); show("SEEN, NIFTY, Wednesday to Friday", X[~un & wf]); show("UNSEEN, all markets", X[un], adj=True); show("UNSEEN, NIFTY", X[un & ni], adj=True); show("UNSEEN, NIFTY, Wednesday to Friday (all v25 can trade since September 2025)", X[un & ni & wf], adj=True)
    show("UNSEEN, all markets, Monday and Tuesday", X[un & (X.wd < 2)]); show("UNSEEN, all markets, Wednesday to Friday", X[un & wf]); show("UNSEEN, NIFTY 2017 to May 2021", X[X.set.isin(["A1", "A2", "B"])]); show("UNSEEN, BANKNIFTY 2020 to May 2021", X[X.set == "C"])
    show("UNSEEN, NIFTY since 28 May 2026", X[X.set == "A3"]); show("UNSEEN, BANKNIFTY and SENSEX since 28 May 2026", X[X.set.isin(["D1", "D2"])]); show("UNSEEN, all markets, Rs 1 slippage on NIFTY and Rs 3.30 on the others", X[un], "n1")
    show("UNSEEN, all markets, without each one's best 5 trades", pd.concat([X[un & (X.ver == v)].sort_values("n").iloc[:-5] for v in RULES])); show("UNSEEN, NIFTY, Wednesday to Friday, without the best 5", pd.concat([X[un & ni & wf & (X.ver == v)].sort_values("n").iloc[:-5] for v in RULES]))
    show("PARTLY SEEN, NIFTY since September 2025, Wednesday to Friday", X[ni & wf & (X.date >= "2025-09-01")])
