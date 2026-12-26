"""The uploaded program's own trading loop, run on real recorded prices against a simulated Angel (sections 2.5, 5.1 and 5.2).

    python -I program.py <program.py> <store dir> <out.json> replay|faults [first day] [last day] [worker] [workers] [version]

[version] names the rules in versions.py that the backtest beside the replay uses (v23.2's unless given). For program v25 set RULE=v25
in the environment: its entry reads 36 days of candles first, so its sessions start a few minutes before its window opens.

The program file is private and is not in this repository: give a copy outside it, in a folder of its own. No network and no
credentials are used: Angel's library is replaced before the program can load it, and the clock only moves when the program waits.
Prices inside a minute go open, the two extremes, close; the recorded minute has no more detail than that."""
import importlib.util
import json
import os
import sys
import tempfile
import types
import warnings
from datetime import date, datetime, timedelta

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402
import versions as V  # noqa: E402

warnings.simplefilter("ignore")
DAY0 = datetime(1970, 1, 1)
START_AT, LEAD = (os.environ.get("START_AT", "11:36"), -7) if E.TREND else ("10:14", -2)      # when a replayed session starts, and a fault case before its signal
IST = timedelta(hours=5, minutes=30)
DONE = ("complete", "rejected", "cancelled")
SAME = {"SL@EXCH": ("STOP", "BE", "TRAIL"), "STOP": ("STOP", "BE", "TRAIL"), "LATE_TP": ("LATE_TP",), "REVERSE_BRK": ("REVBRK",),
        "FAILED_BRK": ("SIGBRK",), "PDAY_LOST": ("PDH",), "EOD": ("EOD",)}


class End(BaseException):
    """The simulated session is over."""


class Clock:
    def __init__(self, at: datetime, until: datetime):
        import time
        self.real, self.t, self.until, self.stop_if = time, (at - IST - DAY0).total_seconds(), (until - IST - DAY0).total_seconds(), None

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += max(0.0, s)
        if self.t >= self.until or self.stop_if and self.stop_if():
            raise End

    def now(self):
        return DAY0 + timedelta(seconds=self.t) + IST

    def __getattr__(self, k):
        return getattr(self.real, k)


class Angel:
    """An exchange with the recorded prices behind Angel's own method names."""
    access_token, feed_token = "sim", "sim"

    def __init__(self, S, d, clock, cash):
        self.S, self.d, self.clock, self.cash = S, d, clock, cash
        self.book, self.asked = [], []
        self.true = lambda c: self.tick(self.S.p[c], c)     # what the exchange trades at
        self.shown = None                                   # what Angel's price call says, when it differs
        self.ask_over = 0.0                                 # how far the offer is above the last price
        self.no_depth = False                               # the bid and offer cannot be read
        self.bars_until = None                              # no candle after this minute
        self.close_quoted = S.x[S.d0[d] - 1, 3] / 100.0 if d else None    # the previous close Angel sends with NIFTY's price
        self.past = lambda rows, lo, hi: rows               # what Angel's candles of earlier sessions look like
        self.candle_calls = []
        self.fault = lambda o: ""
        self._request = None
        a, b = S.d0[d], S.d0[d + 1]
        self.ix = {int(S.m[j]): S.x[j] for j in range(a, b)}
        self.last = {}

    def hm(self):
        t = self.clock.now()
        return t.hour * 60 + t.minute, t.second

    path = False                                            # True: the price moves in lines through a minute, and a stop fills on the way

    def within(self, r, s):
        o, h, low, c = r
        a, b = (low, h) if c >= o else (h, low)
        if not self.path:
            return (o, a, b, c)[min(3, s // 15)] / 100.0
        q, j = (o, a, b, c), min(2, s // 20)
        return round((q[j] + (q[j + 1] - q[j]) * (s - 20 * j) / 20) / 5) / 20

    def on_the_way(self, o, trig):
        """The first price at or under the trigger since this stop was last looked at, second by second; None if it was not reached."""
        c, now = int(o["symboltoken"]), int(self.clock.t)
        since, o["looked"] = max(int(o.get("looked", now)), now - 120), now
        for t in range(since + 1, now + 1):
            at = DAY0 + timedelta(seconds=t) + IST
            px = self.tick(self.S.p[c], c, (at.hour * 60 + at.minute, at.second))
            if px is not None and px <= trig:
                return px
        return None

    def tick(self, table, key, when=None):
        m, s = when or self.hm()
        for back in range(0, 60):
            j = m - back - 555
            if 0 <= j < len(table) and table[j, 3] > 0:
                return self.within(table[j], s) if back == 0 else table[j, 3] / 100.0
        return None

    def index(self):
        m, s = self.hm()
        for back in range(0, 60):
            if m - back in self.ix:
                return self.within(self.ix[m - back], s) if back == 0 else self.ix[m - back][3] / 100.0
        return None

    # the exchange
    def held(self, tok=None):
        return sum((1 if o["transactiontype"] == "BUY" else -1) * int(o["filledshares"]) for o in self.book if tok in (None, o["symboltoken"]))

    def match(self):
        for o in self.book:
            if o["status"] in DONE or o["stuck"]:
                continue
            px = self.true(int(o["symboltoken"]))
            if px is None:
                continue
            buy, lim, trig = o["transactiontype"] == "BUY", float(o["price"]), float(o.get("triggerprice") or 0)
            px = round(px * (1 + self.ask_over), 2) if buy else px
            if o["status"] == "trigger pending":
                if self.path:
                    px = self.on_the_way(o, trig) or px
                if px > trig:
                    continue
                o["status"] = "open"
            if o["ordertype"] != "MARKET" and (px > lim if buy else px < lim):
                continue
            o.update(status="complete", filledshares=o["quantity"], averageprice=px, at=self.clock.t)
            self.cash -= (1 if buy else -1) * px * int(o["quantity"])

    # Angel's calls
    def generateSession(self, *_):
        return {"status": True}

    def placeOrderFullResponse(self, o):
        self.asked.append(self.clock.t)
        f = self.fault(o)
        if f == "refused":
            return {"status": False, "errorcode": "AB4001", "message": "order refused"}
        row = {**o, "orderid": str(1000 + len(self.book)), "status": "trigger pending" if "STOP" in o["ordertype"] else "open", "filledshares": "0",
               "averageprice": 0, "text": "", "stuck": f == "stuck"}
        self.book.append(row)
        self.match()
        return {"status": True, "data": {"orderid": row["orderid"]}}

    def modifyOrder(self, o):
        self.asked.append(self.clock.t)
        if self.path:
            self.match()                                    # what the old trigger still caught
        r = next((r for r in self.book if r["orderid"] == str(o["orderid"])), None)
        if r is None or r["status"] in DONE:
            return {"status": False, "message": "no such order"}
        r.update({k: o[k] for k in ("price", "triggerprice", "quantity") if k in o})
        return {"status": True, "data": {"orderid": r["orderid"]}}

    def cancelOrder(self, oid, _variety):
        self.asked.append(self.clock.t)
        r = next((r for r in self.book if r["orderid"] == str(oid)), None)
        if r is None or r["status"] in DONE:
            return {"status": False, "message": "no such order"}
        r["status"] = "cancelled"
        return {"status": True}

    def orderBook(self):
        self.match()
        return {"status": True, "data": [{k: v for k, v in o.items() if k not in ("stuck", "at", "looked")} for o in self.book] or None}

    def tradeBook(self):
        return {"status": True, "data": [dict(tradingsymbol=o["tradingsymbol"], transactiontype=o["transactiontype"], orderid=o["orderid"], fillsize=o["filledshares"],
                                              fillprice=o["averageprice"]) for o in self.book if int(o["filledshares"])]}

    def position(self):
        self.match()
        rows = []
        for tok in {o["symboltoken"] for o in self.book if int(o["filledshares"])}:
            mine = [o for o in self.book if o["symboltoken"] == tok and int(o["filledshares"])]
            q = {s: sum(int(o["filledshares"]) for o in mine if o["transactiontype"] == s) for s in ("BUY", "SELL")}
            v = {s: sum(int(o["filledshares"]) * o["averageprice"] for o in mine if o["transactiontype"] == s) / (q[s] or 1) for s in q}
            net, px = q["BUY"] - q["SELL"], self.quote(int(tok)) or 0
            rows.append(dict(symboltoken=tok, tradingsymbol=mine[0]["tradingsymbol"], netqty=str(net), buyqty=str(q["BUY"]), sellqty=str(q["SELL"]), lotsize="65",
                             buyavgprice=str(v["BUY"]), sellavgprice=str(v["SELL"]), ltp=str(px), realised=str(q["SELL"] * (v["SELL"] - v["BUY"])),
                             unrealised=str(net * (px - v["BUY"]))))
        return {"status": True, "data": rows or None}

    def quote(self, c):
        return self.shown(c) if self.shown else self.true(c)

    def ltpData(self, exch, _tsym, token):
        self.match()
        px = self.index() if exch == "NSE" else self.quote(int(token))
        more = {"close": self.close_quoted} if exch == "NSE" and self.close_quoted else {}
        return {"status": True, "data": {"ltp": px, **more}} if px else {"status": False, "message": "no price"}

    def getMarketData(self, mode, tokens):
        if mode == "FULL" and self.no_depth:
            return {"status": False, "message": "no quote"}
        px = {t: self.quote(int(t)) for t in tokens.get("NFO", [])}
        offer = {t: [{"price": round(p * (1 + self.ask_over), 2)}] if p else [] for t, p in px.items()}
        return {"status": True, "data": {"fetched": [{"symbolToken": t, "ltp": p, "depth": {"buy": [], "sell": offer[t]}} for t, p in px.items()]}}

    def getCandleData(self, p):
        lo, hi = (datetime.strptime(p[k], "%Y-%m-%d %H:%M") for k in ("fromdate", "todate"))
        S, out = self.S, []
        self.candle_calls.append((self.clock.t, lo, hi))
        for q in range(max(0, self.d - 45), self.d + 1):
            day = datetime.fromisoformat(str(S.days[q]))
            if day.date() < lo.date() or day.date() > hi.date():
                continue
            for j in range(S.d0[q], S.d0[q + 1]):
                t = day + timedelta(minutes=int(S.m[j]))
                if lo <= t <= hi and (q < self.d or self.bars_until is None or S.m[j] <= self.bars_until):
                    if t + timedelta(minutes=1) <= self.clock.now():
                        out.append([t.strftime("%Y-%m-%dT%H:%M:%S+05:30"), *(float(v) / 100 for v in S.x[j]), 0])
        if hi.date() < self.clock.now().date():
            out = self.past(out, lo, hi)
            if isinstance(out, dict):
                return out
        return {"status": bool(out), "data": out}

    def rmsLimit(self):
        return {"status": True, "data": {"net": f"{self.cash:.2f}"}}

    def estimateCharges(self, body):
        return {"status": True, "data": {"summary": {"total_charges": "60.00", "breakup": []}}}


class Quiet:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, _):
        return lambda *a, **k: None


def load(path):
    names = {"ANGEL_API_KEY": "x", "ANGEL_CLIENT_ID": "x", "ANGEL_PASSWORD": "x", "ANGEL_TOTP_SECRET": "A" * 16}
    for k in [k for k in os.environ if k.startswith(("ANGEL_", "MERIDIAN_"))]:
        del os.environ[k]
    os.environ.update(names)
    spec = importlib.util.spec_from_file_location("the_program", path)
    P = importlib.util.module_from_spec(spec)
    sys.modules["the_program"] = P
    spec.loader.exec_module(P)
    return P


def session(P, S, d, start, end="15:14", cash=300_000.0, setup=None, stop_flat=True):
    """One day through the program's own run. -> (the simulated Angel, the program's lines, its trades file's rows)"""
    day = str(S.days[d])
    clock = Clock(datetime.fromisoformat(f"{day}T{start}:05"), datetime.fromisoformat(f"{day}T{end}:00"))
    api, lines = Angel(S, d, clock, cash), []
    sdk = types.ModuleType("SmartApi")
    sdk.SmartConnect = lambda api_key=None: api
    sys.modules["SmartApi"] = sdk
    table = {}
    for b in S.blocks[S.b0[d]:S.b0[d + 1]]:
        exp = date.fromordinal(int(b[1]))
        for s in range(int(b[4])):
            for r in (0, 1):
                c = int(b[5]) + 2 * s + r
                k = int(b[3]) + S.step * s
                table[(exp, k, ("CE", "PE")[r])] = (f"SIM{exp:%d%b%y}{k}{('CE', 'PE')[r]}".upper(), str(c), S.lot)
    P.time, P.now_ist, P.STREAM_ON, P.ChainPublisher = clock, clock.now, False, Quiet
    P.check_ip_registered, P.ntp_offset, P.running_copies = (lambda strict=True: True), (lambda *a, **k: 0.0), (lambda *a, **k: [])
    P.Broker.option_table = lambda self: table
    P.log, P.dashboard, P.eod_report = (lambda m, c="": lines.append(f"{clock.now():%H:%M:%S} {m}")), (lambda *a, **k: None), (lambda *a, **k: None)
    if setup:
        setup(api, clock)
    flat = lambda: bool(api.book) and stop_flat and api.held() == 0 and any(o["transactiontype"] == "SELL" and int(o["filledshares"]) for o in api.book) \
        and clock.t > max(o.get("at", 0) for o in api.book) + 60  # noqa: E731
    clock.stop_if = flat
    with tempfile.TemporaryDirectory() as tmp:
        for k, v in list(vars(P).items()):
            if k.isupper() and isinstance(v, str) and k.endswith(("_FILE", "_LOG", "_JSONL", "HERE", "_CACHE")) and v.startswith(("/", tmp)):
                setattr(P, k, os.path.join(tmp, os.path.basename(v)) if k != "HERE" else tmp)
        try:
            P.trade(dry_run=False)
        except (End, SystemExit) as e:
            if isinstance(e, SystemExit):
                lines.append(f"SystemExit: {e}")
        import csv
        rows = list(csv.DictReader(open(P.TRADE_LOG, encoding="utf-8"))) if os.path.exists(P.TRADE_LOG) else []
        # the next session starts from nothing: real paths are not restored, so nothing is ever written beside the program
        for k, v in list(vars(P).items()):
            if k.isupper() and isinstance(v, str) and v.startswith(tmp):
                setattr(P, k, "/" + os.path.basename(v))
    return api, lines, rows


def replay(P, S, first, last, worker, workers, rules):
    r = E.run(S, E.cfg(**rules))
    out = []
    for g in range(len(r["day"])):
        d, day = int(r["day"][g]), str(S.days[r["day"][g]])
        if not first <= day <= last or g % workers != worker:
            continue
        api, lines, rows = session(P, S, d, START_AT)
        bt = None if r["fail"][g] else dict(m=int(S.m[r["i"][g]]) + 1, c=int(r["c"][g]), e=float(r["entry"][g]), x=float(r["exit"][g]), xm=int(S.m[r["xi"][g]]), why=E.WHY[r["why"][g]])
        buy = next((o for o in api.book if o["transactiontype"] == "BUY" and int(o["filledshares"])), None)
        sells = [o for o in api.book if o["transactiontype"] == "SELL" and int(o["filledshares"])]
        mine = None
        if buy:
            at = lambda o: DAY0 + timedelta(seconds=o["at"]) + IST  # noqa: E731
            n = sum(int(o["filledshares"]) for o in sells)
            mine = dict(sec=(at(buy) - datetime.fromisoformat(day)).total_seconds(), c=int(buy["symboltoken"]), e=buy["averageprice"], qty=int(buy["quantity"]),
                        x=sum(int(o["filledshares"]) * o["averageprice"] for o in sells) / n if n else None,
                        xsec=(at(sells[-1]) - datetime.fromisoformat(day)).total_seconds() if n else None, why=rows[-1].get("reason") if rows else None, held=api.held())
        out.append(dict(day=day, backtest=bt, program=mine, orders=len(api.asked), said=[x for x in lines if "PRICE FROZEN" in x or "best offer" in x][:3], errors=[x for x in lines if "loop error" in x or "SystemExit" in x][:2]))
    return out


def faults(P, S, _first, _last, worker, workers, _rules):
    """Each fault on a few real trade days."""
    r = E.trades(S)
    pick = [g for g in range(len(r["day"])) if r["entry"][g] < 300 and int(S.m[r["i"][g]]) < 780 and str(S.days[r["day"][g]]) > "2026-07"]
    pick = pick[::max(1, len(pick) // 6)][:6] if E.TREND else pick[::12][:6]
    out, turn = {}, iter(range(99))

    def hhmm(m):
        return f"{m // 60:02d}:{m % 60:02d}"

    def case(name, start_after=LEAD, end_after=20, **kw):
        if next(turn) % workers != worker:
            return
        res = []
        for g in pick:
            d, m = int(r["day"][g]), int(S.m[r["i"][g]])
            setup, after = kw["setup"], kw.get("after")
            api, lines, _rows = session(P, S, d, hhmm(m + 1 + start_after), hhmm(min(914, m + 1 + end_after)), setup=lambda a, c, g=g, m=m: setup(a, c, g, m), stop_flat=kw.get("stop_flat", False))
            buys = [o for o in api.book if o["transactiontype"] == "BUY"]
            res.append(dict(bought=sum(int(o["filledshares"]) for o in buys) > 0, held=api.held(), lowest_ok=api.held() >= 0, buy_orders=[o["ordertype"] for o in buys], orders=len(api.asked),
                            busiest_hour=max((sum(1 for y in api.asked if x <= y < x + 3600) for x in api.asked), default=0),
                            **(after(api, lines) if after else {})))
        out[name] = dict(days=len(res), bought=sum(x["bought"] for x in res), still_held=sum(x["held"] > 0 for x in res), short=sum(x["held"] < 0 for x in res),
                         most_orders=max(x["orders"] for x in res), busiest_hour=max(x["busiest_hour"] for x in res), first=res[0])

    def words(*w):
        return lambda api, lines: dict(said=next((x[9:140] for x in lines if any(k in x for k in w)), None))

    nothing = lambda a, c, g, m: None  # noqa: E731
    case("control: nothing wrong", setup=nothing, end_after=6)
    case("candles stopped 4 minutes ago, index price still moving", start_after=5, end_after=14, setup=lambda a, c, g, m: setattr(a, "bars_until", m), after=words("NO TRADE"))
    case("candles stopped 2 minutes ago", start_after=2, end_after=3, setup=lambda a, c, g, m: setattr(a, "bars_until", m), after=words("NO TRADE"))

    def far_offer(over):
        return lambda a, c, g, m: setattr(a, "ask_over", over)
    paid = lambda api, lines: dict(paid_over_last_price=round(float(next((o["averageprice"] for o in api.book if o["transactiontype"] == "BUY" and int(o["filledshares"])), np.nan)), 2))  # noqa: E731
    case("offer 15% above the last price", setup=far_offer(0.15), end_after=6, after=paid)
    case("offer 2% above the last price", setup=far_offer(0.02), end_after=6, after=paid)

    def unread(a, c, g, m):
        a.no_depth = True
    case("bid and offer cannot be read", setup=unread, end_after=6)

    def stuck(a, c, g, m):
        a.fault = lambda o: "stuck" if o["transactiontype"] == "BUY" else ""
    case("no buy ever fills", setup=stuck, end_after=20)

    def refused(a, c, g, m):
        a.fault = lambda o: "refused" if o["transactiontype"] == "BUY" else ""
    case("every buy refused, for two hours", setup=refused, end_after=125)

    def frozen(drop, minutes):
        """From 2 minutes after the entry Angel's price call repeats one figure while the option really loses `drop` over `minutes`."""
        def put(a, c, g, m):
            t0 = c.t - (c.now().hour * 60 + c.now().minute - (m + 4)) * 60 - c.now().second
            base = {}

            def true(q):
                if c.t < t0:
                    return a.tick(S.p[q], q)
                base.setdefault(q, a.tick(S.p[q], q))
                f = 1.0 if not minutes else min(1.0, (c.t - t0) / 60 / minutes)
                return round(base[q] * (1 - drop * f), 2)

            def shown(q):
                return a.tick(S.p[q], q) if c.t < t0 else base.get(q) or true(q) and base[q]
            a.true, a.shown = true, shown
        return put
    warned = words("PRICE FROZEN", "NO PRICE")
    case("price frozen, option slides 60% in 10 minutes", setup=frozen(0.6, 10), end_after=30, after=warned)
    case("price frozen, option gaps 60% at once", setup=frozen(0.6, 0), end_after=30, after=warned)
    case("price frozen, option gaps 60% at once, to the close", setup=frozen(0.6, 0), end_after=900, after=warned)

    def no_sale(a, c, g, m):
        frozen(0.6, 0)(a, c, g, m)
        a.shown = None
        a.fault = lambda o: "refused" if o["transactiontype"] == "SELL" and a.held() and c.now().hour * 60 + c.now().minute >= m + 4 else ""
    case("every sale refused for an hour", setup=no_sale, end_after=65)
    return out


def main(path, store, dst, what, first="0", last="9", worker="0", workers="1", version="v20-v23.2"):
    P, S = load(path), E.Store(store)
    res = (replay if what == "replay" else faults)(P, S, first, last, int(worker), int(workers), V.RULES[version])
    with open(dst, "w") as f:
        json.dump(res, f, indent=1)
    if what == "faults":
        for k, v in res.items():
            print(k, json.dumps(v))
    else:
        print(len(res), "days;", json.dumps(res[:3]))


if __name__ == "__main__":
    main(*sys.argv[1:])
