"""v23 study (Dec 2026): improvements over "v22 prospect final".

"v22 prospect final" = v21 + IV_GAIN + the IV-filtered rupee profit floor = `v22r.Package`, the version built into
the v22 program and verified against it (`program_harness.py`). Every agent of the v23 study scores its candidates
with this module, so the numbers are comparable:

    import v23
    v23.report(MyRule())            # candidate vs base: per lot, 2 lots, account %, bootstrap drawdown, P1 / P2
    ok, why = v23.gate(MyRule())    # the owner's all-at-once gate (net, PF, Sharpe, Sortino, drawdown, halves, years)
    v23.p1(MyRule())                # 2021-24 ONLY: the numbers a candidate may be CHOSEN on (2024-26 is the holdout)

A candidate is a `lab.Rule`, normally a subclass of `v23.Base` (= v22r.Package) that adds or replaces exits:
  * stop_level(p): the price of a stop resting for the coming minute, from what was known when it began (p = the
    previous minute's close state). Must return max(super().stop_level(p), yours) unless it deliberately loosens.
  * on_close(s): a decision on a minute's close; a reason string sells at the NEXT minute's open. Call
    super().on_close(s) first and return its result when it is not None (the base's late take-profit, loser exits
    and IV_GAIN), unless you deliberately replace them.
  * Only data known at that moment (no look-ahead): the option's minute bars so far, NIFTY's minute bars so far,
    the contract's Black-Scholes IV / greeks at each close, the entry state. Real market data only.
  * Live-implementable: the program sees the option's price tick by tick (so its minute OHLC), NIFTY's minutes,
    and computes IV / greeks itself. Option volume / open interest are not tracked live (possible, but extra work).

Drawdown: the historical worst run is one path. `boot_dd` resamples the five years by calendar month (a block
bootstrap, so losing streaks stay together) and gives the distribution of the worst drawdown; `paired_dd` uses the
SAME resampled months for base and candidate and gives the probability that the candidate's worst drawdown is
shallower.
"""
from __future__ import annotations

import collections
import math
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import lab  # noqa: E402
import v22g  # noqa: E402
import v22r  # noqa: E402
import w7_metrics as M  # noqa: E402

P1_END = M.P1_END
BASE_NAME = "v22 prospect final"


class Base(v22r.Package):
    """v22 prospect final: v21 + IV_GAIN + the IV-filtered profit floor (v22r.Package), unchanged."""

    def __init__(self, name=None):
        super().__init__()                 # Package takes no arguments; change its settings as attributes after this
        self.name = name or BASE_NAME      # (e.g. self.fl_T, self.fl_ivmax, self.iv_d, self.iv_x)


_T: list | None = None
_BASE: dict = {}


def trades():
    global _T
    if _T is None:
        _T = lab.load()
    return _T


def run(rule, slip=0.0, which=None):
    t = trades() if which is None else which
    return lab.run(t, rule, slip=slip)


def base(slip=0.0):
    if slip not in _BASE:
        _BASE[slip] = run(Base(), slip)
    return _BASE[slip]


def stats(res, period=None):
    """w7_metrics.stats (period None / "P1" / "P2", each with its own session count for Sharpe and Sortino)."""
    return v22g.pstats(res, period)


def two(res):
    """The same trades on a two-lot position (130 qty), Angel's charges on the real quantity."""
    return [dict(r, net=(r["exit"] - r["entry"]) * 2 * lab.LOT - lab.charges(r["entry"], r["exit"], 2 * lab.LOT))
            for r in res]


def account(res, **kw):
    """v21's lot ladder from Rs 2,00,000 (account.run): drawdown in percent of the account."""
    import account as A
    return A.run(trades(), res, **kw)


def _months(res):
    by = collections.defaultdict(list)
    for r in sorted(res, key=lambda x: (str(x["d"]), x.get("xhm", ""))):
        by[str(r["d"])[:7]].append(r["net"])
    keys = sorted(by)
    return keys, by


def _maxdd(seq):
    c = pk = dd = 0.0
    for v in seq:
        c += v
        pk = max(pk, c)
        dd = min(dd, c - pk)
    return dd


def boot_dd(res, n=2000, seed=7):
    """Worst drawdown (per lot, Rs, negative) over n five-year paths built from calendar months drawn with
    replacement: (median, 95th percentile worst, 99th)."""
    keys, by = _months(res)
    rng = random.Random(seed)
    out = sorted(_maxdd([v for _ in keys for v in by[rng.choice(keys)]]) for _ in range(n))
    return out[n // 2], out[int(0.05 * n)], out[int(0.01 * n)]


def paired_dd(base_res, cand_res, n=2000, seed=7):
    """Same month draws for both: (P(candidate's worst drawdown shallower), base p50, cand p50, base p95, cand p95)."""
    kb, bb = _months(base_res)
    kc, bc = _months(cand_res)
    keys = sorted(set(kb) | set(kc))
    rng = random.Random(seed)
    db, dc, better = [], [], 0
    for _ in range(n):
        pick = [rng.choice(keys) for _ in keys]
        x = _maxdd([v for m in pick for v in bb.get(m, [])])
        y = _maxdd([v for m in pick for v in bc.get(m, [])])
        db.append(x)
        dc.append(y)
        better += y > x + 1e-9
    db.sort()
    dc.sort()
    return better / n, db[n // 2], dc[n // 2], db[int(0.05 * n)], dc[int(0.05 * n)]


def changed(cand_res, base_res=None):
    """Trades whose exit differs from the base: (count, better, worse, rupees gained, rupees lost), per lot."""
    base_res = base_res or base()
    d = [c["net"] - b["net"] for b, c in zip(base_res, cand_res)
         if (b["why"], b["xhm"], round(b["exit"], 2)) != (c["why"], c["xhm"], round(c["exit"], 2))]
    return (len(d), sum(x > 0 for x in d), sum(x < 0 for x in d), sum(x for x in d if x > 0),
            sum(x for x in d if x < 0))


def p1(rule, res=None):
    """Selection numbers on 2021-24 ONLY (trades before P1_END): candidate minus base."""
    res = res or run(rule)
    b, c = stats(base(), "P1"), stats(res, "P1")
    return dict(dnet=c["net"] - b["net"], dpf=c["pf"] - b["pf"], dsharpe=c["sharpe"] - b["sharpe"],
                dsortino=c["sortino"] - b["sortino"], ddd=c["maxdd"] - b["maxdd"], net=c["net"], pf=c["pf"],
                sharpe=c["sharpe"], maxdd=c["maxdd"])


def gate(rule, res=None, res1=None):
    """The all-at-once gate against v22 prospect final. (ok, reasons it fails). Passing needs ALL of:
    net, net with Rs 1 slippage, both halves (with and without slippage), profit factor, Sharpe, Sortino higher;
    worst drawdown per lot not deeper, worst drawdown on the account (ladder) not deeper, the bootstrap 95th
    percentile drawdown not deeper; at least 4 of 6 years better; the house test (worst run in each half)."""
    res = res or run(rule)
    res1 = res1 or run(rule, slip=1.0)
    ok, why = v22g.gate(base(), base(1.0), res, res1)
    ab, ac = account(base()), account(res)
    if ac["maxdd_pct"] < ab["maxdd_pct"] - 1e-9:
        why.append("account drawdown")
    pb, pc = boot_dd(base())[1], boot_dd(res)[1]
    if pc < pb - 1e-6:
        why.append("bootstrap p95 drawdown")
    return (not why), why


def report(rule, res=None, res1=None, show=True):
    res = res or run(rule)
    res1 = res1 or run(rule, slip=1.0)
    b, c = stats(base()), stats(res)
    b1, c1 = stats(base(1.0)), stats(res1)
    bp = {p: stats(base(), p) for p in ("P1", "P2")}
    cp = {p: stats(res, p) for p in ("P1", "P2")}
    t2b, t2c = stats(two(base())), stats(two(res))
    ab, ac = account(base()), account(res)
    pdd = paired_dd(base(), res)
    ch = changed(res)
    ok, why = gate(rule, res, res1)
    yrs = sum(c["years"].get(y, 0) > v for y, v in b["years"].items())
    rows = [
        ("net per lot", f"{b['net']:,.0f}", f"{c['net']:,.0f}", f"{100 * (c['net'] / b['net'] - 1):+.1f}%"),
        ("net, Rs 1 slippage", f"{b1['net']:,.0f}", f"{c1['net']:,.0f}", f"{100 * (c1['net'] / b1['net'] - 1):+.1f}%"),
        ("P1 net (2021-24)", f"{bp['P1']['net']:,.0f}", f"{cp['P1']['net']:,.0f}", f"{cp['P1']['net'] - bp['P1']['net']:+,.0f}"),
        ("P2 net (2024-26)", f"{bp['P2']['net']:,.0f}", f"{cp['P2']['net']:,.0f}", f"{cp['P2']['net'] - bp['P2']['net']:+,.0f}"),
        ("profit factor", f"{b['pf']:.3f}", f"{c['pf']:.3f}", f"{c['pf'] - b['pf']:+.3f}"),
        ("Sharpe", f"{b['sharpe']:.3f}", f"{c['sharpe']:.3f}", f"{c['sharpe'] - b['sharpe']:+.3f}"),
        ("Sortino", f"{b['sortino']:.3f}", f"{c['sortino']:.3f}", f"{c['sortino'] - b['sortino']:+.3f}"),
        ("P1 / P2 Sharpe", f"{bp['P1']['sharpe']:.2f} / {bp['P2']['sharpe']:.2f}",
         f"{cp['P1']['sharpe']:.2f} / {cp['P2']['sharpe']:.2f}", ""),
        ("worst drawdown per lot", f"{b['maxdd']:,.0f}", f"{c['maxdd']:,.0f}", f"{c['maxdd'] - b['maxdd']:+,.0f}"),
        ("worst drawdown, account %", f"{100 * ab['maxdd_pct']:.1f}%", f"{100 * ac['maxdd_pct']:.1f}%", ""),
        ("bootstrap drawdown p50 / p95", f"{pdd[1]:,.0f} / {pdd[3]:,.0f}", f"{pdd[2]:,.0f} / {pdd[4]:,.0f}",
         f"P(shallower) {pdd[0]:.2f}"),
        ("2 lots net / maxdd", f"{t2b['net']:,.0f} / {t2b['maxdd']:,.0f}", f"{t2c['net']:,.0f} / {t2c['maxdd']:,.0f}", ""),
        ("win rate", f"{100 * b['win']:.1f}%", f"{100 * c['win']:.1f}%", ""),
        ("years better", "", f"{yrs}/6", ""),
        ("trades changed (better/worse)", "", f"{ch[0]} ({ch[1]}/{ch[2]})", f"{ch[3]:+,.0f} / {ch[4]:+,.0f}"),
    ]
    text = [f"{getattr(rule, 'name', 'candidate')} vs {BASE_NAME}: gate {'PASS' if ok else 'fail: ' + ', '.join(why)}"]
    text += [f"  {a:32s} {x:>22s} {y:>22s} {z:>18s}" for a, x, y, z in rows]
    if show:
        print("\n".join(text))
    return dict(ok=ok, why=why, rows=rows, text="\n".join(text), p1=p1(rule, res), changed=ch, paired_dd=pdd,
                stats=c, base=b)


def placebo_exits(cand_res, pool, n=2000, seed=11):
    """A generic placebo: of the trades the candidate changed, how often does replacing the base's result with a
    RANDOM alternative from `pool` (a function trade_index -> list of alternative per-lot nets the rule could
    have produced, e.g. selling at a random eligible minute) do as well? Returns the share of draws >= the
    candidate's total change (a p-value)."""
    b = base()
    idx = [i for i, (x, y) in enumerate(zip(b, cand_res)) if (x["why"], x["xhm"]) != (y["why"], y["xhm"])]
    got = sum(cand_res[i]["net"] - b[i]["net"] for i in idx)
    rng = random.Random(seed)
    hits = 0
    for _ in range(n):
        s = 0.0
        for i in idx:
            alt = pool(i)
            s += (rng.choice(alt) if alt else b[i]["net"]) - b[i]["net"]
        hits += s >= got
    return hits / n


def sigma_minute(iv):
    """Per-minute volatility of NIFTY from an annual implied volatility (375-minute sessions, 252 a year)."""
    iv = iv if (iv is not None and iv == iv and iv > 0) else 0.15
    return iv / math.sqrt(252 * 375)
