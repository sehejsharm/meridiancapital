"""v25 spread conversion (Dec 2026): instead of only selling winners, turn them into a vertical spread. Fixed before any
result was seen: on the first minute the trade's option CLOSES at +G or more (not the 15:09 minute), sell one option
of the same type and expiry D points further out of the money (a call D above for a call trade, a put D below for a
put trade) at the next minute's open; every v22 exit is unchanged and acts on the bought option as now; when it
exits, buy the sold option back (at the next open for a close decision, at that minute's close for a stop or the
late take-profit inside the minute, at the close for 15:09). Per lot: v22's net plus the sold leg's net after its
own charges (Angel's charges, STT on the sale). G in {+20%, +30%, +40%}, D in {100, 200, 300}. Margin for the sold
leg is not modelled (a hedged spread on Angel needs roughly its maximum loss, D x 65 a lot). Chosen on P1 by the
v25 objective, tested on P2 and in the yearly walk-forward.

    MERIDIAN_LAB_DATA=... python -I v25_spread.py <hfraw dir> CACHE.pkl
"""
from __future__ import annotations

import os
import pickle
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import v23  # noqa: E402
import v24_engine as E  # noqa: E402
import v24_search as S  # noqa: E402
import v25_study as V  # noqa: E402

GS, DS = (0.20, 0.30, 0.40), (100, 200, 300)


def extract(hf, trades):
    out = {}
    for t in trades:
        sg = 1 if t["right"] == "CE" else -1
        ks = [int(t["strike"]) + sg * d for d in DS]
        x = pd.read_parquet(os.path.join(hf, "options", "NIFTY", t["expiry"] + ".parquet"),
                            columns=["timestamp", "open", "close", "strike", "option_type"],
                            filters=[("trading_day", "=", t["d"]), ("option_type", "=", t["right"]), ("strike", "in", ks)])
        x["hm"] = x.timestamp.dt.strftime("%H:%M")
        x = x.drop_duplicates(["strike", "hm"], keep="last")
        legs = {}
        for d, k in zip(DS, ks):
            g = x[x.strike == k].sort_values("hm")
            po, pc = dict(zip(g.hm, g.open.astype(float))), dict(zip(g.hm, g.close.astype(float)))
            o, c, last = [], [], np.nan
            for h in t["hm"]:
                if h in pc:
                    o.append(po[h])
                    c.append(pc[h])
                    last = pc[h]
                else:
                    o.append(last)
                    c.append(last)
            legs[d] = (np.array(o), np.array(c))
        out[t["d"]] = legs
    return out


def main():
    hf, cache = sys.argv[1], sys.argv[2]
    trades = v23.trades()
    if os.path.exists(cache):
        legs = pickle.load(open(cache, "rb"))
    else:
        legs = extract(hf, trades)
        pickle.dump(legs, open(cache, "wb"))
    st = V.Study({t["d"]: {} for t in trades})
    px, why, kb = E.sim_all(st.D, st.P0)
    fam = {}
    for G in GS:
        for D in DS:
            v = st.bnet.copy()
            n = 0
            for i, t in enumerate(trades):
                c = np.asarray(t["c"], float)
                e = float(t["entry"])
                hit = [k for k, h in enumerate(t["hm"]) if h < "15:09" and c[k] >= e * (1 + G)]
                if not hit or hit[0] + 1 >= len(t["hm"]):
                    continue
                kc = hit[0] + 1                                 # the sale fills at this minute's open
                k = int(kb[i])
                if k < kc:
                    continue                                    # v22 is already out
                o_s, c_s = legs[t["d"]][D]
                xs = o_s[kc]
                if why[i] in (5, 6, 7, 8, 11, 12) and k + 1 < len(t["hm"]):
                    xb = o_s[k + 1]                             # close decision: next open, with the bought option
                else:
                    xb = c_s[k]
                if not (xs == xs and xb == xb) or xs <= 0:
                    continue
                v[i] += (xs - xb) * 65 - E.charges(xb, xs, 65)
                n += 1
            fam[f"spread G{G} D{D}"] = v
            print(f"  G{G} D{D}: converted {n} trades", flush=True)
    s_all, s1, s2 = E.sessions()
    tr, te, a1, a2 = st.scope(E.P1_END)
    pick = st.choose(fam, tr, a1)
    for k, v in fam.items():
        print(f"  {k:18s} P1 {V.stat(v[st.p1], s1)['net']:>10,.0f}  P2 {V.stat(v[~st.p1], s2)['net']:>10,.0f}  "
              f"all PF {V.stat(v, s_all)['pf']:.3f} Sh {V.stat(v, s_all)['sharpe']:.2f} DD {V.stat(v, s_all)['dd']:,.0f}")
    b = st.bnet
    print(f"  {'base':18s} P1 {V.stat(b[st.p1], s1)['net']:>10,.0f}  P2 {V.stat(b[~st.p1], s2)['net']:>10,.0f}  "
          f"all PF {V.stat(b, s_all)['pf']:.3f} Sh {V.stat(b, s_all)['sharpe']:.2f} DD {V.stat(b, s_all)['dd']:,.0f}")
    print("P1 pick:", pick)
    wf_p = wf_b = 0.0
    for name, _a, bb, c, d in S.FOLDS[1:]:
        tr, te, a1, a2 = st.scope(bb, c, d)
        pk = st.choose(fam, tr, a1)
        v = fam[pk] if pk else b
        wf_p += v[te].sum()
        wf_b += b[te].sum()
        print(f"  {name}: pick {pk}  {v[te].sum():,.0f} vs {b[te].sum():,.0f}")
    print(f"walk-forward {wf_p:,.0f} vs base {wf_b:,.0f}")


if __name__ == "__main__":
    main()
