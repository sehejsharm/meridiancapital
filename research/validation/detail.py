"""Every breakdown of a trade list written by newdata.py.   python -I detail.py <trades.csv> <units: 65 | premium=13000> <out.json> <sessions.txt> <name>=<first date>:<last date> ...

One lot (or Rs 13,000 of premium) per trade. Results as shares of the premium and in rupees; the rupee output stays out of the repository."""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import account as A  # noqa: E402
import engine as E  # noqa: E402

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
HOURS = [(0, 616, "10:15 (first chance)"), (616, 660, "10:16-10:59"), (660, 720, "11:00-11:59"), (720, 780, "12:00-12:59"), (780, 1500, "13:00-13:59")]


def money(t, units, slip):
    """Rupee columns: units bought, premium, result before costs, slippage, charges, net. slip in rupees (N) or None: 0.5% of the price (K)."""
    t = t.copy()
    t["units"] = units if units else 13_000 / t.entry
    a, b = (t.entry * .005, t.exit * .005) if slip is None else (slip, slip)
    buy, sell = (t.entry + a) * t.units, (t.exit - b) * t.units
    ex, sb = (buy + sell) * .0003503, (buy + sell) * 1e-6
    t["premium_rs"], t["before_costs_rs"], t["slippage_rs"] = t.entry * t.units, (t.exit - t.entry) * t.units, (a + b) * t.units
    t["charges_rs"] = 40 + ex + sb + buy * .00003 + sell * E.STT + .18 * (40 + ex + sb)
    t["net_rs"] = t.before_costs_rs - t.slippage_rs - t.charges_rs
    return t


def line(s):
    """One row of a table."""
    v, r = s.net.values, s.net_rs.values
    return dict(trades=len(s), won=int((r > 0).sum()), lost=int((r <= 0).sum()), win_rate=100 * float((r > 0).mean()), average_pct=100 * float(v.mean()), pf=float(E.pf(r)) if (r < 0).any() and (r > 0).any() else None, net_rs=float(r.sum()), per_trade_rs=float(r.mean()))


def by(s, key, order=None):
    g = {k: line(x) for k, x in s.groupby(key, sort=True)}
    return {str(k): g[k] for k in (order or g) if k in g}


def runs(win):
    best = {True: 0, False: 0}
    n, last = 0, None
    for w in win:
        n = n + 1 if w == last else 1
        last = w
        best[bool(w)] = max(best[bool(w)], n)
    return best[True], best[False]


def whole(s):
    r = s.net_rs.values
    c = np.concatenate([[0], np.cumsum(r)])
    top = np.maximum.accumulate(c)
    low = int((top - c).argmax())
    peak = int(c[:low + 1].argmax())
    w, lo = runs(r > 0)
    q = line(s)
    q.update(days=int(s.date.nunique()), first=s.date.iloc[0], last=s.date.iloc[-1], middle_rs=float(np.median(r)), average_win_rs=float(r[r > 0].mean()), average_loss_rs=float(r[r <= 0].mean()), best_rs=float(r.max()), worst_rs=float(r.min()),
             before_costs_rs=float(s.before_costs_rs.sum()), slippage_rs=float(s.slippage_rs.sum()), charges_rs=float(s.charges_rs.sum()), average_premium_rs=float(s.premium_rs.mean()), deepest_fall_rs=float((top - c).max()),
             fall_from=s.date.iloc[max(0, peak - 1)], fall_to=s.date.iloc[max(0, low - 1)], longest_winning_run=w, longest_losing_run=lo, minutes_held_middle=float(s.minutes_held.median()), minutes_held_wins=float(s.minutes_held[r > 0].median()), minutes_held_losses=float(s.minutes_held[r <= 0].median()),
             top_10_trades_rs=float(np.sort(r)[-10:].sum()), up_20=float((s.best_gain >= .2).mean()), up_40=float((s.best_gain >= .4).mean()), up_90=float((s.best_gain >= .9).mean()), up_20_and_lost=int(((s.best_gain >= .2) & (r <= 0)).sum()))
    return q


def tables(s):
    m = s.bought_at.str[:2].astype(int) * 60 + s.bought_at.str[3:].astype(int)
    out = {"whole": whole(s), "year": by(s, s.date.str[:4]), "month": by(s, s.date.str[:7]), "exit": by(s, "exit_reason"), "side": by(s, "side"), "days_to_expiry": by(s, "dte"),
           "weekday": by(s, pd.to_datetime(s.date).dt.day_of_week.map(dict(enumerate(DAYS))), DAYS), "bought": by(s, m.map(lambda q: next(n for a, b, n in HOURS if a <= q < b)), [n for _, _, n in HOURS])}
    e = np.unique(np.round(s.iv.quantile([0, .25, .5, .75, 1]).values, 3))
    lab = [f"{100 * a:.0f}-{100 * b:.0f}%" for a, b in zip(e[:-1], e[1:])]
    out["volatility"] = by(s, pd.cut(s.iv, np.concatenate([[-1], e[1:-1], [99]]), labels=lab).astype(str), lab)
    if "stock" in s and s.stock.nunique() > 1:
        out["stock"], out["expiry"] = by(s, "stock"), by(s, "expiry")
    edges = [-9, -.3, -.2, -.1, 0, .1, .2, .3, .5, .75, 1, 99]
    names = ["lost 30% or more", "lost 20-30%", "lost 10-20%", "lost 0-10%", "made 0-10%", "made 10-20%", "made 20-30%", "made 30-50%", "made 50-75%", "made 75-100%", "made over 100%"]
    out["results"] = by(s, pd.cut(s.net, edges, labels=names).astype(str), names)
    return out


def account(s, start, halts, calendar, pick=None):
    """The program's own size and halts on one trade a day. Prices are put on a 65-unit lot whose net result is the trade's own."""
    e, u = s.premium_rs.values / 65, .0003513 * 1.18
    b = (e + .30) * 65
    x = (s.net_rs.values + 47.2 + b * (1 + u + .00003)) / (1 - u - .0015) / 65 + .30
    day = pd.to_datetime(s.date)
    week = (day - pd.Timestamp("1970-01-05")).dt.days.values // 7
    dates, nth = np.unique(s.date.values, return_inverse=True)
    ses = np.searchsorted(calendar, dates)                       # after four losses the program sits out the next session, traded or not
    assert (calendar[ses] == dates).all(), "a trade on a day that is not in the session list"
    if pick is None:
        eqs = np.zeros(len(s))
        q = A.walk(e, x, week, ses[nth], start, halts, eqs)
        return dict(end_rs=float(q[0]), change_rs=float(q[0] - start), deepest_fall_pct=100 * float(q[1]), halted_on=s.date.iloc[q[2]] if q[2] >= 0 else None, trades_taken=int(q[3]), of=len(s), days_sat_out=int(q[4]), weeks_stopped=int(q[5])), eqs
    f, n = np.unique(nth, return_index=True)[1], np.bincount(nth)
    out = np.zeros((len(pick), 3))
    for k, u in enumerate(pick):
        i = f + (u * n).astype(int)
        q = A.walk(e[i], x[i], week[i], ses, start, halts, np.zeros(len(i)))
        out[k] = q[0] - start, q[1], q[2] >= 0
    return dict(days=len(n), in_profit=float((out[:, 0] > 0).mean()), halted=float(out[:, 2].mean()), middle_rs=float(np.median(out[:, 0])), worst_5pct_rs=float(np.quantile(out[:, 0], .05)), best_5pct_rs=float(np.quantile(out[:, 0], .95)), middle_deepest_fall_pct=100 * float(np.median(out[:, 1]))), None


def main(src, units, dst, sessions, *spans):
    t = pd.read_csv(src, dtype={"date": str})
    t = money(t, None, None) if units.startswith("premium") else money(t, int(units), .30)
    assert np.allclose(t.net_rs / t.premium_rs, t.net, atol=2e-4), "rupees and shares disagree"
    calendar = np.loadtxt(sessions, dtype=str)
    out = {}
    for sp in spans:
        name, w = sp.split("=")
        a, b = w.split(":")
        s = t[(t.date >= a) & (t.date <= b)].reset_index(drop=True)
        out[name] = tables(s)
        many = s.date.duplicated().any()
        g = np.random.default_rng(23).random((4000, s.date.nunique())) if many else None
        out[name]["account"] = {f"{int(k)} halts {'on' if h else 'off'}": account(s, k, h, calendar, g)[0] for k in (155_000.0, 200_000.0) for h in (True, False)}
        r = s.groupby("date").net_rs.sum()
        out[name]["curve"] = dict(date=r.index.tolist(), total_rs=r.cumsum().round().tolist())
        c = [q for q in ("date", "stock", "side", "strike", "expiry", "bought_at", "entry", "sold_at", "exit", "exit_reason", "net", "net_rs") if q in s]
        out[name]["best"], out[name]["worst"] = s.nlargest(10, "net_rs")[c].to_dict("records"), s.nsmallest(10, "net_rs")[c].to_dict("records")
    with open(dst, "w") as fh:
        json.dump(out, fh, indent=1)
    t.to_csv(dst.replace(".json", ".csv"), index=False)
    for n, o in out.items():
        print("==", n, json.dumps({k: round(v, 1) if isinstance(v, float) else v for k, v in o["whole"].items()}))
        for k in ("year", "exit", "side", "days_to_expiry", "weekday", "bought", "volatility", "results"):
            print(" ", k, {a: (b["trades"], round(b["average_pct"], 1), round(b["pf"] or 0, 2), round(b["net_rs"])) for a, b in o[k].items()})
        for k, a in o["account"].items():
            print("  account", k, {p: round(q, 3) if isinstance(q, float) else q for p, q in a.items()})


if __name__ == "__main__":
    main(*sys.argv[1:])
