"""Section 10: the program file that is to be armed, judged by its own trades (PLAN.md, "The file that is to be armed").

    python -I armed.py trades  <program.py> <store> <out.json> <first day> <last day> <worker> <workers> [path|worst] [trades|quiet]
    python -I armed.py account <program.py> <store> <first day> <last day> <opening balance> <out.json> [deposit after the halt]
    python -I armed.py brakes  <program.py> <store> <out.json> <worker> <workers>
    python -I armed.py edge    <store with the fresh data> <folder of trades files> [folder with the worst-price fills]

The program file is private and not in this repository: give a copy with its logins blanked, in a folder of its own. trades runs every
day on which the backtest trades from the program's real first candle, each from a fresh balance (quiet: the other days). account runs one balance session after
session on the program's saved state, loading the program anew every morning as the server does; its store may be several, each with the
last day it is used for (store_old3@2019-12-31,store_w20), and v25's sessions without a signal are ended at 11:41. Prints shares and ratios, no rupees."""
import glob
import json
import os
import signal
import sys
import tempfile
import types
from datetime import date, datetime

import numpy as np

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import engine as E  # noqa: E402
import program as R  # noqa: E402
import versions as V  # noqa: E402

RULES = E.V25 if E.TREND else {**V.RULES["v20-v23.2"], "START": 614, "CUT": 839}      # RULE=v25 in the environment: program v25
OLD_LAST = "2020-12-28"                                 # the days after it are in the store used before


def leg(px, q, side):
    """engine.net's charges, one side of the trade at a time."""
    t = px * q
    ex, sb = t * .0003503, t * 1e-6
    return 20 + ex + sb + .18 * (20 + ex + sb) + (t * .00003 if side == "BUY" else t * .0015)


class Angel(R.Angel):
    """Fills lose Rs 0.30 a side, and the charges leave the balance at each fill, as they do at Angel."""

    def match(self):
        was = {o["orderid"]: o["status"] for o in self.book}
        super().match()
        for o in self.book:
            if o["status"] == "complete" and was.get(o["orderid"]) != "complete":
                q = int(o["filledshares"])
                o["averageprice"] = round(o["averageprice"] + (.30 if o["transactiontype"] == "BUY" else -.30), 2)
                self.cash -= .30 * q + leg(o["averageprice"], q, o["transactiontype"])

    def estimateCharges(self, body):
        t = sum(leg(float(o["price"]), int(o["quantity"]), o["transaction_type"]) for o in body["orders"])
        return {"status": True, "data": {"summary": {"total_charges": f"{t:.2f}", "breakup": []}}}


def day(path, S, d, cash, tmp, angel=Angel, start="11:36" if E.TREND else "10:12", end="15:14", book=None, before=None, hook=None, over=None):
    """One session of a freshly loaded program whose files live in tmp. -> (the simulated Angel, the program's lines)"""
    at = str(S.days[d])
    P = R.load(path)
    clock = R.Clock(datetime.fromisoformat(f"{at}T{start}:05"), datetime.fromisoformat(f"{at}T{end}:00"))
    api, lines, table = angel(S, d, clock, cash), [], {}
    api.book = api.book if book is None else book
    sdk = types.ModuleType("SmartApi")
    sdk.SmartConnect = lambda api_key=None: api
    sys.modules["SmartApi"] = sdk
    for b in S.blocks[S.b0[d]:S.b0[d + 1]]:
        exp = date.fromordinal(int(b[1]))
        for s in range(int(b[4])):
            for r in (0, 1):
                k = int(b[3]) + S.step * s
                table[(exp, k, ("CE", "PE")[r])] = (f"SIM{exp:%d%b%y}{k}{('CE', 'PE')[r]}".upper(), str(int(b[5]) + 2 * s + r), S.lot)
    P.time, P.now_ist, P.STREAM_ON, P.ChainPublisher = clock, clock.now, False, R.Quiet
    P.check_ip_registered, P.ntp_offset, P.running_copies = (lambda strict=True: True), (lambda *a, **k: 0.0), (lambda *a, **k: [])
    P.Broker.option_table = lambda self: table
    P.log, P.dashboard, P.eod_report = (lambda m, c="": lines.append(f"{clock.now():%H:%M:%S} {m}")), (lambda *a, **k: None), (lambda *a, **k: None)
    for k, v in list(vars(P).items()):
        if k.isupper() and isinstance(v, str) and k.endswith(("_FILE", "_LOG", "_JSONL", "_CACHE")) and v.startswith("/"):
            setattr(P, k, os.path.join(tmp, os.path.basename(v)))
    P.HERE = tmp
    if before:
        before(P)
    if over:
        clock.stop_if = lambda: over(api, clock)
    if hook:
        sleep, done = clock.sleep, []

        def tick(s):
            if not done and hook[0](api, clock):
                done.append(1)
                hook[1](P)
            sleep(s)
        clock.sleep = tick
    try:
        P.trade(dry_run=False)
        lines.append("the program ended by itself")
    except (R.End, SystemExit) as e:
        lines.append(f"{type(e).__name__} {e}")
    return api, lines


def filled(api, side):
    return [o for o in api.book if o["transactiontype"] == side and int(o["filledshares"])]


def trades(path, store, dst, first, last, worker, workers, fills="path", which="trades"):
    R.Angel.path, every = fills == "path", E.run

    def only(S, c, **k):                                # days without a backtest trade are left to the full replay of program.py
        r = every(S, c, **k)
        return {a: b[(r["fail"] == 0) == (which == "trades")] for a, b in r.items()}
    E.run = only
    res = R.replay(R.load(path), E.Store(store), first, last, int(worker), int(workers), RULES)
    with open(dst, "w") as f:
        json.dump(res, f, indent=1)
    print(dst, len(res), "days")


def account(path, store, first, last, cash, dst, deposit="0"):
    R.Angel.path = True
    cash, deposit, start, legs = float(cash), float(deposit), float(cash), []
    for s in store.split(","):
        name, _, until = s.partition("@")
        legs.append((E.Store(name), first, until or last))
        first = until + "~"                             # the next store from the day after
    rows, below = [], 0
    with tempfile.TemporaryDirectory() as tmp:
        for leg_ in legs:
            cash, deposit, below = sessions(path, *leg_, cash, deposit, start, tmp, rows, below)
            if below == 6:
                break
    with open(dst, "w") as f:
        json.dump(rows, f, indent=1)
    told(rows)


def sessions(path, S, first, last, cash, deposit, start, tmp, rows, below):
    """One store's part of account(). below: sessions in a row under -30% without a buy."""
    r = E.run(S, E.cfg(**RULES)) if E.TREND else None
    hot = set(r["day"][r["fail"] == 0].tolist()) if E.TREND else ()

    def can(d):                                         # there is a contract the rules may buy
        t = date.fromisoformat(str(S.days[d])).toordinal()
        return any(2 <= int(b[1]) - t <= 6 for b in S.blocks[S.b0[d]:S.b0[d + 1]])
    for d in range(len(S.days)):
        # a session with nothing to buy, that does not follow one with something to buy, would only start and stop
        if not first <= str(S.days[d]) <= last or not (can(d) or d and can(d - 1)):
            continue

        def over(api, clock, stop=(14 * 60 + 3 if d in hot else 11 * 60 + 41) if E.TREND else 14 * 60 + 3 if can(d) else 10 * 60 + 17):
            if filled(api, "SELL") and api.held() == 0:
                return clock.t > max(o.get("at", 0) for o in api.book) + 180
            return not api.held() and clock.now().hour * 60 + clock.now().minute >= stop
        api, lines = day(path, S, d, cash, tmp, over=over)
        st = json.load(open(os.path.join(tmp, "gk50k_state.json")))
        buys = filled(api, "BUY")
        rows.append(dict(day=str(S.days[d]), lots=sum(int(o["filledshares"]) for o in buys) // S.lot, opening=round(cash / start, 4), closing=round(api.cash / start, 4), peak=round(st["peak_equity"] / start, 4),
                         held=api.held(), sat_out=st["sat_out"], halted=st["halted"], week_halted=st["week_halted"], errors=[x for x in lines if "loop error" in x or "SystemExit" in x][:2]))
        cash = api.cash
        below = below + 1 if cash <= .7 * st["peak_equity"] and not buys else 0
        if below == 6:                                  # halted, and it stayed halted for six sessions
            if not deposit:
                break
            cash, deposit, below = cash + deposit, 0.0, 0
    return cash, deposit, below


def told(rows):
    b = [r for r in rows if r["lots"]]
    fall = [1 - r["closing"] / r["peak"] for r in rows]
    halt = next((r["day"] for r, f in zip(rows, fall) if f >= .30), None)
    print(f"{rows[0]['day']} to {rows[-1]['day']}: {len(b)} trades of {sorted({r['lots'] for r in b})} lots, the balance ends at {100 * rows[-1]['closing']:.1f}% of its start, deepest fall from the program's own peak "
          f"{100 * max(fall):.1f}%, at -30% on {halt}, sat out {[r['day'] for r in rows if r['sat_out']]}, trades left open {sum(r['held'] != 0 for r in rows)}, errors {sum(bool(r['errors']) for r in rows)}")


def brakes(path, store, dst, worker, workers):
    """Each brake of the program on three real trade days."""
    R.Angel.path, S = True, E.Store(store)
    r = E.run(S, E.cfg(**RULES))
    since, dearest = ("2026-01", 400) if E.TREND else ("2026-07", 230)               # v25 makes about one trade a week
    good = [g for g in range(len(r["day"])) if r["fail"][g] == 0 and str(S.days[r["day"][g]]) > since and 120 < r["entry"][g] < dearest and S.m[r["i"][g]] < 760 and S.m[r["xi"][g]] - S.m[r["i"][g]] > 45]
    pick, out, turn = [good[k] for k in (0, len(good) // 3, 2 * len(good) // 3)], {}, iter(range(99))

    def hhmm(m):
        return f"{m // 60:02d}:{m % 60:02d}"

    def case(name, fn):
        if next(turn) % int(workers) == int(worker):
            out[name] = [fn(int(r["day"][g]), int(S.m[r["i"][g]])) for g in pick]

    def said(lines, *w):
        return next((x[9:150] for x in lines if x[9:11] != "  " and any(k in x for k in w)), "")

    def bought(cash, state=None, control=None):
        def fn(d, m):
            def before(P):
                if state:
                    prev = str(S.days[d - 1])
                    P.State(**{**dict(session_date=prev, week_id=P.week_of(datetime.fromisoformat(prev)), start_equity=cash, peak_equity=cash, week_start_equity=cash), **state}).save()
                if control:
                    with open(P.CONTROL_FILE, "w") as f:
                        json.dump(control, f)
            with tempfile.TemporaryDirectory() as tmp:
                api, lines = day(path, S, d, cash, tmp, angel=R.Angel, end=hhmm(m + 4), before=before)
            return dict(lots=sum(int(o["filledshares"]) for o in filled(api, "BUY")) // S.lot, said=said(lines, "sitting out", "CONTROL"))
        return fn

    def five_minutes_in(api, clock):
        b = filled(api, "BUY")
        return bool(b) and clock.t - b[0]["at"] >= 300

    def stop(d, m):
        with tempfile.TemporaryDirectory() as tmp:
            api, lines = day(path, S, d, 155_000., tmp, angel=R.Angel, end=hhmm(m + 30), hook=(five_minutes_in, lambda P: P.GATE.handler(signal.SIGINT, None)))
        return dict(held=api.held(), ended=lines[-1], seconds=round(max(o["at"] for o in filled(api, "SELL")) - filled(api, "BUY")[0]["at"] - 300))

    def die(P):
        raise R.End()

    def killed(d, m):
        with tempfile.TemporaryDirectory() as tmp:
            api, _ = day(path, S, d, 155_000., tmp, angel=R.Angel, end=hhmm(m + 30), hook=(five_minutes_in, die))
            held, resting, t = api.held(), sum(o["status"] == "trigger pending" for o in api.book), api.clock.now()
            api, lines = day(path, S, d, api.cash, tmp, angel=R.Angel, start=hhmm(t.hour * 60 + t.minute + 1), book=api.book)
        return dict(held_when_killed=held, stop_resting=resting, buys=len(filled(api, "BUY")), held_at_the_end=api.held(), said=said(lines, "OPEN POSITION restored"))
    for c in (155_000., 199_900., 200_000., 310_000., 1_050_000., 3_000_000.):
        case(f"size at {c:,.0f}", bought(c))
    case("31% under the peak", bought(107_000., dict(peak_equity=155_000.)))
    case("29% under the peak", bought(110_100., dict(peak_equity=155_000.)))
    case("four losses in a row", bought(155_000., dict(consec_losses=4)))
    case("three losses in a row", bought(155_000., dict(consec_losses=3)))
    case("the week's loss limit passed", bought(155_000., dict(realised_week=-25_100., week_halted=True)))
    case("Halt new entries pressed", bought(155_000., control={"entries": "halt"}))
    case("Stop pressed 5 minutes into the trade", stop)
    case("killed 5 minutes into the trade, started again a minute later", killed)
    with open(dst, "w") as f:
        json.dump(out, f, indent=1)
    for k, v in out.items():
        print(k, json.dumps(v))


def share(r, who="program"):
    q = r[who]
    return float(E.net(q["e"], q["x"], E.SLIP, 65)) / (q["e"] * 65)


def edge(fresh, folder, worst=None):
    import decide as DD
    import newdata as D
    Z = E.Store(fresh)
    unseen = dict(zip(Z.days.astype(str).tolist(), Z.unseen.tolist()))

    def read(where):
        rows = [r for f in sorted(glob.glob(where + "/**/*.json", recursive=True)) for r in json.load(open(f)) if r["program"] and r["program"]["x"] is not None]
        rows = {r["day"]: r for r in rows}
        old = [r for d, r in sorted(rows.items()) if d <= OLD_LAST]
        return old, [r for d, r in sorted(rows.items()) if d > OLD_LAST and unseen[d]], [r for d, r in sorted(rows.items()) if d > OLD_LAST and not unseen[d]]

    def week(r):
        return (date.fromisoformat(r["day"]).toordinal() - 1) // 7

    def line(name, v, k, money=None):
        p, z = D.chance(np.asarray(v), np.asarray(k))
        pf = "" if money is None else f", profit factor {E.pf(np.asarray(money)):.2f}"
        print(f"{name}: {len(v)} trades, won {100 * np.mean(np.asarray(v) > 0):.0f}%, average {100 * np.mean(v):+.2f}%{pf}, chance it makes money {100 * p:.0f}%, range {100 * z[0]:+.1f} to {100 * z[1]:+.1f}")

    def rows_line(name, rows):
        line(name, [share(r) for r in rows], [week(r) for r in rows], [share(r) * r["program"]["e"] for r in rows])
        line("   the backtest on the same days", [share(r, "backtest") for r in rows], [week(r) for r in rows], [share(r, "backtest") * r["backtest"]["e"] for r in rows])
    old, new, tuned = read(folder)
    every = old + new + tuned
    same = [r for r in every if r["backtest"]["c"] == r["program"]["c"]]
    print(f"{len(every)} trades; same contract {len(same)}, same kind of exit {sum(r['backtest']['why'] in R.SAME.get(r['program']['why'], ()) for r in same)}, left open or short {sum(r['program']['held'] != 0 for r in every)}, "
          f"errors {sum(bool(r['errors']) for r in every)}, guard messages {sum(bool(r['said']) for r in every)}, most order requests in a day {max(r['orders'] for r in every)}")
    for name, rows in (("the 268 not built on", old + new), ("2017-2020", old), ("2019-2020", [r for r in old if r["day"] >= "2019"]), ("December 2020 to May 2021", [r for r in new if r["day"] < "2022"]),
                       ("since 28 May 2026", [r for r in new if r["day"] > "2026-05-27"]), ("the years it was built on", tuned)):
        if rows:
            rows_line(name, rows)
    v = np.sort([share(r) * r["program"]["e"] for r in old + new])[::-1]
    print(f"the best 10 of the 268 made {v[:10].sum() / v.sum():.1f} times the total")
    if worst:
        o, n, _ = read(worst)
        rows_line("the 268, every stop at the worst price of its minute", o + n)
    # the pooled condition: SENSEX and BANKNIFTY trades lose, per kind of exit, what the file loses against the backtest
    kinds = {}
    for r in every:
        kinds.setdefault(r["backtest"]["why"], []).append(share(r) - share(r, "backtest"))
    gap = {k: float(np.mean(q)) for k, q in kinds.items()}
    print("the file less the backtest, by the backtest's exit:", {k: (len(q), round(100 * float(np.mean(q)), 2)) for k, q in kinds.items()})
    T, own, w, block = DD.Trades(fresh), {r["day"]: share(r) for r in every}, [], []
    for g, (m, window, days, _) in enumerate(T.legs):
        r = E.run(T.S[m], E.cfg(**{**RULES, "PMAX": DD.CAP[m], "DMIN": 2, "DMAX": 6, **window}), days=days)
        q, ok = np.full(len(days), np.nan), r["fail"] == 0
        q[ok] = E.net(r["entry"][ok], r["exit"][ok], DD.SLIP[m], T.S[m].lot) / (r["entry"][ok] * T.S[m].lot)
        if m == "NIFTY":
            q = np.array([own.get(str(T.S[m].days[d]), x) for d, x in zip(days, q)])
        else:
            q[ok] += np.array([gap[E.WHY[k]] for k in r["why"][ok]])
        w.append(q)
        block.append(g * 1_000_000 + (T.S[m].dord[days] - 1) // 7)
    w, block = np.concatenate(w), np.concatenate(block)
    j = T.live & ~np.isnan(w)
    a, k = [share(r) for r in old], [9_000_000 + week(r) for r in old]
    line("the 775 nearest to the live trade", w[j], block[j])
    line("those and 2017-2020", np.r_[w[j], a], np.r_[block[j], k])
    sd = np.std([share(r) for r in old + new])
    for name, e in (("the 268", np.mean([share(r) for r in old + new])), ("those pooled", np.r_[w[j], a].mean()), ("the years it was built on", np.mean([share(r) for r in tuned]) if tuned else np.nan)):
        print(f"if the edge is {100 * e:+.2f}% a trade ({name}), an 80% chance of proving it takes {((1.645 + .842) * sd / e) ** 2:,.0f} trades")


if __name__ == "__main__":
    {"trades": trades, "account": account, "brakes": brakes, "edge": edge}[sys.argv[1]](*sys.argv[2:])
