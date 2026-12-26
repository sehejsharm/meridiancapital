"""Program v25's rule on the days it was not built on, next to v24's (PLAN.md, "v25, the program with the trend-day entry").

    python -I trendday.py edge <store_old3> <store_w20> <store2>
    RULE=v25 python -I trendday.py file <store_old3> <store_w20> <store2> <folder of armed.py's trades>...

store_old3: NIFTY's month-end options 2017-2020 (nifty_old.py, then store_2020.py longer). store_w20: the weekly options of 2020
(store_2020.py weekly). store2: store.py's, with the fresh SENSEX and BANKNIFTY days. edge: the rule in the engine. file: the trades the
program file itself made in the replay (armed.py trades), a line for each folder: stops filled on the way through the minute, or at its
worst price. A folder holds the replays of the days with a rule trade and of the quiet days, so that a trade only the file makes counts
too; the names start with old, w20 or mai, by store. Prints shares of the premium, no rupees."""
import glob
import json
import sys
from collections import Counter

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402
import newdata as D  # noqa: E402

BREAK = dict(TK=0, START=614, CUT=839)                  # v24: the breakout, from the program's real first candle
SLIP = {"NIFTY": .30, "BANKNIFTY": 1.0, "SENSEX": 1.0}
CAP = {"NIFTY": 600, "BANKNIFTY": 1e9, "SENSEX": 1e9}
LAST_OLD, LAST_BUILT = "2020-12-28", "2026-05-27"


def buyable(S, d, near=2, far=6):
    q = S.blocks[S.b0[d]:S.b0[d + 1], 2]
    return bool(((q >= near) & (q <= far)).any())


class Days:
    """Every set of PLAN.md as (name, store, days)."""

    def __init__(self, old, w20, main):
        o, k, b = E.Store(old), E.Store(w20), E.Store(w20, "BANKNIFTY")
        n, s, m = E.Store(main), E.Store(main, "SENSEX"), E.Store(main, "BANKNIFTY")
        day = lambda S: S.days.astype(str)  # noqa: E731
        a1 = np.flatnonzero(o.has & (day(o) <= LAST_OLD))
        mine = {str(o.days[d]) for d in a1 if buyable(o, d)}
        self.sets = [("A 2017-2020", o, a1), ("A Dec 2020-May 2021", n, np.flatnonzero(n.has & (day(n) < "2021-05-24"))), ("A since 28 May 2026", n, np.flatnonzero(n.has & (day(n) > LAST_BUILT))),
                     ("B weekly 2020", k, np.array([d for d in np.flatnonzero(k.has & (day(k) <= LAST_OLD)) if str(k.days[d]) not in mine])),
                     ("C BANKNIFTY 2020-21", b, np.flatnonzero(b.has & (day(b) < "2021-05-24"))),
                     ("D SENSEX", s, np.flatnonzero(s.has & (day(s) > LAST_BUILT))), ("D BANKNIFTY", m, np.flatnonzero(m.has & (day(m) > LAST_BUILT))),
                     ("built on", n, np.flatnonzero(n.has & (day(n) >= "2021-05-24") & (day(n) <= LAST_BUILT)))]

    def play(self, rule, slip=1.0, **kw):
        """All trades: a dict of columns, one row a trade."""
        out = {k: [] for k in ("set", "date", "week", "ret", "net", "why", "side", "entry", "m", "xm", "dte", "peak", "iv", "day")}
        for name, S, days in self.sets:
            r = E.run(S, E.cfg(**{**rule, "PMAX": CAP[S.sym], **kw}), days=days)
            ok = r["fail"] == 0
            r = {k: v[ok] for k, v in r.items()}
            net = E.net(r["entry"], r["exit"], SLIP[S.sym] * slip, S.lot)
            for k, v in dict(set=np.full(ok.sum(), name), date=S.days[r["day"]].astype(str), week=(S.dord[r["day"]] - 1) // 7, ret=net / (r["entry"] * S.lot), net=net, why=r["why"], side=r["side"],
                             entry=r["entry"], m=S.m[r["i"]], xm=S.m[r["xi"]], dte=r["dte"], peak=r["peak"], iv=r["iv"], day=r["day"]).items():
                out[k].append(np.asarray(v))
        return {k: np.concatenate(v) for k, v in out.items()}


PARTS = {"A + B, NIFTY (decides, 95%)": ("A", "B"), "A, the days v24 was judged on": ("A",), "A + B + C + D (80%)": ("A", "B", "C", "D"), "2017-2020, NIFTY (80%)": ("A 2017", "B"),
         "  A 2017-2020": ("A 2017",), "  A Dec 2020-May 2021": ("A Dec",), "  A since 28 May 2026": ("A since",), "  B weekly 2020": ("B",), "  C BANKNIFTY 2020-21": ("C",), "  D SENSEX": ("D S",),
         "  D BANKNIFTY": ("D B",), "the years it was built on": ("built",)}


def part(T, names):
    return np.array([s.startswith(tuple(names)) for s in T["set"]])


def line(T, k):
    v = T["ret"][k]
    if len(v) < 5:
        return f"{len(v):4d} trades"
    p, z = D.chance(v, T["week"][k])
    n = T["net"][k]
    return f"{len(v):4d} trades  won {100 * (v > 0).mean():3.0f}%  {100 * v.mean():+6.2f}%  pf {E.pf(n):4.2f}  range {100 * z[0]:+5.1f} to {100 * z[1]:+5.1f}  chance {100 * p:5.1f}%"


def edge(*stores):
    X = Days(*stores)
    a, b = X.play(E.V25), X.play(BREAK)
    for name, w in PARTS.items():
        print(f"{name:32s} v25 {line(a, part(a, w))}\n{'':32s} v24 {line(b, part(b, w))}")


def replaced(X, folder):
    """The rule's trades with NIFTY's replaced by the ones the file made, and SENSEX's and BANKNIFTY's moved by what the file loses on
    average against the engine for that kind of exit (the program cannot trade them). NIFTY days on which only the file traded (replays of
    the quiet days, in the same folder) are added. -> (columns, the replayed days with a trade, the average loss by kind of exit)"""
    import armed as F
    rows = {}
    for f in sorted(glob.glob(folder + "/*.json")):
        kind = f.split("/")[-1][:3]
        for r in json.load(open(f)):
            rows[kind, r["day"]] = r
    T = X.play(E.V25)
    kinds = {"A 2017-2020": "old", "B weekly 2020": "w20"}
    ret, net, used, gap = T["ret"].copy(), T["net"].copy(), [], {}
    nifty = np.array([not s.startswith(("C", "D ")) for s in T["set"]])
    for j in np.flatnonzero(nifty):
        r = rows.get((kinds.get(T["set"][j], "mai"), T["date"][j]))
        if r is None:                                                    # a day that was not replayed (runs over some of the days only)
            ret[j] = net[j] = np.nan
            continue
        used.append(r)
        if r["program"] and r["program"]["x"] is not None:
            ret[j] = F.share(r)
            net[j] = ret[j] * r["program"]["e"] * 65
            gap.setdefault(int(T["why"][j]), []).append(ret[j] - T["ret"][j])
        else:
            ret[j] = net[j] = np.nan
    mean = {k: float(np.mean(v)) for k, v in gap.items()}
    for j in np.flatnonzero(~nifty):
        ret[j] += mean[int(T["why"][j])]
        net[j] += mean[int(T["why"][j])] * T["entry"][j] * (net[j] / (T["ret"][j] * T["entry"][j]))
    keep = ~np.isnan(ret)
    T = {k: v[keep] for k, v in (T | {"ret": ret, "net": net}).items()}
    for name, S, days in X.sets:
        for d in [] if name.startswith(("C", "D ")) else days:
            r = rows.get((kinds.get(name, "mai"), str(S.days[d])))
            if r is None or r["backtest"] or not r["program"] or r["program"]["x"] is None:
                continue
            q, v = r["program"], F.share(r)
            used.append(r)
            one = dict(set=name, date=r["day"], week=(S.dord[d] - 1) // 7, ret=v, net=v * q["e"] * 65, entry=q["e"], m=int(q["sec"] // 60) - 1, xm=int(q["xsec"] // 60), day=d)
            T = {k: np.append(c, one.get(k, np.nan if c.dtype.kind == "f" else -1)) for k, c in T.items()}
    return T, used, mean


def file(old, w20, main, *folders):
    import program as R
    X = Days(old, w20, main)
    for f in folders:
        T, used, gap = replaced(X, f)
        done = [r for r in used if r["program"]]
        both = [r for r in done if r["backtest"]]
        same = [r for r in both if r["backtest"]["c"] == r["program"]["c"]]
        late = np.array([r["program"]["sec"] - r["backtest"]["m"] * 60 for r in both])
        print(f"== {f}: {sum(bool(r['backtest']) for r in used)} days with a trade by the rule, the file traded on {len(both)}, and on {len(done) - len(both)} more; the same contract {len(same)}, the same kind of exit too "
              f"{sum(r['backtest']['why'] in R.SAME.get(r['program']['why'], ()) for r in same)}, left open or short {sum(r['program']['held'] != 0 for r in done)}, errors {sum(bool(r['errors']) for r in used)}, "
              f"guard messages {sum(bool(r['said']) for r in used)}, most order requests in a day {max(r['orders'] for r in used)}; bought {np.median(late):.0f} s after the minute (at most {late.max():.0f} s)")
        print("   the file less the engine, by exit, % of premium:", {E.WHY[k]: round(100 * v, 2) for k, v in gap.items()}, "| exits", dict(Counter(r["program"]["why"] for r in done)))
        for name, w in PARTS.items():
            print(f"{name:32s} {line(T, part(T, w))}")
        k = part(T, ("A", "B"))
        v = np.sort(T["net"][k])[::-1]
        print(f"A + B: the best 3 made {v[:3].sum() / v.sum():.2f} of the total, the best 5 {v[:5].sum() / v.sum():.2f}, the best 10 {v[:10].sum() / v.sum():.2f}")


if __name__ == "__main__":
    {"edge": edge, "file": file}[sys.argv[1]](*sys.argv[2:])
