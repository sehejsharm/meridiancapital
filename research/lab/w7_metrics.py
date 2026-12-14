"""Common scoring for every study (rebuilt 14 Dec 2026).

    import sys; sys.path.insert(0, LAB); import lab, w7_metrics as M
    base = M.v19_results()                       # v19 on the 737 trades (and slip=1)
    print(M.table(base, cand, cand1)); ok, why = M.pass_test(base, cand, cand1)
Sharpe/Sortino are daily over every NSE session in the period (no-trade days = 0), annualised with sqrt(252).
"""
from __future__ import annotations
import collections, math, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import lab
P1_END = "2024-03-22"
SESSIONS = 1240


def v19_rule():
    return lab.V19(sig_k=1.0)


def v19_results(trades=None):
    t = trades or lab.load("all"); r = v19_rule()
    return lab.run(t, r), lab.run(t, r, slip=1.0)


def stats(res):
    r = sorted(res, key=lambda x: str(x["d"])); n = [x["net"] for x in r]
    w = [v for v in n if v > 0]; l = [v for v in n if v <= 0]
    p1 = sum(x["net"] for x in r if str(x["d"]) < P1_END)
    run = wr = 0.0
    for v in n: run = min(0.0, run + v); wr = min(wr, run)
    c = pk = dd = 0.0
    for v in n: c += v; pk = max(pk, c); dd = min(dd, c - pk)
    daily = collections.defaultdict(float)
    for x in r: daily[str(x["d"])[:10]] += x["net"]
    vals = list(daily.values()) + [0.0] * max(0, SESSIONS - len(daily))
    mu = sum(vals) / len(vals); sd = math.sqrt(sum((v - mu) ** 2 for v in vals) / len(vals)) or 1e-9
    dn = math.sqrt(sum(min(0.0, v) ** 2 for v in vals) / len(vals)) or 1e-9
    yr = collections.defaultdict(float)
    for x in r: yr[str(x["d"])[:4]] += x["net"]
    return dict(n=len(n), net=sum(n), p1=p1, p2=sum(n) - p1, win=len(w) / max(1, len(n)),
                aw=sum(w) / max(1, len(w)), al=sum(l) / max(1, len(l)),
                pf=sum(w) / max(1e-9, -sum(l)), sharpe=mu / sd * math.sqrt(252), sortino=mu / dn * math.sqrt(252),
                maxdd=dd, worst_run=wr, years=dict(yr))


def pass_test(base, cand, cand1):
    b, b1, c, c1 = stats(base[0]), stats(base[1]), stats(cand), stats(cand1)
    why = []
    if not (c["p1"] > b["p1"] and c["p2"] >= b["p2"]): why.append("1: not up in P1 and not-down in P2")
    if not (c1["p1"] > b1["p1"] and c1["p2"] >= b1["p2"]): why.append("2: fails with Rs1 slippage")
    def wr(res, early):
        s = [x for x in res if (str(x["d"]) < P1_END) == early]; return stats(s)["worst_run"] if s else 0
    for early in (True, False):
        if wr(cand, early) < wr(base[0], early) - 1e-6: why.append(f"3: deeper worst run in {'P1' if early else 'P2'}")
    yb = sum(c["years"].get(y, 0) >= v for y, v in b["years"].items())
    if yb < 4: why.append(f"4: better/equal in only {yb}/6 years")
    return (not why), why


def table(base, cand, cand1=None, name="candidate"):
    b, b1, c = stats(base[0]), stats(base[1]), stats(cand)
    rows = [("trades", "n", "{:.0f}"), ("net", "net", "{:,.0f}"), ("P1 <2024-03-22", "p1", "{:,.0f}"), ("P2", "p2", "{:,.0f}"),
            ("win rate", "win", "{:.1%}"), ("avg win", "aw", "{:,.0f}"), ("avg loss", "al", "{:,.0f}"), ("profit factor", "pf", "{:.2f}"),
            ("Sharpe (daily, ann.)", "sharpe", "{:.2f}"), ("Sortino", "sortino", "{:.2f}"), ("max drawdown", "maxdd", "{:,.0f}"), ("worst losing run", "worst_run", "{:,.0f}")]
    out = [f"| metric | base | {name} |", "|---|---|---|"]
    for lab_, k, f in rows: out.append(f"| {lab_} | {f.format(b[k])} | {f.format(c[k])} |")
    if cand1 is not None:
        out.append(f"| net, Rs1 slippage | {b1['net']:,.0f} | {stats(cand1)['net']:,.0f} |")
    return "\n".join(out)
