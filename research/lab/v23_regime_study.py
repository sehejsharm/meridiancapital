"""Runner for the v23 regime study (v23_regime.py). Results go OUTSIDE the repository.

    MERIDIAN_LAB_DATA=<data> python -I v23_regime_study.py <out dir> <stage>

PRE-REGISTERED before any result was looked at (Dec 2026)
----------------------------------------------------------
Selection on P1 ONLY (trades before 2024-03-22, `v23.P1_END`); P2 is the holdout for a shortlist of at most 5.

Stage A (variants): the base's exit settings moved one at a time (VARIANTS, 29 variants), each run on all trades with
  and without Rs 1 slippage, per-trade results saved. A regime rule's result on a trade is the result of the variant
  it applies to that trade, so every regime combination is scored from these runs (checked against a real run of each
  shortlisted rule).
Stage B (regime selection): REGIME_VARS (10 entry-time variables), two regimes each, cut at the variable's P1 median
  (dte: 2-3 vs 4-6). Per variable, per regime, per variant: per-trade gain over the base on P1 trades of that regime;
  its mean is shrunk toward the same variant's mean over ALL P1 trades (empirical Bayes: B = tau^2 / (tau^2 + se^2),
  tau^2 = the between-cell variance of the variant's regime means less their mean squared standard error, floored at
  0). Each regime takes the variant with the highest shrunk total gain if it is positive, else keeps the base. The 10
  resulting rules are ranked by shrunk total gain; a rule must also have P1 net, PF, Sharpe up and P1 drawdown not
  deeper. The top 5 go to P2.
Stage C (volatility path, `VolPath`): CARRY grid VOLPATH (45 variants), ranked on P1 net gain with P1 PF, Sharpe up
  and P1 drawdown not deeper; top 5 to P2.
AMENDMENT 1 (after stage B, before any P2 number was looked at). Stage B picked "floor on every trade" (undoing the
  base's own entry-IV filter, which was found on 2024-26) in both regimes of every variable: shrinkage toward the
  pooled mean found no regime heterogeneity, and only the pooled P1 gain of `flon` survived. That is not a regime
  rule and is known to lose on 2024-26. Stage B2: the same, but (i) the floor-filter variants flon / floff are
  excluded (the base's IV filter is itself a regime split), and (ii) the regime mean is shrunk toward ZERO (the base),
  B = tau_v^2 / (tau_v^2 + se^2) with tau_v^2 = max(0, mean of the variant's squared cell means - mean squared se).
  Shortlist: up to 5 rules with positive shrunk gain and P1 net / PF / Sharpe up, drawdown not deeper.
Stage C2 (ARMPROB, added after stage C failed everywhere): for a trade not yet at +be, held >= 30 minutes, the
  driftless probability that the option reaches +be before 15:09 (NIFTY must move (entry x (1+be) - close) / |delta|,
  reflection principle with the contract's IV now: P = 2 (1 - Phi(move / (S sigma_min sqrt(minutes left))))); sell
  at the next open when P < p. Grid p in (0.05, 0.10, 0.20) x from (any time, 13:30): 6 variants.
Stage D (best candidate): plateau (neighbouring cut-offs and settings), Rs 1 slippage, years, placebo (random regime
  labels in the same proportions, 2000 draws, and the selection-aware placebo: the whole stage-B selection rerun on
  random labels), `v23.report`, the paired bootstrap drawdown. BANKNIFTY / SENSEX via v23_cross.py (by hand).

RESULTS (Dec 2026; ratios and percentages only)
  * Stage A: the base is a local optimum in every setting taken alone (all 29 one-step moves lose in total, two are
    flat: stop 35%, late take-profit +50%).
  * Stage B / B2: no regime heterogeneity beyond chance on P1. 3 of 580 regime x variant cells have t > 2 (about 13
    expected by chance); random 50/50 splits give larger "best regime gains" than the ten real variables (99 of 100
    draws). Both B2 picks lost on P2. Shrinkage toward the pooled mean selected "floor on every trade" (P1 up, known
    to lose on 2024-26).
  * Stage C (CARRY, realised vs implied volatility since entry, 45 variants): every variant loses heavily on P1
    (about -20% to -95% of P1 net); the breakout's drift, not the option's carry, pays for these trades. The IV-drop
    (vega loss) variants lose less but still lose. Stage C2 (ARMPROB, 6 variants): every variant loses on P1.
    The "favourable 1-sigma move vs theta bleed + charges" test never fires: the favourable move is 2.4x or more of
    the cost on every losing minute (median 4x), because the move grows with sqrt(time left) and theta with time.
  * Stage D: `LowIVRevBrk` (post-hoc pick) passes `v23.gate`: net +2.4%, Rs 1 slippage +3.1%, PF +0.025, Sharpe
    +0.058, worst drawdown per lot 9% shallower, account drawdown 19.3% -> 17.4%, 5 of 6 years, 45 trades changed
    (37 better). But P2 adds only about 0.6% of P2 net (17 trades, paired t 0.36, label placebo p 0.27 on P2), the
    pre-registered shrinkage rejected it, SENSEX is about 5% worse and BANKNIFTY flat. Plateau: REVERSE_BRK 0.70-0.85
    with entry-IV cuts 0.14-0.20 are positive in both halves (some fail the account-drawdown test). Weak evidence.
"""
from __future__ import annotations

import json
import math
import os
import pickle
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import v23  # noqa: E402
import v23_regime as R  # noqa: E402

VARIANTS = {
    "stop25": dict(stop=0.25), "stop35": dict(stop=0.35),
    "be15": dict(be=0.15), "be25": dict(be=0.25),
    "w0_225": dict(w0=0.225), "w0_325": dict(w0=0.325),
    "w1_15": dict(w1=0.15), "w1_25": dict(w1=0.25),
    "run70": dict(run_at=0.70), "run110": dict(run_at=1.10),
    "ltp30": dict(ltp=0.30), "ltp50": dict(ltp=0.50), "ltpoff": dict(ltp=9.9),
    "ltpm150": dict(ltp_min=150), "ltpm210": dict(ltp_min=210),
    "flon": dict(fl_iv=9.0), "floff": dict(fl_iv=-1.0), "flT2000": dict(fl_T=2000), "flT3000": dict(fl_T=3000),
    "ivd03": dict(iv_d=0.03), "ivd05": dict(iv_d=0.05), "ivoff": dict(iv_d=None),
    "sig08": dict(sig_k=0.8), "sig12": dict(sig_k=1.2), "sigoff": dict(sig_k=None),
    "rb08": dict(rb_r=0.8), "rb12": dict(rb_r=1.2),
    "pd01": dict(pd_k=0.1), "pd03": dict(pd_k=0.3),
}
REGIME_VARS = ["iv", "ivrel", "vrp60", "vrp20d", "brk", "dte", "tod", "gap", "trend", "pdist"]
VOLPATH = ([dict(n_min=n, win=w, rho=r, prog=p) for n in (30, 60, 90) for w in (30, 60) for r in (0.5, 0.6, 0.7)
            for p in (0.0, None)]
           + [dict(n_min=n, win=60, rho=r, prog=0.0, iv_drop=0.01) for n in (30, 60, 90) for r in (0.5, 0.6, 0.7)])


def p1_mask():
    return [str(t["d"]) < v23.P1_END for t in v23.trades()]


def cuts():
    feats = [R.features(t) for t in v23.trades()]
    m = p1_mask()
    out = {}
    for v in REGIME_VARS:
        if v == "dte":
            out[v] = 3.0
            continue
        xs = sorted(f[v] for f, k in zip(feats, m) if k and f[v] is not None)
        out[v] = xs[len(xs) // 2]
    return out


def labels(var, cut):
    """1 = above the cut ('hi'), 0 = at or below ('lo'), None = unknown (keeps the base)."""
    return [None if R.features(t)[var] is None else int(R.features(t)[var] > cut) for t in v23.trades()]


def stage_a(out):
    res = {"base": ([r["net"] for r in v23.base()], [r["net"] for r in v23.base(1.0)])}
    keep = {"base": (v23.base(), v23.base(1.0))}
    for name, over in VARIANTS.items():
        t0 = time.time()
        a, b = v23.run(R.PBase(**over)), v23.run(R.PBase(**over), 1.0)
        res[name] = ([r["net"] for r in a], [r["net"] for r in b])
        keep[name] = (a, b)
        print(f"{name:10s} net {sum(res[name][0]) - sum(res['base'][0]):+10,.0f}  ({time.time() - t0:.1f}s)", flush=True)
    pickle.dump(keep, open(os.path.join(out, "variants.pkl"), "wb"))
    return keep


def combine(keep, lab_, choice, slip=0):
    """Per-trade results of a regime rule: trade i takes variant choice[label_i] (None label -> base)."""
    out = []
    for i, lb in enumerate(lab_):
        v = "base" if lb is None else (choice[lb] or "base")
        out.append(keep[v][slip][i])
    return out


def shrunk_choice(keep, lab_sets, mask, names=None):
    """Stage B selection. lab_sets: {var: labels}. Returns {var: (choice_lo, choice_hi, shrunk_total)}."""
    names = names or list(VARIANTS)
    base = [r["net"] for r in keep["base"][0]]
    cell = {}
    pool = {}
    for v in names:
        net = [r["net"] for r in keep[v][0]]
        d_all = [n - b for n, b, k in zip(net, base, mask) if k]
        pool[v] = sum(d_all) / len(d_all)
        for var, lab_ in lab_sets.items():
            for g in (0, 1):
                d = [n - b for n, b, k, lb in zip(net, base, mask, lab_) if k and lb == g]
                n = len(d)
                mu = sum(d) / n
                sd = math.sqrt(sum((x - mu) ** 2 for x in d) / max(1, n - 1))
                cell[(v, var, g)] = (mu, (sd / math.sqrt(n)) if n else 1e9, n)
    out = {}
    tau2 = {}
    for v in names:
        ms = [cell[(v, var, g)][0] for var in lab_sets for g in (0, 1)]
        se2 = [cell[(v, var, g)][1] ** 2 for var in lab_sets for g in (0, 1)]
        mbar = sum(ms) / len(ms)
        tau2[v] = max(0.0, sum((x - mbar) ** 2 for x in ms) / len(ms) - sum(se2) / len(se2))
    for var in lab_sets:
        pick, tot = [None, None], 0.0
        for g in (0, 1):
            best, bv = 0.0, None
            for v in names:
                mu, se, n = cell[(v, var, g)]
                B = tau2[v] / (tau2[v] + se * se) if tau2[v] + se * se > 0 else 0.0
                s = n * (pool[v] + B * (mu - pool[v]))
                if s > best:
                    best, bv = s, v
            pick[g] = bv
            tot += best
        out[var] = (pick[0], pick[1], tot)
    return out


def shrunk_choice0(keep, lab_sets, mask, names=None):
    """Stage B2 selection: regime means shrunk toward zero (the base). Returns {var: (lo, hi, shrunk_total)}."""
    names = names or [v for v in VARIANTS if v not in ("flon", "floff")]
    base = [r["net"] for r in keep["base"][0]]
    cell, tau2 = {}, {}
    for v in names:
        net = [r["net"] for r in keep[v][0]]
        for var, lab_ in lab_sets.items():
            for g in (0, 1):
                d = [n - b for n, b, k, lb in zip(net, base, mask, lab_) if k and lb == g]
                n = len(d)
                mu = sum(d) / n
                sd = math.sqrt(sum((x - mu) ** 2 for x in d) / max(1, n - 1))
                cell[(v, var, g)] = (mu, sd / math.sqrt(n), n)
        ms = [cell[(v, var, g)][0] for var in lab_sets for g in (0, 1)]
        se2 = [cell[(v, var, g)][1] ** 2 for var in lab_sets for g in (0, 1)]
        tau2[v] = max(0.0, sum(x * x for x in ms) / len(ms) - sum(se2) / len(se2))
    out = {}
    for var in lab_sets:
        pick, tot = [None, None], 0.0
        for g in (0, 1):
            best, bv = 0.0, None
            for v in names:
                mu, se, n = cell[(v, var, g)]
                B = tau2[v] / (tau2[v] + se * se) if tau2[v] + se * se > 0 else 0.0
                s = n * B * mu
                if s > best:
                    best, bv = s, v
            pick[g] = bv
            tot += best
        out[var] = (pick[0], pick[1], tot)
    return out


def stage_b2(out, keep):
    cu = cuts()
    m = p1_mask()
    lab_sets = {v: labels(v, cu[v]) for v in REGIME_VARS}
    sel = shrunk_choice0(keep, lab_sets, m)
    rows = []
    for var, (lo, hi, tot) in sorted(sel.items(), key=lambda kv: -kv[1][2]):
        res = combine(keep, lab_sets[var], (lo, hi))
        ok, q = p1_ok(res)
        rows.append(dict(var=var, cut=cu[var], lo=lo, hi=hi, shrunk=tot, p1ok=ok, **{k: q[k] for k in
                    ("dnet", "dpf", "dsharpe", "ddd")}))
        print(f"{var:7s} cut {cu[var]:.4f}  lo {lo or 'base':8s} hi {hi or 'base':8s} shrunk {tot:+9,.0f}  "
              f"P1 dnet {q['dnet']:+9,.0f} dpf {q['dpf']:+.3f} dsh {q['dsharpe']:+.3f} ddd {q['ddd']:+8,.0f} "
              f"{'OK' if ok else '--'}", flush=True)
    json.dump(dict(cuts=cu, rows=rows), open(os.path.join(out, "stage_b2.json"), "w"), indent=1, default=str)
    return rows


def p1_ok(res):
    q = v23.p1(None, res)
    return q["dnet"] > 0 and q["dpf"] > 0 and q["dsharpe"] > 0 and q["ddd"] >= -1e-6, q


def stage_b(out, keep):
    cu = cuts()
    m = p1_mask()
    lab_sets = {v: labels(v, cu[v]) for v in REGIME_VARS}
    sel = shrunk_choice(keep, lab_sets, m)
    rows = []
    for var, (lo, hi, tot) in sorted(sel.items(), key=lambda kv: -kv[1][2]):
        res = combine(keep, lab_sets[var], (lo, hi))
        ok, q = p1_ok(res)
        rows.append(dict(var=var, cut=cu[var], lo=lo, hi=hi, shrunk=tot, p1ok=ok, **{k: q[k] for k in
                    ("dnet", "dpf", "dsharpe", "ddd")}))
        print(f"{var:7s} cut {cu[var]:.4f}  lo {lo or 'base':8s} hi {hi or 'base':8s} shrunk {tot:+9,.0f}  "
              f"P1 dnet {q['dnet']:+9,.0f} dpf {q['dpf']:+.3f} dsh {q['dsharpe']:+.3f} ddd {q['ddd']:+8,.0f} "
              f"{'OK' if ok else '--'}", flush=True)
    json.dump(dict(cuts=cu, rows=rows), open(os.path.join(out, "stage_b.json"), "w"), indent=1, default=str)
    return rows


def stage_c(out):
    rows = []
    for i, kw in enumerate(VOLPATH):
        res = v23.run(R.VolPath(**kw))
        ok, q = p1_ok(res)
        ch = v23.changed(res)
        rows.append(dict(i=i, kw=kw, p1ok=ok, nchg=ch[0], **{k: q[k] for k in ("dnet", "dpf", "dsharpe", "ddd")}))
        print(f"{i:2d} {kw}  P1 dnet {q['dnet']:+9,.0f} dpf {q['dpf']:+.3f} dsh {q['dsharpe']:+.3f} "
              f"ddd {q['ddd']:+8,.0f} chg {ch[0]} {'OK' if ok else '--'}", flush=True)
    json.dump(rows, open(os.path.join(out, "stage_c.json"), "w"), indent=1, default=str)
    return rows


def p2_of(res, res1=None):
    b, c = v23.stats(v23.base(), "P2"), v23.stats(res, "P2")
    d = dict(dnet=c["net"] - b["net"], dpf=c["pf"] - b["pf"], dsharpe=c["sharpe"] - b["sharpe"],
             ddd=c["maxdd"] - b["maxdd"])
    if res1 is not None:
        d["dnet1"] = v23.stats(res1, "P2")["net"] - v23.stats(v23.base(1.0), "P2")["net"]
    return d


def placebo_labels(keep, lab_, choice, n=2000, seed=5):
    """Random regime labels with the same proportions (unknowns kept): share of draws whose full-sample and P2 net
    gain over the base is at least the real labels'."""
    base = [r["net"] for r in keep["base"][0]]
    m = p1_mask()
    real = combine(keep, lab_, choice)
    g_all = sum(r["net"] for r in real) - sum(base)
    g_p2 = sum(r["net"] - b for r, b, k in zip(real, base, m) if not k)
    known = [i for i, lb in enumerate(lab_) if lb is not None]
    vals = [lab_[i] for i in known]
    rng = random.Random(seed)
    hit_all = hit_p2 = 0
    for _ in range(n):
        rng.shuffle(vals)
        lb = list(lab_)
        for i, v in zip(known, vals):
            lb[i] = v
        x = combine(keep, lb, choice)
        hit_all += sum(r["net"] for r in x) - sum(base) >= g_all - 1e-9
        hit_p2 += sum(r["net"] - b for r, b, k in zip(x, base, m) if not k) >= g_p2 - 1e-9
    return hit_all / n, hit_p2 / n


def placebo_selection(keep, var, n=300, seed=9):
    """Selection-aware placebo: the stage-B selection rerun on random labels (same proportions as `var`'s real
    labels); returns the list of (P1 shrunk total, P2 net gain) of the selected rule per draw."""
    cu = cuts()
    real = labels(var, cu[var])
    m = p1_mask()
    base = [r["net"] for r in keep["base"][0]]
    known = [i for i, lb in enumerate(real) if lb is not None]
    vals = [real[i] for i in known]
    rng = random.Random(seed)
    out = []
    for _ in range(n):
        rng.shuffle(vals)
        lb = list(real)
        for i, v in zip(known, vals):
            lb[i] = v
        lo, hi, tot = shrunk_choice(keep, {"rand": lb}, m)["rand"]
        x = combine(keep, lb, (lo, hi))
        out.append((tot, sum(r["net"] - b for r, b, k in zip(x, base, m) if not k)))
    return out


if __name__ == "__main__":
    OUT, STAGE = sys.argv[1], sys.argv[2]
    os.makedirs(OUT, exist_ok=True)
    if STAGE == "A":
        stage_a(OUT)
    elif STAGE == "B":
        stage_b(OUT, pickle.load(open(os.path.join(OUT, "variants.pkl"), "rb")))
    elif STAGE == "B2":
        stage_b2(OUT, pickle.load(open(os.path.join(OUT, "variants.pkl"), "rb")))
    elif STAGE == "C":
        stage_c(OUT)
    elif STAGE == "C2":
        rows = []
        for p in (0.05, 0.10, 0.20):
            for frm in (None, "13:30"):
                res = v23.run(R.ArmProb(p=p, from_hm=frm))
                ok, q = p1_ok(res)
                ch = v23.changed(res)
                rows.append(dict(p=p, frm=frm, p1ok=ok, nchg=ch[0], **{k: q[k] for k in ("dnet", "dpf", "dsharpe", "ddd")}))
                print(f"p {p} from {frm}  P1 dnet {q['dnet']:+9,.0f} dpf {q['dpf']:+.3f} dsh {q['dsharpe']:+.3f} "
                      f"ddd {q['ddd']:+8,.0f} chg {ch[0]} {'OK' if ok else '--'}", flush=True)
        json.dump(rows, open(os.path.join(OUT, "stage_c2.json"), "w"), indent=1, default=str)


# ------------------------------------------------------------------------------------------------------------------
# Stage D: checks of the two rules that passed the gate. NOTE: both are POST-HOC picks - the two largest raw P1 cells
# (iv lo -> rb_r 0.8; trend hi -> late take-profit +50%, the base-ward half step of "off"), looked at after the
# pre-registered shrinkage (stage B2) had rejected them. P2 was looked at once for each (with three others: five P2
# looks in all, the pre-registered limit).
# ------------------------------------------------------------------------------------------------------------------
def runs_for(over_list, out):
    path = os.path.join(out, "plateau_runs.pkl")
    have = pickle.load(open(path, "rb")) if os.path.exists(path) else {}
    for over in over_list:
        key = json.dumps(over, sort_keys=True)
        if key not in have:
            have[key] = (v23.run(R.PBase(**over)), v23.run(R.PBase(**over), 1.0))
    pickle.dump(have, open(path, "wb"))
    return have


def regime_res(var, cut, run_lo, run_hi):
    """Per-trade results: (lo results if feature <= cut, hi results if above, base if unknown) from full runs."""
    b = (v23.base(), v23.base(1.0))
    lab_ = labels(var, cut)
    pick = lambda lb, s: (b if lb is None else (run_hi if lb else run_lo))[s]  # noqa: E731
    return ([pick(lb, 0)[i] for i, lb in enumerate(lab_)], [pick(lb, 1)[i] for i, lb in enumerate(lab_)])


def plateau(out, var, side, key, values, cut_list):
    """Gate and deltas over neighbouring cut-offs and settings for a one-regime rule (the other regime = base)."""
    have = runs_for([{key: v} for v in values], out)
    b = (v23.base(), v23.base(1.0))
    rows = []
    for v in values:
        r = have[json.dumps({key: v}, sort_keys=True)]
        for cut in cut_list:
            lo, hi = (r, b) if side == "lo" else (b, r)
            res, res1 = regime_res(var, cut, lo, hi)
            ok, why = v23.gate(None, res, res1)
            q, p2 = v23.p1(None, res), p2_of(res, res1)
            s = v23.stats(res)
            rows.append(dict(val=v, cut=cut, ok=ok, why=why, dnet=s["net"] - v23.stats(b[0])["net"], dp1=q["dnet"],
                             dp2=p2["dnet"], dsharpe=s["sharpe"] - v23.stats(b[0])["sharpe"],
                             ddd=s["maxdd"] - v23.stats(b[0])["maxdd"]))
            x = rows[-1]
            print(f"{key}={v} {var}{'<=' if side == 'lo' else '>'}{cut}: dnet {x['dnet']:+8,.0f} P1 {x['dp1']:+8,.0f} "
                  f"P2 {x['dp2']:+7,.0f} dSh {x['dsharpe']:+.3f} dDD {x['ddd']:+7,.0f} {'PASS' if ok else 'fail ' + ','.join(why)}",
                  flush=True)
    return rows
