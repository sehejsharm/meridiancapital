"""Does the entry pick the right side?   python -I direction.py <store with the fresh data> <out.json>

v18's exits, bought at the program's own minute: the side it picks against the other side at the same minute. Shares of the premium,
one lot, after costs. Written after the results of decide.py were known: an explanation, not a mark."""
import json
import sys

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import decide as D  # noqa: E402
import engine as E  # noqa: E402


def main(folder, dst):
    T, out = D.Trades(folder), {}
    for when, kw in (("10:14", dict(START=614, CUT=839)), ("10:15", {})):
        real, other = [], []
        for m, window, days, _ in T.legs:
            S = T.S[m]
            P = E.cfg(**{**D.V.RULES["v18"], "PMAX": D.CAP[m], "DMIN": 2, "DMAX": 6, **window, **kw})
            r = E.run(S, P, days=days)
            row, side = np.where(r["fail"] == 0, r["i"], 0), r["side"]
            for to, sg in ((real, side), (other, -side)):
                q = E.run(S, P, days=days, fi=row, fs=sg)
                ok = (r["fail"] == 0) & (q["fail"] == 0)
                w = np.full(len(days), np.nan)
                w[ok] = E.net(q["entry"][ok], q["exit"][ok], D.SLIP[m], S.lot) / (q["entry"][ok] * S.lot)
                to.append(w)
        real, other = np.concatenate(real), np.concatenate(other)
        g = np.random.default_rng(5)
        for k, w in (("old years", T.old), ("all fresh trades", T.fresh), ("775 nearest to the live trade", T.live), ("fresh NIFTY days", T.set == "F")):
            w = w & ~np.isnan(real) & ~np.isnan(other)
            z = T.draw(w, 5000)(real - other)
            flips = np.where(g.random((5000, w.sum())) < .5, real[w], other[w]).mean(1)
            out[f"{when} {k}"] = dict(trades=int(w.sum()), side_it_picks=D.pct(real[w].mean()), other_side=D.pct(other[w].mean()), chance_it_helps=round(float((z > 0).mean()), 2),
                                      coin_flips_that_beat_it=round(float((flips > real[w].mean()).mean()), 3))
            print(when, k, json.dumps(out[f"{when} {k}"]))
    with open(dst, "w") as fh:
        json.dump(out, fh, indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:3])
