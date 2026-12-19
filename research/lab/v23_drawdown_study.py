"""Runner for the v23 DRAWDOWN family (`v23_drawdown.py`). Results go to an output directory outside the repository.

    MERIDIAN_LAB_DATA=<data> python -I v23_drawdown_study.py <out dir> <stage>

Stages (every grid written down before it was run; selection on 2021-24 = P1 ONLY):
  check   : the rules with no effect reproduce the base trade for trade.
  fit     : the DeadState models fitted on P1 states only (the frozen coefficients in v23_drawdown.py), and the value
            of holding against P(win) in each half.
  serial  : serial dependence of the base's outcomes, per half (runs test, Markov transitions, after k losses,
            autocorrelation and Ljung-Box of trade and monthly P&L, loss-count dispersion by week and month).
  tail    : where the base's losses come from (exit reasons) and the average make-up of the worst drawdown
            window over month-block bootstrap paths.
  grid    : the pre-registered grids, P1 numbers only (A: DeadState p / ev, S: OptSigmaStop, P: AfternoonDead,
            B: SeqTight, C: DayTight). A variant is eligible when on P1 it raises net, PF and Sharpe and does not
            deepen P1's worst drawdown; eligible variants are ranked by the P1 Sharpe gain.
  holdout : the shortlist (at most 5, from `grid`, as JSON labels in env LABELS) on P2, with the full v23.report
            of each.
  best    : the P1-best variant: years, a timing placebo and a selection placebo.
The P1 tercile cut-offs used by stage C (IV_LO, PR_LO, CHAN_LO below) were computed on 2021-24 trades only.
"""
from __future__ import annotations

import collections
import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v23  # noqa: E402
import v23_drawdown as D  # noqa: E402

OUT = sys.argv[1] if len(sys.argv) > 1 else "."
STAGE = sys.argv[2] if len(sys.argv) > 2 else "grid"

IV_LO, PR_LO, CHAN_LO = 0.1261, 0.0073, 0.0030      # P1 lower terciles (entry IV, previous range, channel height)


def grid():
    g = []
    for ps in (0.05, 0.08, 0.10, 0.12, 0.15, 0.20):                          # A: 18
        for mh in (15, 60, 120):
            g.append(("A", f"DeadState(p_star={ps}, min_held={mh})", lambda ps=ps, mh=mh: D.DeadState(ps, mh)))
    for c in (0, 200, 400):                                                  # A-ev: 9
        for mh in (15, 60, 120):
            g.append(("A", f"DeadState(mode='ev', c={c}, min_held={mh})",
                      lambda c=c, mh=mh: D.DeadState(min_held=mh, mode="ev", c=c)))
    for m in (1.0, 1.25, 1.5, 2.0):                                          # S: 8
        for tm in (5, 15):
            g.append(("S", f"OptSigmaStop(m={m}, t_min={tm})", lambda m=m, tm=tm: D.OptSigmaStop(m, tm)))
    for hm in ("13:00", "13:30", "14:00"):                                   # P: 6
        for b in (0.10, 0.15):
            g.append(("P", f"AfternoonDead('{hm}', 0.10, {b})", lambda hm=hm, b=b: D.AfternoonDead(hm, 0.10, b)))
    for trig in (("losses", 2), ("losses", 3), ("dd", 10000)):              # B: 6
        for act in (("stop", 0.25), ("sig", 0.75)):
            g.append(("B", f"SeqTight({trig}, {act})", lambda trig=trig, act=act: D.SeqTight(trig, act)))
    flags = (("iv_lo", IV_LO), ("pr_lo", PR_LO), ("chan_lo", CHAN_LO), ("late", "11:30"), ("dte", 2), ("side", "CE"))
    for fl in flags:                                                         # C: 18
        for act in (("stop", 0.25), ("sig", 0.75), ("rb", 0.75)):
            g.append(("C", f"DayTight({fl}, {act})", lambda fl=fl, act=act: D.DayTight(fl, act)))
    return g


def run(rule, slip=0.0):
    return D.run_seq(rule, slip) if isinstance(rule, D.SeqTight) else v23.run(rule, slip)


def stage_check():
    b = v23.base()
    for rule in (D.DayTight(("dte", 99)), D.SeqTight(("losses", 999)), D.DeadState(p_star=0.0),
                 D.OptSigmaStop(m=99.0), D.AfternoonDead("16:00")):
        r = run(rule)
        same = sum((x["why"], x["xhm"], round(x["exit"], 2)) == (y["why"], y["xhm"], round(y["exit"], 2))
                   for x, y in zip(b, r))
        print(f"{rule.name:45s} identical to the base on {same}/{len(b)}")


def stage_grid():
    rows = []
    for fam, label, mk in grid():
        res = run(mk())
        p = v23.p1(mk(), res)
        ch = v23.changed([r for r in res if str(r["d"]) < v23.P1_END],
                         [r for r in v23.base() if str(r["d"]) < v23.P1_END])
        ok = p["dnet"] > 0 and p["dpf"] > 0 and p["dsharpe"] > 0 and p["ddd"] >= -1e-6
        rows.append(dict(fam=fam, label=label, eligible=ok, n_changed_p1=ch[0], **{k: p[k] for k in
                                                                                  ("dnet", "dpf", "dsharpe", "dsortino", "ddd")}))
        print(f"{fam} {label:55s} P1 dnet {p['dnet']:+9,.0f} dpf {p['dpf']:+.3f} dsh {p['dsharpe']:+.3f} "
              f"ddd {p['ddd']:+8,.0f} changed {ch[0]:3d} {'ELIGIBLE' if ok else ''}", flush=True)
    with open(os.path.join(OUT, "grid.json"), "w") as fh:
        json.dump(rows, fh, indent=1)
    el = sorted([r for r in rows if r["eligible"]], key=lambda r: -r["dsharpe"])
    print(f"\n{len(rows)} variants, {len(el)} eligible on P1; shortlist (top 5 by P1 Sharpe gain):")
    for r in el[:5]:
        print("  ", r["label"], round(r["dsharpe"], 3), round(r["dnet"]))


def stage_holdout(labels):
    lookup = {label: mk for _, label, mk in grid()}
    for label in labels:
        mk = lookup[label]
        res, res1 = run(mk()), run(mk(), 1.0)
        b, c = v23.stats(v23.base(), "P2"), v23.stats(res, "P2")
        b1, c1 = v23.stats(v23.base(1.0), "P2"), v23.stats(res1, "P2")
        print(f"{label:55s} P2 dnet {c['net'] - b['net']:+9,.0f} (slip {c1['net'] - b1['net']:+,.0f}) "
              f"dpf {c['pf'] - b['pf']:+.3f} dsh {c['sharpe'] - b['sharpe']:+.3f} ddd {c['maxdd'] - b['maxdd']:+,.0f}")
        v23.report(mk(), res, res1)


def stage_serial():
    import numpy as np
    from scipy import stats as st
    from statsmodels.stats.diagnostic import acorr_ljungbox
    b = v23.base()
    halves = (("P1", [r for r in b if str(r["d"]) < v23.P1_END]), ("P2", [r for r in b if str(r["d"]) >= v23.P1_END]),
              ("all", b))
    for name, res in halves:
        x = np.array([r["net"] for r in res])
        w = (x > 0).astype(int)
        n, n1 = len(w), int(w.sum())
        n0 = n - n1
        runs = 1 + int((np.diff(w) != 0).sum())
        mu = 2 * n1 * n0 / n + 1
        z = (runs - mu) / math.sqrt((mu - 1) * (mu - 2) / (n - 1))
        a = collections.Counter(zip(w[:-1], w[1:]))
        tab = np.array([[a[(0, 0)], a[(0, 1)]], [a[(1, 0)], a[(1, 1)]]])
        print(f"{name}: n={n} win={w.mean():.3f} runs={runs} (expected {mu:.1f}) z={z:+.2f} p={2 * st.norm.sf(abs(z)):.3f}; "
              f"P(win|win)={a[(1, 1)] / (a[(1, 1)] + a[(1, 0)]):.3f} P(win|loss)={a[(0, 1)] / (a[(0, 1)] + a[(0, 0)]):.3f} "
              f"chi2 p={st.chi2_contingency(tab)[1]:.3f}")
        for k in (2, 3, 4):
            nx = [x[i] for i in range(k, n) if w[i - k:i].sum() == 0]
            print(f"   after {k} losses in a row: n={len(nx)} P(win)={np.mean([v > 0 for v in nx]):.3f} "
                  f"mean/overall mean={np.mean(nx) / x.mean():.2f}")
        lb = acorr_ljungbox(x, lags=[1, 5, 10, 20], return_df=True).lb_pvalue.round(3).tolist()
        print("   trade P&L acf 1-5:", np.round([np.corrcoef(x[:-l], x[l:])[0, 1] for l in range(1, 6)], 3).tolist(),
              "Ljung-Box p (1,5,10,20):", lb)
        for key in ("week", "month"):
            g = collections.defaultdict(list)
            for r in res:
                d = str(r["d"])
                g[d[:7] if key == "month" else str(np.datetime64(d, "D").astype("datetime64[W]"))].append(r["net"] <= 0)
            cnt = np.array([sum(v) for v in g.values()])
            m = np.array([len(v) for v in g.values()])
            p = cnt.sum() / m.sum()
            chi = float((((cnt - m * p) ** 2) / (m * p * (1 - p))).sum())
            print(f"   {key}: loss-count dispersion chi2/dof={chi / (len(cnt) - 1):.2f} p(overdispersed)="
                  f"{st.chi2.sf(chi, len(cnt) - 1):.3f}")
        mo = collections.defaultdict(float)
        for r in res:
            mo[str(r["d"])[:7]] += r["net"]
        mv = np.array([mo[k] for k in sorted(mo)])
        print(f"   monthly P&L acf1={np.corrcoef(mv[:-1], mv[1:])[0, 1]:+.3f} Ljung-Box p (1,3,6)="
              f"{acorr_ljungbox(mv, lags=[1, 3, 6], return_df=True).lb_pvalue.round(3).tolist()}")


def stage_tail(n=2000, seed=7):
    """Exit reasons of the base: share of all losses, and the average make-up of the worst drawdown window over
    month-block bootstrap paths (the same resampling as v23.boot_dd)."""
    import random
    b = sorted(v23.base(), key=lambda r: (str(r["d"]), r.get("xhm", "")))
    tot_loss = -sum(r["net"] for r in b if r["net"] < 0)
    by = collections.defaultdict(list)
    for r in b:
        by[r["why"]].append(r["net"])
    print("reason   trades  share of all losses  share of all gains")
    tot_gain = sum(r["net"] for r in b if r["net"] > 0)
    for k, v in sorted(by.items(), key=lambda kv: sum(kv[1])):
        print(f"  {k:8s} {len(v):4d}  {-sum(x for x in v if x < 0) / tot_loss:6.1%}  {sum(x for x in v if x > 0) / tot_gain:6.1%}")
    months = collections.defaultdict(list)
    for r in b:
        months[str(r["d"])[:7]].append(r)
    keys = sorted(months)
    rng = random.Random(seed)
    comp = collections.defaultdict(float)
    dd_tot = 0.0
    for _ in range(n):
        path = [r for _ in keys for r in months[rng.choice(keys)]]
        c = pk = 0.0
        best = (0.0, 0, 0)
        pki = 0
        for i, r in enumerate(path):
            c += r["net"]
            if c > pk:
                pk, pki = c, i + 1
            if c - pk < best[0]:
                best = (c - pk, pki, i + 1)
        dd, a, z = best
        dd_tot += dd
        for r in path[a:z]:
            comp[(r["why"], r["net"] < 0)] += r["net"]
    print(f"\nworst bootstrap drawdown, mean make-up (share of the mean worst drawdown, {n} paths):")
    for (why, neg), v in sorted(comp.items(), key=lambda kv: kv[1]):
        print(f"  {why:8s} {'losers' if neg else 'winners'}  {v / dd_tot:+7.1%}")


def _sell_nets(t, k_from_hm, k_end):
    """Per-lot nets of selling trade t at the next open after each close from clock `k_from_hm` up to (not incl.)
    the base's decision index k_end."""
    import lab
    e = float(t["entry"])
    out = []
    for k in range(max(0, k_end)):
        if t["hm"][k] < k_from_hm or t["hm"][k] >= "15:09" or k + 1 >= len(t["hm"]):
            continue
        x = float(t["o"][k + 1])
        out.append((x - e) * lab.LOT - lab.charges(e, x))
    return out


def stage_best(seed=11, n=2000):
    """Checks of the P1-best variant (AfternoonDead 13:00, never +10%, close <= -10%): years, both placebos, and the
    conditional value of holding in its region in each half."""
    import random
    T, b = v23.trades(), v23.base()
    rule = D.AfternoonDead("13:00", 0.10, 0.10)
    c = v23.run(rule)
    yb, yc = v23.stats(b)["years"], v23.stats(c)["years"]
    print("years, candidate minus base (per lot):", {y: round(yc[y] - yb[y]) for y in sorted(yb)})
    for per in ("P1", "P2"):
        idx = [i for i in range(len(b)) if (str(b[i]["d"]) < v23.P1_END) == (per == "P1")]
        ch = [i for i in idx if (b[i]["why"], b[i]["xhm"]) != (c[i]["why"], c[i]["xhm"])]
        print(f"{per}: changed {len(ch)} trades, sum of changes {sum(c[i]['net'] - b[i]['net'] for i in ch):+,.0f}")
    pv = v23.placebo_exits(c, lambda i: _sell_nets(T[i], "13:00", b[i]["k"]), n=n, seed=seed)
    print(f"timing placebo (same trades, random sale minute from 13:00): p = {pv:.3f}")
    # selection placebo: the same number of trades drawn from those open at 13:00 that had not reached +10% by then
    pool = []
    for i, (t, r) in enumerate(zip(T, b)):
        ks = [k for k in range(max(0, r["k"])) if t["hm"][k] == "13:00"]
        if ks and max([float(t["entry"])] + [float(h) for h in t["h"][:ks[0] + 1]]) < float(t["entry"]) * 1.10:
            pool.append(i)
    ch = [i for i in range(len(b)) if (b[i]["why"], b[i]["xhm"]) != (c[i]["why"], c[i]["xhm"])]
    got = sum(c[i]["net"] - b[i]["net"] for i in ch)
    rng = random.Random(seed)
    hits = 0
    for _ in range(n):
        s_ = 0.0
        for i in rng.sample(pool, min(len(ch), len(pool))):
            alt = _sell_nets(T[i], "13:00", b[i]["k"])
            s_ += (rng.choice(alt) - b[i]["net"]) if alt else 0.0
        hits += s_ >= got
    print(f"selection placebo ({len(ch)} random trades of the {len(pool)} open at 13:00 below +10% so far, random "
          f"sale minute): p = {hits / n:.3f}")


def states():
    """One row per closed minute (held >= 1, before the base's exit decision, before 15:09) of every base trade:
    the state model's features, the base's final per-lot net, and the net of selling at the next open."""
    import lab
    import pandas as pd
    rows = []
    for i, (t, r) in enumerate(zip(v23.trades(), v23.base())):
        e, best, n = float(t["entry"]), float(t["entry"]), len(t["hm"])
        for k in range(max(0, r["k"])):
            if t["hm"][k] > "15:08":
                break
            best = max(best, float(t["h"][k]))
            held = lab.mins(t["hm"][k]) - lab.mins(t["ehm"])
            if held < 1:
                continue
            c = float(t["c"][k])
            px = float(t["o"][k + 1]) if k + 1 < n else c
            sell = (px - e) * lab.LOT - lab.charges(e, px)
            rows.append(dict(D.state_x(t, held, c, best, e), i=i, p1=str(t["d"]) < v23.P1_END, held=held,
                             hm=t["hm"][k], win=r["net"] > 0, final=r["net"], hold_minus_sell=r["net"] - sell))
    return pd.DataFrame(rows)


def stage_fit():
    """The DeadState models, fitted on 2021-24 (P1) states only: logistic P(ends profitable | state) on all states,
    OLS of (final net - net if sold now) on the under-water states. Then the value of holding by P(win) band."""
    import pandas as pd
    import statsmodels.api as sm
    df = states()
    df["zn"] = df.zn.clip(-3, 3)
    cols = ["const", "lh", "g", "mfe", "zn", "ce", "g_lh"]
    p1 = df[df.p1]
    lg = sm.Logit(p1.win.astype(float), p1[cols]).fit(disp=0)
    u = p1[p1.g < 0]
    ols = sm.OLS(u.hold_minus_sell, u[cols]).fit()
    print("logit:", lg.params.round(4).to_dict())
    print("ols  :", ols.params.round(1).to_dict())
    for per in (True, False):
        s = df[(df.p1 == per) & (df.g < 0)].copy()
        s["p"] = lg.predict(s[cols])
        s["band"] = pd.cut(s.p, [0, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5, 1])
        first = s.sort_values(["i", "held"]).groupby(["i", "band"], observed=True).first().reset_index()
        print("P1" if per else "P2", "under-water states, first minute of each trade in each P(win) band:")
        print(first.groupby("band", observed=True).agg(trades=("win", "size"), won=("win", "mean"),
                                                       hold_beats_sell_by=("hold_minus_sell", "mean")).round(3))


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    if STAGE == "check":
        stage_check()
    elif STAGE == "serial":
        stage_serial()
    elif STAGE == "tail":
        stage_tail()
    elif STAGE == "fit":
        stage_fit()
    elif STAGE == "best":
        stage_best()
    elif STAGE == "grid":
        stage_grid()
    elif STAGE == "holdout":
        stage_holdout(json.loads(os.environ["LABELS"]))
    else:
        raise SystemExit(f"unknown stage {STAGE}")
