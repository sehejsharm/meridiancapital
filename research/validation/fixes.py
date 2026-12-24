"""Section 10, "What failed": would these changes help?   python -I fixes.py <store with the fresh data> <store of 2017-2020> <raw folder with vix/>

Ideas are tried on the years the rules were built on only (24 May 2021 to 27 May 2026). The new days appear twice: for the live rule's own
side against the other side at the same minute, as in section 9, and as a count of trades. No idea's result on them is read. Prints shares
of the premium and of the live rule's profit."""
import sys

import numpy as np
from numba import njit

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402
import regimes as G  # noqa: E402

REAL = dict(START=614, CUT=839)                         # the program's real first candle
CONT = ["LB", "START", "CUT", "PMAX", "STOP", "BE", "W0", "W1", "WT", "RUN_AT", "RUN_GAP", "LTP_LV", "LTP_MIN", "RB_R", "SIG_K", "PD_K", "PD_N"]
QUIET = 12                                              # test 3.1's lowest band of India VIX, the evening before
LOOKBACKS, STARTS = (60, 70, 80, 90, 100, 110, 120, 135, 150), (594, 599, 604, 609, 614, 619, 624, 634, 644, 659)


def moved(n, v, f):
    if n in ("START", "CUT"):
        return 555 + round((v - 555) * f)
    return max(1, round(v * f)) if n in ("LB", "WT", "LTP_MIN", "PD_N") else v * f


def marks(S, days, live, name, over):
    """Tests 1.4 and 2.3 for one set of rules on these days."""
    c = {**{n: E.LIVE[n] for n in CONT}, **REAL, **over}
    near = [(n, f) for n in CONT for f in (.8, .9, 1.1, 1.2)]
    g = np.random.default_rng(3)
    rows = [E.cfg(**c), E.cfg(**{**c, "DIN": 2})] + [E.cfg(**{**c, n: moved(n, c[n], f)}) for n, f in near]
    k = len(rows)
    rows += [E.cfg(**{**c, **{n: moved(n, c[n], 1 + g.uniform(-.2, .2)) for n in CONT}}) for _ in range(1000)]
    D = E.many(S, np.array(rows), days)
    t, tr = D.sum(1), D[0] != 0
    one, j = t[2:k] / t[0], t[k:] / t[0]
    w = near[int(one.argmin())]
    print(f"{name}: {tr.sum()} trades, profit factor {E.pf(D[0][tr]):.2f}, {100 * t[0] / live:.0f}% of the live profit; a minute late keeps {100 * t[1] / t[0]:.0f}%; worst single move {w[0]} {100 * (w[1] - 1):+.0f}% keeps "
          f"{100 * one.min():.0f}%; of the joint moves {100 * np.mean(j >= .5):.0f}% keep half and {100 * np.mean(j > 1):.1f}% beat it")


def side(name, parts):
    """The side the entry picks against the other side at the same minute."""
    a, b = [], []
    for Z, days in parts:
        P = E.cfg(**REAL)
        r = E.run(Z, P, days=days)
        o = E.run(Z, P, days=days, fi=np.where(r["fail"] == 0, r["i"], 0), fs=-r["side"])
        ok = (r["fail"] == 0) & (o["fail"] == 0)
        for q, z in ((r, a), (o, b)):
            z.append(E.net(q["entry"][ok], q["exit"][ok], E.SLIP, 65) / (q["entry"][ok] * 65))
    a, b = np.concatenate(a), np.concatenate(b)
    f = np.where(np.random.default_rng(1).random((20_000, len(a))) < .5, a, b).mean(1)
    print(f"{name}, {len(a)} trades: its side {100 * a.mean():+.2f}%, the other side {100 * b.mean():+.2f}%, coin flips that beat it {100 * (f > a.mean()).mean():.1f}%")


@njit
def breakouts(x, m, d0, days, lb, start, cut, fresh):
    """The first close outside the channel, or with fresh the first that the close before it was not already outside of."""
    F, W = np.zeros(len(days), np.int64), np.zeros(len(days), np.int64)
    for n in range(len(days)):
        for i in range(max(d0[days[n]], lb + 1), d0[days[n] + 1]):
            if not start <= m[i] < cut:
                continue
            s = [0, 0]
            for back in (0, 1):
                h, c = x[i - back - lb:i - back, 3], x[i - back, 3]
                s[back] = 1 if c > h.max() else -1 if c < h.min() else 0
            if s[0] != 0 and not (fresh and s[1] == s[0]):
                F[n], W[n] = i, s[0]
                break
    return F, W


if __name__ == "__main__":
    S, A = E.Store(sys.argv[1]), E.Store(sys.argv[2])
    days, arch = np.flatnonzero(S.has), np.flatnonzero(A.has)
    old, new, arch = days[~S.unseen[days]], days[S.unseen[days]], arch[A.days[arch].astype(str) <= "2020-12-28"]
    vix = G.daily(sys.argv[3] + "/vix")
    vd = sorted(vix)

    def quiet(Z, d):
        return np.array([vix[vd[max(0, np.searchsorted(vd, str(Z.days[k])) - 1)]][3] <= QUIET for k in d])
    live = E.many(S, np.array([E.cfg(**REAL)]), old).sum()
    marks(S, old, live, "live rules", {})
    marks(S, old[~quiet(S, old)], live, "no trade after a quiet evening", {})
    D = E.many(S, np.array([E.cfg(**{**REAL, "LB": q, "START": s}) for q in LOOKBACKS for s in STARTS]), old).sum(1).reshape(len(LOOKBACKS), -1) / live
    print("share of the live profit by lookback (rows) and first minute", [f"{s // 60}:{s % 60:02d}" for s in STARTS])
    for q, r in zip(LOOKBACKS, D):
        print(q, [round(100 * float(v)) for v in r])
    for fresh in (False, True):
        out = []
        for s in STARTS:
            F, W = breakouts(S.x, S.m, S.d0, old, 90, s, 839, fresh)
            r = E.run(S, E.cfg(**{**REAL, "START": s}), days=old, fi=np.where(W != 0, F, 0), fs=W)
            ok = (r["fail"] == 0) & (W != 0)
            out.append(float(E.net(r["entry"][ok], r["exit"][ok], E.SLIP, 65).sum()))
        print("fresh breakouts only" if fresh else "all breakouts", "by first minute, against 10:14:", [round(100 * v / out[STARTS.index(614)]) for v in out])
    side("the years it was built on", [(S, old)])
    side("the new days", [(S, new), (A, arch)])
    n = [int((quiet(Z, d) & (E.run(Z, E.cfg(**REAL), days=d)["fail"] == 0)).sum()) for Z, d in ((S, new), (A, arch))]
    print("new trades after a quiet evening:", n)
