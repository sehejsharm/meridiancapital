"""Money harness: drive a program's OWN exit functions with the lab's 737 real trades (May 2021 - May 2026, real NSE
1-minute data) under the lab's fill conventions, and compare every exit with a lab rule.

  python program_harness.py PROGRAM.py {v21|v22|v22off} OUT.json      (LOTS=2 ... for a two-lot position)
  python program_compare.py OUT.json {v21|pkg} [OTHER_OUT.json]

PROGRAM.py is a copy of the uploaded program with its Angel One credentials blanked; it is never committed here.
The harness imports it (nothing trades: only its pure exit functions are called) and replaces the previous-session
level reader with the reference levels (v20_pdlevels.pkl), as that reader is v20's and unchanged.

Conventions (lab.py): the stop rests for the coming minute at the level known when it began (peak through the
previous minute, minutes held at the previous minute's end); the minute's low touching it fills at the stop, or at
the open if the minute opened below it. Decisions on a minute's close (late take-profit, the loser exits, IV_GAIN)
sell at the next minute's open; the late take-profit books at +40% (the lab's convention). 15:09's close is EOD.
"""
import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta

LAB = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LAB)
import lab  # noqa: E402
import v20  # noqa: E402

PROG, MODE, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
LOTS = int(os.environ.get("LOTS", "1"))
sys.argv = [PROG, "--selftest"]                 # built-in exit settings, as the self-test
spec = importlib.util.spec_from_file_location("gk", PROG)
gk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gk)
if MODE == "v22off":
    gk.FLOOR_ON = gk.IV_GAIN_ON = False

PD = v20.pd_levels()
_day = {}
gk.prior_session_levels = lambda bars, today: _day.get("lv")      # the reference levels (bars reading is v20's, unchanged)

has_floor = hasattr(gk, "floor_stop")


def dt(d, hm, plus=0):
    return datetime.fromisoformat(f"{d} {hm}") + timedelta(minutes=plus)


def run_trade(t):
    d, entry = t["d"], float(t["entry"])
    right = t["right"]
    L = PD.get(d)
    _day["lv"] = (L[0], L[1]) if L is not None else None
    t0 = dt(d, t["hm"][0])                                         # entry fill at the first minute's open
    iv = gk.entry_iv(entry, t["entry_spot"], t["strike"], right, t["expiry"], t0)
    pos = dict(ts=t0.isoformat(), view="C" if right == "CE" else "P", right=right, strike=t["strike"],
               expiry=t["expiry"], entry=entry, spot=t["entry_spot"], lots=LOTS, lot_sz=65, qty=65 * LOTS, peak=0.0,
               chan_hi=t["channel_high"], chan_lo=t["channel_low"], ebar=dt(d, t["ehm"]).isoformat(), iv=iv)
    pos["pday_lv"], pos["pday_buf"] = gk.pday_level(None, dt(d, t["ehm"]).date(), right, t["channel_high"],
                                                    t["channel_low"], t["entry_spot"], iv)
    hm, o, h, lo, c, sc = t["hm"], t["o"], t["h"], t["l"], t["c"], t["sc"]
    n = len(hm)
    last = None
    prev_on, prev_g = False, 0.0                                   # the lab's late take-profit price convention
    t_prev_end = t0                                                # end of the previous minute (entry: the fill)
    for k in range(n):
        if hm[k] > "15:09":
            break
        held_prev = gk.minutes_held(pos, t_prev_end)
        es21 = gk.effective_stop(pos["peak"], held_min=held_prev)
        fl = gk.floor_stop(pos, pos["peak"]) if has_floor else None
        es = es21 if fl is None else min(es21, fl)
        lv = entry * (1 - es)
        if float(lo[k]) <= lv:
            px = min(lv, float(o[k])) if float(o[k]) < lv else lv
            why = "FLOOR" if (fl is not None and fl < es21 - 1e-12) else "STOP"
            return dict(why=why, xhm=hm[k], px=px, k=k, iv=iv)
        # inside the minute: the best price; IV_GAIN notes the minute of a first touch of its level
        pos["peak"] = max(pos["peak"], float(h[k]) / entry - 1)
        if has_floor:
            gk.iv_gain_exit(pos, None, None, dt(d, hm[k]) + timedelta(seconds=30))
        # the minute's close
        t_end = dt(d, hm[k], 1)
        fv = float(c[k]) / entry - 1
        bar = (dt(d, hm[k]), float(sc[k]))
        why = gk.exit_reason(pos, fv, 0, t_end, es, bar=bar)      # es: this minute's resting stop (did not fill)
        if why is None and has_floor:
            why = gk.iv_gain_exit(pos, float(c[k]), float(sc[k]), t_end)
        if why == "EOD":
            return dict(why="EOD", xhm=hm[k], px=float(c[k]), k=k, iv=iv)
        if why == "LATE_TP":
            px = float(c[k]) if (not prev_on and prev_g >= gk.LATE_TP_FRAC) else entry * (1 + gk.LATE_TP_FRAC)
            return dict(why=why, xhm=hm[k], px=px, k=k, iv=iv)
        if why is not None:
            assert why != "STOP", "a close below the resting stop cannot happen"
            if k + 1 < n:
                return dict(why=why, xhm=hm[k + 1], px=float(o[k + 1]), k=k, iv=iv)
            return dict(why=why, xhm=hm[k], px=float(c[k]), k=k, iv=iv)
        last = (hm[k], float(c[k]), k)
        prev_on, prev_g = gk.minutes_held(pos, t_end) >= gk.LATE_TP_AFTER_MIN, fv
        t_prev_end = t_end
    return dict(why="EOD", xhm=last[0], px=last[1], k=last[2], iv=iv)


trades = lab.load()
out = []
for t in trades:
    r = run_trade(t)
    r.update(d=t["d"], right=t["right"], entry=float(t["entry"]), lab_iv=t["entry_iv"],
             net=(r["px"] - float(t["entry"])) * 65 - lab.charges(float(t["entry"]), r["px"]))
    out.append(r)
json.dump(out, open(OUT, "w"))
print(MODE, len(out), "trades; net per lot", round(sum(r["net"] for r in out), 2))
