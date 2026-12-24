"""The main test on the program's own trades (its loop, its fills) instead of the engine's. NIFTY from the replay, BANKNIFTY and SENSEX (which the program does not trade) from the engine.
    python -I own.py REPLAY.json [REPLAY.json ...]"""
import sys, json, numpy as np, pandas as pd
sys.path.insert(0, "/lab/v25/bench"); sys.argv, files = sys.argv[:1], sys.argv[1:]
src = open("/lab/v25/bench/cmp25.py").read(); ns = {}; exec("\n".join(l for l in src.split("\n") if l.startswith(("import", "def net", "    ex, sb", "    ex =", "    return"))) , ns); net = ns["net"]
R = [r for f in files for r in json.load(open(f))]; P = [r for r in R if r["program"] and r["program"]["x"] is not None]
mine = pd.DataFrame([dict(date=r["day"], p=net(r["program"]["e"], r["program"]["x"]) / (r["program"]["e"] * 65), n=net(r["program"]["e"], r["program"]["x"]), set=r["set"]) for r in P])
eng = pd.read_csv("/lab/edge/t2_trend.csv")
rng = np.random.default_rng(11)
def chance(d):
    wk = pd.to_datetime(d.date).dt.to_period("W-SUN").astype(str); g = d.groupby(wk).p.agg(["sum", "count"]).to_numpy(float); i = rng.integers(0, len(g), (20000, len(g))); m = g[i, 0].sum(1) / g[i, 1].sum(1); return 100 * (m > 0).mean(), 100 * np.quantile(m, .025), 100 * np.quantile(m, .975)
def show(t, d):
    c, a, b = chance(d); w, l = d.n[d.n > 0].sum(), -d.n[d.n < 0].sum(); print(f"{t:52s} {len(d):4d} trades {100*d.p.mean():+6.2f}% ({a:+.1f} to {b:+.1f}) won {100*(d.n>0).mean():.0f}% pf {w/l:.2f} chance {c:.1f}%")
oth = eng[eng.set.isin(["C", "D1", "D2"])]; N = eng[eng.set.isin(["A1", "A2", "A3", "B"])]
show("engine: all markets (the judged number)", eng); show("program's own NIFTY fills + the other markets", pd.concat([mine, oth])); show("engine: NIFTY alone", N); show("program's own fills: NIFTY alone", mine)
for s in ("A1", "A2", "A3", "B"): show(f"   {s} engine", N[N.set == s]); show(f"   {s} program", mine[mine.set == s])
