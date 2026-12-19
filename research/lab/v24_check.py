"""Checks the compiled engine (v24_engine) against the lab's own rules, trade by trade (exit minute, reason, price):
  base (LTP_MODE 0)  vs lab.run(v23.Base())               - the v22 prospect final, the lab's close-based late TP
  tick (LTP_MODE 1)  vs lab.run(v23_winner.LateTick(None)) - the same with the late TP as a resting limit (live)
  v21                vs lab.run(v22g.Green())              - floor and IV_GAIN off
  plus a few extra-parameter rules against their lab classes (v22r.PackageRisk). Prints mismatches; exits 1 on any.

    MERIDIAN_LAB_DATA=... python -I v24_check.py
"""
from __future__ import annotations

import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import lab  # noqa: E402
import v22g  # noqa: E402
import v22r  # noqa: E402
import v23  # noqa: E402
import v23_winner  # noqa: E402
import v24_engine as E  # noqa: E402


def compare(name, D, P, rule, slip=0.0, labels=True):
    t0 = time.time()
    ref = lab.run(v23.trades(), rule, slip=slip)
    t1 = time.time()
    got = E.results(D, P, slip)
    bad = []
    for a, b in zip(ref, got):
        if (labels and a["why"] != b["why"]) or a["k"] != b["k"] or abs(a["exit"] - b["exit"]) > 0.005 or abs(a["net"] - b["net"]) > 0.01:
            bad.append((a["d"], a["why"], b["why"], a["k"], b["k"], a["exit"], b["exit"]))
    print(f"{name:28s} {len(ref) - len(bad)}/{len(ref)} same   lab {t1 - t0:.2f}s", flush=True)
    for x in bad[:10]:
        print("   ", x)
    return not bad


def main():
    D = E.pack(v23.trades())
    E.sim_all(D, E.default())   # compile
    ok = True
    ok &= compare("base (v22 prospect final)", D, E.default(), v23.Base())
    ok &= compare("base, Rs1 slippage", D, E.default(), v23.Base(), slip=1.0)
    ok &= compare("tick late TP", D, E.default(LTP_MODE=1.0), v23_winner.LateTick(None))
    ok &= compare("v21", D, E.default(FL_T=0.0, IV_D=9.0), v22g.Green())
    ok &= compare("stop 0.25", D, E.default(STOP=0.25), v22r.PackageRisk(stop=0.25), labels=False)  # PackageRisk labels a moved hard stop FLOOR
    ok &= compare("time stop (60, .1, .15)", D, E.default(TS_MIN=60, TS_REACH=0.1, TS_BELOW=0.15),
                  v22r.PackageRisk(tstop=(60, 0.1, 0.15)))
    r = v23.Base()
    r.fl_T, r.fl_f, r.fl_ivmax, r.iv_x, r.iv_d = 3000, 1500 / 3000, None, 0.3, 0.06
    ok &= compare("floor 3000/1500 no IV, IV .3/.06", D, E.default(FL_T=3000, FL_KEEP=1500, FL_IVMAX=99, IV_X=0.3, IV_D=0.06), r)
    r = v23.Base()
    r.RB_R, r.SIG_K, r.k, r.N = 0.8, 1.5, 0.3, 10
    ok &= compare("losers rb .8 sig 1.5 pd .3/10", D, E.default(RB_R=0.8, SIG_K=1.5, PD_K=0.3, PD_N=10), r)
    r = v23.Base()
    r.ltp_level, r.ltp_min = 0.5, 120
    ok &= compare("late TP .5 / 120", D, E.default(LTP_LV=0.5, LTP_MIN=120), r)
    r = v23.Base()
    r.tp = 0.6
    ok &= compare("fixed take-profit +60%", D, E.default(TP=0.6), r, labels=False)  # lab calls it TP, engine LATE_TP
    import numpy as np
    t0 = time.time()
    n = 200
    Pm = np.tile(E.default(), (n, 1))
    E.batch(D, Pm[:4])
    t0 = time.time()
    E.batch(D, Pm)
    print(f"batch: {n / (time.time() - t0):,.0f} rule evaluations a second (737 trades each)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
