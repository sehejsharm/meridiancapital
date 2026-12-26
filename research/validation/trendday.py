"""Program v25's rule on the days it was not built on, next to v24's (PLAN.md, "v25, the program with the trend-day entry").

    python -I trendday.py edge <store_old3> <store_w20> <store2>

store_old3: NIFTY's month-end options 2017-2020 (nifty_old.py, then store_2020.py longer). store_w20: the weekly options of 2020
(store_2020.py weekly). store2: store.py's, with the fresh SENSEX and BANKNIFTY days. Prints shares of the premium, no rupees."""
import sys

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


if __name__ == "__main__":
    edge(*sys.argv[2:])
