"""The template's order handling against a simulated Angel with faults put in (docs/RISK_REGISTER.md, F1 to F37).

The template's own self-test puts the register's faults in one at a time. Here they come at random and together, and
in the situations a person makes: a trade sold in the app, a Stop at a bad moment, the next morning. What must hold
whatever Angel does: one trade, never short, no order left behind, and the books saying what really happened.

SimAngel is an exchange for testing order handling. It says nothing about a strategy: backtests use real prices only.
"""

from __future__ import annotations

import importlib.util
import json
import os
import random
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import pytest

from app import notify, program_status, slippage
from shared.event_types import classify_line

TEMPLATE = Path(__file__).resolve().parents[2] / "docs" / "templates" / "meridian_program_template.py"


@pytest.fixture(scope="module")
def T():
    spec = importlib.util.spec_from_file_location("meridian_template", TEMPLATE)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["meridian_template"] = mod
    spec.loader.exec_module(mod)
    yield mod
    del sys.modules["meridian_template"]


def until(sim, hhmmss: str) -> None:
    sim.run((datetime.fromisoformat(f"{sim.clock.now():%Y-%m-%d}T{hhmmss}") - sim.clock.now()).total_seconds())


def never_short(sim) -> bool:
    return sim.angel.lowest >= 0


def working(sim, T) -> list[dict]:
    return [o for o in sim.angel.book if o["status"] not in T.FINAL]


def without_probes(orders: list[dict], T) -> list[dict]:
    """All but the bids at 0.05, which only show whether Angel's list is up to date (F35)."""
    return [o for o in orders if not T.is_probe(o)]


CALLS = ["orderBook", "position", "cancelOrder", "ltpData", "getMarketData", "rmsLimit", "placeOrderFullResponse",
         "modifyOrder", "getCandleData"]
FAULTS = ["", "", "lost", "vanished", "refused", "stuck", "partial", "killed"]


def trouble(T, sim, rnd, until_hhmm: str) -> None:
    """Faults of every kind, together and at random, until this time."""
    a = sim.angel
    a.tags = rnd.random() < 0.8
    a.faults = [rnd.choice(FAULTS) for _ in range(rnd.randint(1, 4))]
    a.late = rnd.choice([0.0, 0.0, 8.0, 25.0])
    while sim.clock.now().strftime("%H:%M") < until_hhmm:
        a.down = set(rnd.sample(CALLS, rnd.choice([0, 0, 1, 2, 4])))
        a.gate = set(rnd.sample(CALLS, rnd.choice([0, 0, 1, 2])))       # the gateway answers in Angel's place (F32)
        a.dead = a.dead or rnd.random() < 0.05
        if rnd.random() < 0.10:
            a.kill_in = rnd.randint(1, 12)
        if rnd.random() < 0.15:
            a.faults.append(rnd.choice(FAULTS))
        if rnd.random() < 0.10:
            a.misread.append(rnd.choice([None, 20.0, 900.0]))
        if rnd.random() < 0.10:
            a.still_for = rnd.choice([15.0, 60.0, 240.0])
            a.faults.insert(0, rnd.choice(["still", "still lost"])) if rnd.random() < 0.5 else a.stand_still()
        a.move(T.tick(max(5.0, a.px * rnd.choice([1.0, 1.01, 0.99, 1.05, 0.95, 0.9, 0.7]))))
        sim.run(rnd.choice([4, 10, 30]))


@pytest.mark.parametrize("seed", range(100))
def test_random_faults_never_leave_the_account_short_or_doubled(T, tmp_path, seed):
    """Fourteen minutes of faults; Angel is well again from 15:09. Then the account is flat, nothing is left waiting at
    the exchange, and the trades file has what really happened."""
    with T.simulation(tmp_path) as sim:
        a = sim.angel
        trouble(T, sim, random.Random(seed), "15:09")
        a.down, a.gate, a.faults, a.misread, a.dead, a.kill_in, a.still = set(), set(), [], [], False, -1, {}
        until(sim, "15:13:00")
        story = "\n".join(sim.lines[-40:])
        assert never_short(sim), story
        assert sum(q for _, q, _ in a.deals if q > 0) <= 130, "bought twice\n" + story
        assert a.held == 0 and sim.t.s.position is None, story
        assert working(sim, T) == [], story
        a.move(1.0)                                     # nothing is left that a fall could still sell
        assert a.held == 0
        bought = [o for o in a.book if o["transactiontype"] == "BUY" and o["filledshares"] != "0"]
        rows = sim.trades()
        assert len(rows) == len(bought) <= 1, story
        if rows:
            sold = [(int(o["filledshares"]), float(o["averageprice"])) for o in a.book
                    if o["transactiontype"] == "SELL" and o["filledshares"] != "0"]
            assert int(rows[0]["qty"]) == int(bought[0]["filledshares"]) == sum(q for q, _ in sold)
            assert float(rows[0]["entry_prem"]) == pytest.approx(float(bought[0]["averageprice"]), abs=0.01)
            assert float(rows[0]["exit_prem"]) == pytest.approx(sum(q * p for q, p in sold) / sum(q for q, _ in sold), abs=0.01)


@pytest.mark.parametrize("seed", range(60))
def test_random_stop_in_the_middle_of_trouble_never_claims_a_sale_it_did_not_make(T, tmp_path, seed):
    """Stop is pressed while the faults go on. Exit code 0 means flat with nothing left waiting; anything else is said."""
    rnd = random.Random(seed)
    with T.simulation(tmp_path) as sim:
        trouble(T, sim, rnd, rnd.choice(["14:56", "14:57", "14:59"]))
        sim.angel.kill_in, sim.angel.faults = -1, [f for f in sim.angel.faults if f != "killed"]    # that is a crash, not a Stop
        code, story = sim.stop(), "\n".join(sim.lines[-25:])
        assert never_short(sim), story
        if code == 0:
            assert sim.angel.held == 0 and without_probes(working(sim, T), T) == [], story
        else:
            assert code == 3 and any(m.startswith("ERROR: stopped") or "MAY STILL BE RESTING" in m for m in sim.lines), story
            assert "critical" in {(notify.classify({"message": m, "source": "program"}) or ("", ""))[1] for m in sim.lines[-6:]}, story


# ── a trade closed by a person ───────────────────────────────────────────────
def test_stop_after_the_trade_was_sold_in_the_app_does_not_sell_again(T, tmp_path):
    """The runbook's case: someone sells in the Angel app, then presses Stop. Selling again would leave a short."""
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.trade(-130)
        assert sim.stop() == 0
        assert sim.angel.held == 0 and never_short(sim) and working(sim, T) == []
        assert sim.trades()[0]["reason"] == "OUTSIDE"


def test_a_trade_sold_in_the_app_is_noticed_and_its_stop_order_taken_away(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        assert len(working(sim, T)) == 1                 # the resting stop
        sim.angel.trade(-130)
        sim.run(40)
        assert sim.t.s.position is None and working(sim, T) == []
        sim.angel.move(100.0)
        assert sim.angel.held == 0                       # the old stop did not sell what was no longer there
        assert any("sold outside this program" in m for m in sim.lines)


def test_part_of_the_trade_sold_in_the_app_leaves_the_rest_managed(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.trade(-65)
        sim.run(40)
        assert sim.t.s.position["qty"] == 65 and sim.t.s.position["lots"] == 1
        assert [o["quantity"] for o in working(sim, T)] == ["65"]       # and its stop is for what is left
        until(sim, "15:10:30")
        assert sim.angel.held == 0 and never_short(sim) and len(sim.trades()) == 1
        assert sim.trades()[0]["qty"] == "130"


def test_a_late_position_list_after_the_buy_is_not_taken_for_a_sale(T, tmp_path):
    """Traded once already today, so the list has the contract at zero; it still says zero 20 seconds after the buy."""
    with T.simulation(tmp_path) as sim:
        sim.angel.trade(130)
        sim.angel.trade(-130)
        sim.clock.sleep(60)
        sim.angel.late = 20.0
        sim.run(90)
        assert sim.t.s.position["qty"] == 130 and not any("outside" in m for m in sim.lines)


def test_no_new_trade_while_the_account_holds_something_it_does_not_know(T, tmp_path):
    """After a lost state file, or a trade made by hand: the program does not add a second position to it."""
    with T.simulation(tmp_path) as sim:
        sim.angel.trade(65)
        sim.run(60)
        assert sim.angel.book == [] and any("did not buy" in m for m in sim.lines)
    (tmp_path / "second").mkdir()
    with T.simulation(tmp_path / "second") as sim:
        sim.angel.down = {"position"}
        sim.run(60)
        assert sim.angel.book == [] and any("positions cannot be read" in m for m in sim.lines)


# ── stopping and starting ────────────────────────────────────────────────────
def test_stop_pressed_while_the_buy_is_unanswered_sells_what_was_bought(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.angel.faults, sim.angel.down = ["lost"], {"orderBook"}
        at_first, sim.angel.position = sim.angel.position, lambda: {"status": True, "data": None}
        sim.run(4)
        assert sim.t.s.intent and sim.t.s.position is None
        sim.angel.down, sim.angel.position = set(), at_first
        assert sim.stop() == 0 and sim.angel.held == 0 and never_short(sim) and working(sim, T) == []


def test_a_buy_that_never_reached_angel_is_not_sent_again_that_day(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.angel.faults = ["vanished"]
        sim.run(240)
        assert without_probes(sim.angel.book, T) == [] and working(sim, T) == []
        assert sum("No other buy today" in m for m in sim.lines) == 1
        assert sim.stop() == 3                            # and a Stop says that one order's fate is unknown
        assert any("without knowing what became of the order BUY" in m for m in sim.lines)


def test_a_buy_that_turns_up_late_is_taken_on_and_given_a_stop(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.angel.faults, sim.angel.still_for = ["still lost"], 90.0
        sim.run(80)
        assert sim.angel.held == 130 and sim.t.s.position is None                # both lists stand still, and it says so
        assert any("cannot confirm what is held" in m for m in sim.lines) and not any("No other buy" in m for m in sim.lines)
        sim.run(60)
        assert sim.t.s.position["qty"] == 130 and len(working(sim, T)) == 1
        until(sim, "15:10:30")
        assert sim.angel.held == 0 and never_short(sim) and len(sim.trades()) == 1


def test_a_buy_that_only_the_position_list_shows_is_taken_on(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.angel.faults, sim.angel.hollow = ["lost"], True
        sim.run(20)
        assert sim.t.s.position["qty"] == 130 and len(working(sim, T)) == 1


def test_no_order_list_and_positions_that_stand_still_do_not_sell_twice(T, tmp_path):
    """The sale is done and never answered. From then on the order list gives errors, and the position list is an old one."""
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.faults, sim.angel.still_for = ["still lost"], 1e9
        until(sim, "15:10:04")
        sim.angel.down = {"orderBook"}
        until(sim, "15:20:00")
        assert sim.angel.held == 0 and never_short(sim) and any("order list cannot be read" in m for m in sim.lines)
        sim.angel.down, sim.angel.still = set(), {}
        sim.run(60)
        assert sim.t.s.position is None and len(sim.trades()) == 1 and never_short(sim) and working(sim, T) == []


def test_the_stop_sold_while_the_program_was_down(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.move(138.0)                             # with no program running
        sim.start()
        sim.run(10)
        assert sim.angel.held == 0 and never_short(sim) and sim.t.s.position is None
        assert (sim.trades()[0]["reason"], float(sim.trades()[0]["exit_prem"])) == ("SL@EXCH", 138.0)


def test_a_restart_the_next_morning_does_not_sell_what_angel_squared_off(T, tmp_path):
    """The program died with the trade open and Angel squared it off. The next day's list does not have the contract."""
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.deals, sim.angel.book = [], []
        sim.clock.t = datetime(2026, 12, 21, 9, 20)
        sim.start()
        sim.run(60)
        assert never_short(sim) and sim.trades()[0]["reason"] == "OUTSIDE"
        assert not any(o["transactiontype"] == "SELL" and o["filledshares"] != "0" for o in sim.angel.book)


def test_nothing_is_sent_before_the_market_opens(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.book = []
        sim.clock.t = datetime(2026, 12, 21, 9, 5)
        sim.start()
        sim.t.s.position["leaving"] = "EOD"               # it could not sell the day before
        until(sim, "09:14:50")
        assert sim.angel.book == []
        until(sim, "09:15:20")
        assert [r["reason"] for r in sim.trades()] == ["EOD"] and never_short(sim)


# ── the rest of the day ──────────────────────────────────────────────────────
def test_sell_now_from_the_desk_is_remembered_until_it_is_done(T, tmp_path):
    """The button's id counts once and lasts two minutes, so a sale that fails at first must not need it again."""
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.faults = ["refused", "", "refused", ""]
        (tmp_path / "gk50k_control.json").write_text(
            json.dumps({"entries": "allow", "exit_now": {"id": "a1", "ts": sim.clock.time()}}))
        sim.run(30)
        assert sim.angel.held == 0 and [r["reason"] for r in sim.trades()] == ["MANUAL"]


def test_a_rising_stop_is_moved_at_the_exchange_without_a_gap(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        T.stop_level = lambda entry, peak, mins: round(peak * 0.7, 2)
        sim.run(60)
        sim.angel.move(220.0)
        sim.run(20)
        live = working(sim, T)
        assert len(live) == 1 and float(live[0]["triggerprice"]) == 154.0 and float(live[0]["price"]) == pytest.approx(146.3)
        assert len([o for o in sim.angel.book if float(o["triggerprice"])]) == 1          # moved, not replaced
        sim.angel.move(200.0)
        sim.run(20)
        assert sim.t.s.position["stop_price"] == 154.0                                    # and it never comes down


def test_a_wrong_high_price_does_not_lift_the_stop(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        T.stop_level = lambda entry, peak, mins: round(peak * 0.7, 2)
        sim.run(60)
        sim.angel.misread = [900.0]
        sim.run(60)
        assert sim.angel.held == 130 and sim.t.s.position["stop_price"] == 140.0


def test_a_refused_stop_is_asked_for_again_for_as_long_as_the_trade_is_open(T, tmp_path):
    """v22 stops asking after five refusals (F12)."""
    with T.simulation(tmp_path) as sim:
        sim.angel.faults = [""] + ["refused"] * 12
        sim.run(20)
        status = sim.status()["position"]
        assert status["exchange_orders"] == {} and any("refused the stop order" in m for m in sim.lines)
        sim.run(60)
        assert len(working(sim, T)) == 1


def test_retries_do_not_slow_down_to_a_minute(T, tmp_path):
    """F11: each refusal doubled the wait, to 60 seconds, for the rest of the day."""
    with T.simulation(tmp_path) as sim:
        until(sim, "15:09:50")
        sim.angel.faults = ["refused"] * 400              # sales and stops alike
        until(sim, "15:14:00")
        assert sim.angel.held == 130
        sim.angel.faults = []
        sim.run(2 * T.RETRY_SLOW_SEC)
        assert sim.angel.held == 0


def test_a_balance_that_hangs_is_never_waited_for_by_the_main_loop(T, tmp_path):
    """F3. The balance and the index are read by the reader's own thread; a pass of the main loop asks for neither."""
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        asked = []
        ask = sim.t.b.ask
        sim.t.b.ask = lambda what, *a, **k: (asked.append((what, a[:1])), ask(what, *a, **k))[1]
        for _ in range(20):
            sim.t.step(sim.clock.now())
            sim.clock.sleep(2)
        assert "rmsLimit" not in {w for w, _ in asked} and ("ltpData", ("NSE",)) not in asked


def test_an_error_in_the_strategy_does_not_stop_the_1510_sale(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        T.stop_level = T.exit_reason = lambda *a: 1 / 0
        until(sim, "15:11:00")
        assert any("ERROR: the exit rules: ZeroDivisionError" in m for m in sim.lines)
        assert sim.angel.held == 0 and never_short(sim)


def test_the_signal_is_worked_out_on_closed_candles_only(T, tmp_path):
    """The candle still forming is not in a backtest, and what it shows can be gone by the end of its minute."""
    seen = []
    with T.simulation(tmp_path) as sim:
        T.signal_view = lambda closes, now: seen.append((now, list(closes))) or ""
        sim.run(130)
    assert len(seen) > 50 and all(set(c) == {24_500.0} for _, c in seen)       # the one still forming is given as 1.0


@pytest.mark.parametrize("live", [True, False], ids=["live", "paper"])
def test_no_trade_while_angels_candles_stand_still(T, tmp_path, live):
    """Angel's prices can move on while its candles do not: a breakout on them is old news."""
    with T.simulation(tmp_path, live=live) as sim:
        T.ENTRY_START, sim.angel.bars_end = "14:57", datetime(2026, 12, 18, 14, 53)
        sim.run(240)                                     # the candles stop before the first trade may be made
        said = [m for m in sim.lines if "NO TRADE on Angel's index candles" in m]
        assert sim.t.s.position is None and sim.status()["signal"] == "" and len(said) == 2         # said once a minute
        assert classify_line(said[0]) == "system.warn" and notify.classify({"message": said[0], "source": "program"}) is None
        sim.angel.bars_end = None
        sim.run(20)
        assert sim.t.s.position["qty"] == 130


def test_paper_sends_nothing_and_goes_through_the_same_steps(T, tmp_path):
    with T.simulation(tmp_path, live=False) as sim:
        sim.run(60)
        assert sim.t.s.position["qty"] == 130 and "exchange_orders" not in sim.status()["position"]
        until(sim, "15:10:30")
        assert sim.angel.book == [] and sim.angel.deals == []
        assert [r["reason"] for r in sim.trades()] == ["EOD"] and not any("SLIPPAGE" in m for m in sim.lines)


# ── the server going down, its disk full ─────────────────────────────────────
@pytest.mark.parametrize("seed", range(30))
def test_the_server_going_down_in_the_middle_of_trouble(T, tmp_path, seed):
    """Whatever the program was doing: the account is not short, and a trade still held is either under a stop at the
    exchange or said to be open."""
    rnd = random.Random(seed)
    with T.simulation(tmp_path) as sim:
        trouble(T, sim, rnd, rnd.choice(["14:56", "14:57", "14:59"]))
        sim.angel.kill_in, sim.angel.faults = -1, [f for f in sim.angel.faults if f != "killed"]
        code, story = sim.stop("SERVER_STOPPING"), "\n".join(sim.lines[-25:])
        assert never_short(sim), story
        if code == 0:
            assert sim.angel.held == 0 and without_probes(working(sim, T), T) == [], story
        elif any("SERVER STOPPING with" in m for m in sim.lines):
            assert [int(o["quantity"]) for o in without_probes(working(sim, T), T)] == [sim.angel.held], story
        else:
            assert any(m.startswith("ERROR: stopped") or "MAY STILL BE RESTING" in m for m in sim.lines), story


def test_a_paper_trade_is_kept_when_the_server_goes_down(T, tmp_path):
    with T.simulation(tmp_path, live=False) as sim:
        sim.run(60)
        assert sim.stop("SERVER_STOPPING") == 3 and sim.status()["position"]["qty"] == 130
        assert not any(notify.classify({"message": m, "source": "program"}) == ("unprotected", "critical") for m in sim.lines)


def test_with_the_disk_full_it_still_sells_and_writes_the_trade_down_later(T, tmp_path, monkeypatch):
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        full = [True]
        real_json, real_open = T.write_json_atomic, open

        def write(path, data, keep=False):
            if full[0]:
                raise OSError(28, "No space left on device")
            real_json(path, data, keep)

        def open_(*a, **k):
            if full[0]:
                raise OSError(28, "No space left on device")
            return real_open(*a, **k)

        monkeypatch.setattr(T, "write_json_atomic", write)
        monkeypatch.setattr(T, "open", open_, raising=False)
        until(sim, "15:12:00")
        assert sim.angel.held == 0 and sim.trades() == [] and len(sim.t.s.unrecorded) == 1
        assert notify.classify({"message": next(m for m in sim.lines if "STATE FILE" in m), "source": "program"})[0] == "state_file"
        full[0] = False
        sim.run(10)
        assert [r["reason"] for r in sim.trades()] == ["EOD"] and sim.t.s.unrecorded == []


def test_a_buy_that_cannot_be_written_down_is_not_sent(T, tmp_path, monkeypatch):
    with T.simulation(tmp_path) as sim:
        def full(*_a, **_k):
            raise OSError(28, "No space left on device")

        monkeypatch.setattr(T, "write_json_atomic", full)
        sim.run(60)
        assert sim.angel.book == []


def test_a_print_that_fails_does_not_end_the_program_and_is_printed_later(T, monkeypatch):
    printed, full = [], [True]

    def print_(line, flush=False):
        if full[0]:
            raise OSError(28, "No space left on device")
        printed.append(line)

    monkeypatch.setattr(T, "print", print_, raising=False)
    T.say("one")
    T.say("two")
    full[0] = False
    T.say("three")
    assert printed == ["\none", "two", "three"]


# ── what the desk makes of it ────────────────────────────────────────────────
def test_the_desk_reads_the_status_and_the_lines(T, tmp_path):
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        snap = program_status.program_snapshot(sim.status(), name="x", mode="live", pid=None)
        pos = snap["position"]
        assert pos["exchange_stop"] is True and pos["qty"] == 130 and snap["account"]["equity"] == pytest.approx(200_000)
        sim.angel.dead = True
        sim.angel.down = {"generateSession"}
        sim.run(10)
        kinds = [classify_line(m)[0] if isinstance(classify_line(m), tuple) else classify_line(m) for m in sim.lines]
        assert {"trade.entry", "order.placed", "order.filled", "broker.session"} <= set(kinds)
        fills = [slippage.parse(m) for m in sim.lines if "SLIPPAGE" in m]
        assert [(f["kind"], f["ref"], f["fill"]) for f in fills] == [("entry", 200.0, 200.0)]


def test_a_failed_stop_leaves_the_trade_on_the_last_status(T, tmp_path):
    """The desk's "TRADE LEFT OPEN" alert reads it from there."""
    with T.simulation(tmp_path) as sim:
        sim.run(60)
        sim.angel.down = {"placeOrderFullResponse"}
        assert sim.stop() == 3
        last = sim.status()
        assert last["state"] == "STOPPED" and last["position"]["qty"] == 130 and program_status.has_figures(last)
        assert any("could NOT be sold" in m for m in sim.lines)


def test_angels_library_is_kept_from_printing_the_login_token(T, tmp_path, monkeypatch, capfd):
    """It prints, and files under logs/, the headers of every failed request: the login token and the API key."""
    import SmartApi.smartConnect as lib

    class Answer:
        status_code = 200

        def __init__(self, data):
            self.content = json.dumps({"status": True, "data": data}).encode()

    def request(method, url, **_):
        if "loginByPassword" in url:
            return Answer({"jwtToken": "TOKEN-IN-HEADERS", "refreshToken": "r", "feedToken": "f"})
        if "getProfile" in url:
            return Answer({"clientcode": "C1"})
        raise TimeoutError("no answer")

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(lib.requests, "request", request)
    for key, value in {"ANGEL_API_KEY": "KEY-IN-HEADERS", "ANGEL_CLIENT_ID": "C1", "ANGEL_PASSWORD": "0",
                       "ANGEL_TOTP_SECRET": "A" * 16, "ANGEL_PUBLIC_IP": "203.0.113.5"}.items():
        monkeypatch.setenv(key, value)
    b = T.Broker()
    assert b.login() and b.api.requestHeaders()["X-ClientPublicIP"] == "203.0.113.5"
    assert b.ask("orderBook") == (None, "TimeoutError")
    said = "".join(capfd.readouterr()) + "".join(p.read_text() for p in tmp_path.rglob("*") if p.is_file())
    assert "did not answer orderBook" in said and "IN-HEADERS" not in said


# ── as a real process: real signals, a real kill, a real second start ────────
STUB = '''
"""Stands in for Angel's library: the program's own simulated Angel, with its book kept in a file."""
import json, os, signal, time, types, __main__
BOOK = os.environ["SIM_BOOK"]
class SmartConnect(__main__.SimAngel):
    clientPublicIp = ""
    def __init__(self, api_key=None):
        super().__init__(types.SimpleNamespace(time=time.time))
        if os.path.exists(BOOK):
            self.book, self.deals = json.load(open(BOOK))
            self.deals = [tuple(d) for d in self.deals]
    def placeOrderFullResponse(self, o):
        r = super().placeOrderFullResponse(o)
        json.dump([self.book, self.deals], open(BOOK, "w"))
        if os.environ.get("SIM_KILL") == o["transactiontype"]:
            os.kill(os.getpid(), signal.SIGKILL)      # Angel has the order; the program never hears
        return r
    def cancelOrder(self, oid, variety):
        r = super().cancelOrder(oid, variety)
        json.dump([self.book, self.deals], open(BOOK, "w"))
        return r
'''
FILLED_IN = [
    ('ENTRY_START = "10:15"', 'ENTRY_START = "00:00"'), ('ENTRY_CUTOFF = "14:00"', 'ENTRY_CUTOFF = "24:00"'),
    ('FORCE_CLOSE = "15:10"', 'FORCE_CLOSE = "24:00"'), ("LOOP_SEC = 2.0", "LOOP_SEC = 0.1"),
    ('return "09:15" <= hhmm(t) < "15:30"', "return True"),
    ('"""\'CE\', \'PE\' or \'\' (no trade). Replace with the real signal."""\n    return ""', 'return "CE"'),
    ('expiries and the lot size: check LOT_SIZE against it."""\n    return None',
     'expiries."""\n    return {"tsym": "SIMCE", "token": "1", "right": right, "strike": 24400, "expiry": "2026-12-22"}'),
]


@pytest.fixture
def program(tmp_path):
    """The template filled in with a strategy that buys at once, started as the desk starts it."""
    src = TEMPLATE.read_text(encoding="utf-8")
    for old, new in FILLED_IN:
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    (tmp_path / "algo.py").write_text(src, encoding="utf-8")
    (tmp_path / "SmartApi").mkdir()
    (tmp_path / "SmartApi" / "__init__.py").write_text(STUB, encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(tmp_path), "SIM_BOOK": str(tmp_path / "book.json"), "MERIDIAN_ALGO_ID": "algo",
           "ANGEL_API_KEY": "k", "ANGEL_CLIENT_ID": "c", "ANGEL_PASSWORD": "p", "ANGEL_TOTP_SECRET": "A" * 16}
    started = []

    def start(**extra):
        proc = subprocess.Popen([sys.executable, "-u", "algo.py", "--live"], cwd=tmp_path, env={**env, **extra},
                                stdout=(tmp_path / "out.txt").open("ab"), stderr=subprocess.STDOUT, start_new_session=True)
        started.append(proc)
        return proc

    yield tmp_path, start
    for proc in started:
        if proc.poll() is None:
            proc.kill()


def _holding(folder: Path, proc) -> bool:
    try:
        st = json.loads((folder / "algo_status.json").read_text())
    except (OSError, ValueError):
        return False
    return st.get("pid") == proc.pid and bool((st.get("position") or {}).get("exchange_orders"))


def _wait(what, seconds: float = 20.0) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        time.sleep(0.05)
    return False


def _held(folder: Path) -> int:
    return sum(q for _, q, _ in json.loads((folder / "book.json").read_text())[1])


@pytest.mark.parametrize("signals", [[signal.SIGINT], [signal.SIGINT, signal.SIGTERM] * 5000],
                         ids=["Stop", "again and again until it is gone"])
def test_as_a_process_a_stop_sells_once_and_exits_0(program, signals):
    folder, start = program
    proc = start()
    assert _wait(lambda: _holding(folder, proc)), (folder / "out.txt").read_text()
    for s in signals:             # the last ones arrive while Python itself is closing down
        if proc.poll() is not None:
            break
        proc.send_signal(s)
        time.sleep(0.002)
    assert proc.wait(20) == 0, (folder / "out.txt").read_text()
    book, deals = json.loads((folder / "book.json").read_text())
    assert [q for _, q, _ in deals] == [130, -130] and not [o for o in book if o["status"] not in ("complete", "cancelled")]
    assert "STOPPED" in (folder / "algo_trades.csv").read_text()


def test_as_a_process_the_server_going_down_leaves_the_trade_under_its_stop(program):
    """Selling means taking the stop off the exchange first, and the network may be gone before the sale is answered."""
    folder, start = program
    proc = start()
    assert _wait(lambda: _holding(folder, proc)), (folder / "out.txt").read_text()
    proc.send_signal(signal.SIGTERM)
    assert proc.wait(20) == 3, (folder / "out.txt").read_text()
    book, _ = json.loads((folder / "book.json").read_text())
    assert _held(folder) == 130 and [o["status"] for o in book] == ["complete", "trigger pending"]
    said = next(line for line in (folder / "out.txt").read_text().splitlines() if "SERVER STOPPING with" in line)
    assert notify.classify({"message": said, "source": "program"}) == ("unprotected", "critical")
    again = start()
    assert _wait(lambda: _holding(folder, again)), (folder / "out.txt").read_text()
    again.send_signal(signal.SIGINT)
    assert again.wait(20) == 0 and _held(folder) == 0
    assert (folder / "algo_trades.csv").read_text().count("SIMCE") == 1


def test_as_a_process_killed_between_the_buy_and_its_reply_it_does_not_buy_again(program):
    folder, start = program
    assert start(SIM_KILL="BUY").wait(20) == -signal.SIGKILL and _held(folder) == 130
    proc = start()
    assert _wait(lambda: _holding(folder, proc)), (folder / "out.txt").read_text()
    time.sleep(0.5)
    assert _held(folder) == 130 and "looking for it" in (folder / "out.txt").read_text()
    proc.send_signal(signal.SIGINT)
    assert proc.wait(20) == 0 and _held(folder) == 0
