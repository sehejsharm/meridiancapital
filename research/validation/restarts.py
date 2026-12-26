"""What v25's entry hangs on: 36 days of candles read before the buy, and notes on disk that keep it from buying twice.

    RULE=v25 python -I restarts.py figures <program.py> <store> <out.json> <worker> <workers>
    RULE=v25 python -I restarts.py served  <program.py> <store> <out.json> <worker> <workers>
    RULE=v25 python -I restarts.py hand    <program.py> <store> <out.json> <worker> <workers>
    RULE=v25 python -I restarts.py killed  <program.py> <store> <out.json> <worker> <workers> [disk]

figures: on every session with a contract to buy, the candles are damaged in one way and the program's own functions decide; the
decision is compared with the one on whole candles. served: Angel refuses, fails or delays those candles while the program runs.
hand: the last price in them is wrong, and Halt new entries is pressed at 09:30 or not.
killed: the process is ended for good (no clean-up, as by kill -9) at one call to Angel, before or after Angel acted on it, and started
again a minute later; disk: nothing can be written from the buy on. The program file is the owner's and stays outside the repository.
"""
from __future__ import annotations

import errno
import json
import os
import pickle
import sys
import tempfile
from collections import Counter
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import armed as A  # noqa: E402
import engine as E  # noqa: E402
import program as R  # noqa: E402

FIRST, LAST = 704, 838                                  # the closed minutes that can buy: 11:44 to 13:58


def sessions(S):
    """Sessions with a contract 2 to 6 days from expiry and 36 days of candles before them."""
    return [d for d in range(30, len(S.days)) if any(2 <= int(b[2]) <= 6 for b in S.blocks[S.b0[d]:S.b0[d + 1]]) and S.d0[d + 1] - S.d0[d] > 300]


def history(S, d):
    """Angel's candles of the 36 calendar days before session d."""
    first, a = S.dord[d] - 36, d
    while a and S.dord[a - 1] >= first:
        a -= 1
    i = np.arange(S.d0[a], S.d0[d])
    ts = pd.to_datetime(S.days[S.day[i]].astype(str)) + pd.to_timedelta(S.m[i], unit="m")
    return pd.DataFrame(dict(ts=ts, close=S.x[i, 3] / 100.0, ses=S.day[i], m=S.m[i])).reset_index(drop=True)


def damage(name, h, d):
    last = h["ses"].max()
    end = h.index[h["ses"] == last]
    drop = {"the last session is missing": [last], "the session before the last is missing": [last - 1], "a session in the middle is missing": [last - 6], "the last two are missing": [last, last - 1]}
    if name in drop:
        return h[~h["ses"].isin(drop[name])]
    if name.startswith("the last session ends at"):
        hh, mm = map(int, name.split()[-1].split(":"))
        return h[(h["ses"] != last) | (h["m"] < 60 * hh + mm)]
    if name.startswith("the last price is wrong by"):
        h = h.copy()
        h.loc[end[-1], "close"] *= 1 + float(name.split()[-1][:-1]) / 100
    return h


FAULTS = ("nothing wrong", "the last session is missing", "the session before the last is missing", "a session in the middle is missing", "the last two are missing",
          "the last session ends at 15:29", "the last session ends at 15:00", "the last session ends at 13:00",
          "the last price is wrong by +0.25%", "the last price is wrong by +0.5%", "the last price is wrong by -0.5%", "the last price is wrong by +1%", "the last price is wrong by -1%")


def decide(P, h, S, d, quoted):
    """What the program's own functions make of these candles: (side, minute), or (reason, None)."""
    day = datetime.fromisoformat(str(S.days[d])).date()
    fig = P.usual_moves(h[["ts", "close"]], day)
    if fig is None:
        return "too few sessions", None
    if P.TrendDay.doubt(fig, day, quoted):
        return "in doubt", None
    i = np.arange(S.d0[d], S.d0[d + 1])
    i = i[(S.m[i] >= FIRST) & (S.m[i] <= LAST)]
    u = np.array([fig["usual"][m - 555] or np.nan for m in S.m[i]])
    x = (S.x[i, 3] / 100.0 / fig["prev"] - 1) / u
    hit = np.flatnonzero(np.abs(x) >= P.TREND_K)
    return ("C" if x[hit[0]] > 0 else "P", int(S.m[i[hit[0]]])) if len(hit) else ("no trade", None)


def figures(P, S, worker, workers):
    out = {}
    for d in sessions(S)[worker::workers]:
        h, close = history(S, d), S.x[S.d0[d] - 1, 3] / 100.0
        right = decide(P, h, S, d, close)
        for name in FAULTS:
            for quote, q in (("", close), (", no quote from Angel", None)):
                got = decide(P, damage(name, h, d), S, d, q)
                a, b = right[0] in "CP", got[0] in "CP"
                if a and b:
                    kind = "same trade" if got == right else "same side, other minute" if got[0] == right[0] else "WRONG SIDE"
                elif b:
                    kind = "TRADE THAT SHOULD NOT BE"
                elif a:
                    kind = "missed: " + got[0]
                else:
                    kind = "no trade, rightly"
                out.setdefault(name + quote, Counter())[kind] += 1
    return {k: dict(v) for k, v in out.items()}


def some(S, n):
    """n trade days spread over the store, and n quiet days that had a contract to buy."""
    r = E.trades(S)
    ok = [g for g in range(len(r["day"])) if r["entry"][g] < 400]
    trade = [ok[k] for k in np.linspace(0, len(ok) - 1, n).round().astype(int)]
    hot = set(r["day"].tolist())
    calm = [d for d in sessions(S) if d not in hot]
    return [(int(r["day"][g]), int(S.m[r["i"][g]])) for g in trade], [(calm[k], None) for k in np.linspace(0, len(calm) - 1, n).round().astype(int)]


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def served(P, S, worker, workers):
    busy, calm = some(S, 6)
    out = {}
    late = {"message": "Access denied because of exceeding access rate", "status": False, "errorcode": "AB1021"}

    def until(minute, answer):
        def put(a, c):
            def past(rows, lo, hi):
                if c.now().hour * 60 + c.now().minute >= minute:
                    return rows
                if isinstance(answer, Exception):
                    raise answer
                return answer
            a.past = past
        return put

    def quote(f):
        return lambda a, c: setattr(a, "close_quoted", None if f is None else round(a.close_quoted * f, 2))

    def without(k, then=None):
        """The last k sessions are not in the candles."""
        def put(a, c):
            if then:
                then(a, c)
            cut = str(a.S.days[a.d - k])
            a.past = lambda rows, lo, hi: [r for r in rows if r[0][:10] < cut]
        return put

    def bad_last(f):
        def put(a, c):
            at = str(a.S.days[a.d - 1])
            a.past = lambda rows, lo, hi: [r[:4] + [round(r[4] * f, 2), 0] if r[0][:10] == at and r[0][11:16] == "15:29" else r for r in rows]
        return put
    cases = {"nothing wrong": None, "refused all day": until(9999, late), "refused until 12:30": until(750, late), "no answer all day": until(9999, TimeoutError("read timed out")),
             "empty all day": until(9999, []), "the last session missing, Angel's quote right": without(1), "the last session missing and no quote": without(1, quote(None)),
             "Angel's quote 2% off, candles right": quote(1.02), "no quote, candles right": quote(None), "last price in the candles 1% too high, quote right": bad_last(1.01), "last price in the candles 1% too low, quote right": bad_last(.99)}
    for j, (name, put) in enumerate(cases.items()):
        if j % workers != worker:
            continue
        rows = []
        for d, m in busy + calm:
            api, lines, _ = R.session(P, S, d, "11:36", "14:03", setup=put, stop_flat=True)
            b = next((o for o in api.book if o["transactiontype"] == "BUY" and int(o["filledshares"])), None)
            at = None if b is None else (R.DAY0 + timedelta(seconds=b["at"]) + R.IST)
            busiest = max((sum(1 for y in api.candle_calls if x[0] <= y[0] < x[0] + 60) for x in api.candle_calls), default=0)
            rows.append(dict(day=str(S.days[d]), right=None if m is None else hhmm(m + 1), bought=at and f"{at:%H:%M}", calls_a_minute=busiest, crash=sum("loop error" in x for x in lines),
                             said=next((x[9:200] for x in lines if any(w in x for w in ("NO TRADE YET", "PREVIOUS CLOSE"))), "")))
        same = sum(r["bought"] is not None and r["bought"] == r["right"] for r in rows)
        out[name] = dict(days=len(rows), should_trade=len(busy), same_minute=same, bought_late=sum(r["right"] is not None and r["bought"] is not None and r["bought"] != r["right"] for r in rows),
                         missed=sum(r["right"] is not None and r["bought"] is None for r in rows), bought_on_a_quiet_day=sum(r["right"] is None and r["bought"] is not None for r in rows),
                         errors=sum(r["crash"] for r in rows), most_candle_calls_a_minute=max(r["calls_a_minute"] for r in rows), rows=rows)
    return out


def by_hand(P, S, worker, workers):
    """The last price in the candles 1% too low on days without a signal, started at 09:05 as on the server: left alone, and with
    Halt new entries pressed at 09:30. What the owner can do instead of a guard in the program."""
    out = []
    for d, _m in some(S, 6)[1][worker::workers]:
        for press in (False, True):
            def put(a, c, press=press):
                at = str(a.S.days[a.d - 1])
                a.past = lambda rows, lo, hi: [r[:4] + [round(r[4] * 0.99, 2), 0] if r[0][:10] == at and r[0][11:16] == "15:29" else r for r in rows]
                P.read_control = lambda path=None: {"entries": "halt"} if press and c.now().hour * 60 + c.now().minute >= 570 else {}
            api, lines, _ = R.session(P, S, d, "09:05", "14:03", setup=put, stop_flat=True)
            out.append(dict(day=str(S.days[d]), pressed=press, bought=any(o["transactiontype"] == "BUY" and int(o["filledshares"]) for o in api.book),
                            said=[x[:170] for x in lines if "PREVIOUS CLOSE:" in x]))
    return out


CALLS = ("placeOrderFullResponse", "modifyOrder", "cancelOrder", "orderBook", "tradeBook", "position", "ltpData", "getCandleData", "getMarketData", "rmsLimit")


def child(path, S, d, cash, tmp, start, book, kill, full, dst):
    """One life of the program in a process of its own. kill = (number of the call, "before" | "after")."""
    pid = os.fork()
    if pid:
        os.waitpid(pid, 0)
        with open(dst, "rb") as f:
            return pickle.load(f)
    count, log = [0], []

    class Mortal(R.Angel):
        def __getattribute__(self, name):
            v = object.__getattribute__(self, name)
            if name not in CALLS:
                return v

            def call(*a, **k):
                count[0] += 1
                n = count[0]
                log.append((n, name, a[0].get("transactiontype", "") if a and isinstance(a[0], dict) else "", self.clock.t))
                if kill and n == kill[0] and kill[1] == "before":
                    end(self)
                r = v(*a, **k)
                if kill and n == kill[0]:
                    end(self)
                return r
            return call

    def end(api, lines=()):
        with open(dst, "wb") as f:
            pickle.dump(dict(book=api.book, cash=api.cash, t=api.clock.t, log=log, lines=list(lines)), f)
        os._exit(0)

    def disk(P):
        """From the first moment the option is held, no file can be written."""
        if not full:
            return
        real = open

        def shut(file, mode="r", *a, **k):
            if any(x in mode for x in "wax+") and str(file).startswith(tmp) and ANGEL and ANGEL[0].held():
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(file, mode, *a, **k)
        P.open = shut
    ANGEL = []

    class Known(Mortal):
        def __init__(self, *a):
            super().__init__(*a)
            ANGEL.append(self)
    try:
        api, lines = A.day(path, S, d, cash, tmp, angel=Known, start=start, book=book, before=disk if full else None)
        end(api, lines)
    except BaseException as e:                          # noqa: BLE001 - whatever happened must reach the parent
        with open(dst, "wb") as f:
            pickle.dump(dict(broken=repr(e)), f)
        os._exit(1)


def killed(path, S, worker, workers, full=False):
    """The day is run once whole; then again and again, killed at a different call each time."""
    R.Angel.path = True
    busy, _ = some(S, 8)
    out = []
    for d, _m in busy[worker::workers]:
        with tempfile.TemporaryDirectory() as tmp:
            whole = child(path, S, d, 155_000., tmp, "11:36", None, None, False, tmp + "/x.pkl")
        log = whole["log"]
        at = {k: next((n for n, c, s, _t in log if c == "placeOrderFullResponse" and s == k), None) for k in ("BUY", "SELL")}
        sold = next((o["at"] for o in whole["book"] if o["transactiontype"] == "SELL" and int(o["filledshares"])), None)
        done = next((n for n, _c, _s, t in log if sold and t > sold), log[-1][0])
        near = sorted(set(range(max(1, at["BUY"] - 2), at["BUY"] + 9)) | {int(x) for x in np.linspace(at["BUY"] + 9, done - 3, 4)} | set(range(done - 2, done + 4)))
        for n in near:
            for when in ("before", "after"):
                with tempfile.TemporaryDirectory() as tmp:
                    one = child(path, S, d, 155_000., tmp, "11:36", None, (n, when), full, tmp + "/x.pkl")
                    held = sum((1 if o["transactiontype"] == "BUY" else -1) * int(o["filledshares"]) for o in one["book"])
                    t = R.DAY0 + timedelta(seconds=one["t"] + 60) + R.IST
                    two = child(path, S, d, one["cash"], tmp, hhmm(t.hour * 60 + t.minute), one["book"], None, False, tmp + "/y.pkl")
                if "broken" in two:
                    out.append(dict(day=str(S.days[d]), call=n, broken=two["broken"]))
                    continue
                book = two["book"]
                q = {s: sum(int(o["filledshares"]) for o in book if o["transactiontype"] == s) for s in ("BUY", "SELL")}
                rest = [o for o in book if o["status"] not in R.DONE]
                run = low = 0
                for o in sorted((o for o in book if int(o["filledshares"])), key=lambda o: o["at"]):
                    run += (1 if o["transactiontype"] == "BUY" else -1) * int(o["filledshares"])
                    low = min(low, run)
                out.append(dict(day=str(S.days[d]), call=n - at["BUY"], what=next(c for k, c, _s, _t in log if k == n), when=when, held_when_killed=held, bought=q["BUY"], left=q["BUY"] - q["SELL"], lowest=low,
                                still_resting=len(rest), size=int(whole["book"][0]["filledshares"]), said=[x[9:190] for x in two["lines"] if any(w in x for w in ("ALREADY MADE", "UNTRACKED", "restored", "did go through"))][:2]))
    return out


if __name__ == "__main__":
    what, path_, store, dst_, w_, n_ = sys.argv[1:7]
    S_ = E.Store(store)
    if what == "killed":
        res = killed(path_, S_, int(w_), int(n_), len(sys.argv) > 7)
    else:
        res = {"figures": figures, "served": served, "hand": by_hand}[what](R.load(path_), S_, int(w_), int(n_))
    with open(dst_, "w") as f_:
        json.dump(res, f_, indent=1)
    print(dst_, len(res))
