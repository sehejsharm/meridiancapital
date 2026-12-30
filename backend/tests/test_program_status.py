"""A standalone program's status file feeds the deck's boxes.

The operator's program already rewrites a JSON status file beside itself every
few seconds. The deck drew every box from the built-in engine's snapshot only,
so while the program traded the equity, day P&L, index strip, card position and
rate budget all read "—". The follower now turns that file into the same
snapshot, and the live feed sends the running program's snapshot.
"""

from __future__ import annotations

import asyncio
import copy
import json
import os
import time
from datetime import timedelta
from types import SimpleNamespace

import pytest

from app import program_output, program_status
from app.program_status import live_snapshot_key, program_snapshot, read_status
from engine.clock import now_ist
from shared.db import snapshot_key

from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fixture)

# What the operator's script writes (write_status), flat and in a position.
FLAT = {
    "ts": "2026-09-29T10:18:23", "pid": 4242, "version": "og-real",
    "state": "RUNNING", "mode": "LIVE", "phase": "SCANNING", "market_open": True,
    "equity": 51234.5, "cash": 50000.0, "day_pnl": 1234.5, "pnl_source": "angel",
    "peak_equity": 52000.0, "drawdown_pct": -1.47,
    "realised_today": 0.0, "realised_week": -3000.0,
    "trades_today": 0, "max_trades": 1, "consec_losses": 1,
    "halted": False, "week_halted": False, "locked_profit": False,
    "spot": 22582.2, "channel_high": 22806.0, "channel_low": 22573.0, "signal": "",
    "position": None,
    "guards": {"daily_kill": 12000.0, "weekly_kill": 25000.0, "dd_halt_pct": 45,
               "streak_halt": 4, "per_trade_risk": 9000.0, "capital_floor": 0.0},
    "api": {"calls": {"ltp": 30, "candle": 8, "rms": 3}, "waited_sec": 1.5,
            "throttles": 2, "rejected": 4, "per_min": 8},
}
IN_TRADE = {
    **FLAT, "phase": "IN POSITION", "signal": "P", "spot": 22540.0,
    "position": {"right": "PE", "strike": 22600, "lots": 2, "qty": 130, "entry": 150.0,
                 "peak_pct": 12.5, "live_premium": 165.0,
                 "exchange_orders": {"sl": {"oid": "1", "qty": 130, "trig": 82.5, "px": 82.45,
                                            "status": "trigger pending"}},
                 "exchange_target": None},
}

# Every field the dashboard's Snapshot type reads, by section.
SHAPE = {
    "engine": {"version", "mode", "phase", "pid", "uptime_sec", "banner", "build"},
    "market": {"open", "session_date", "entry_window"},
    "account": {"equity", "start_equity", "peak_equity", "week_start_equity", "day_pl",
                "day_pl_pct", "realised_today", "realised_week", "drawdown_pct", "currency"},
    "signal": {"spot", "channel_high", "channel_low", "lookback", "view", "state", "room_up",
               "room_down", "bar_close", "bar_age_sec", "bars_loaded", "divergence_pts",
               "divergence_limit", "next_strike"},
    "guards": {"halted", "week_halted", "locked_profit", "trades_today", "max_trades_day",
               "consec_losses", "consec_loss_halt", "daily_loss_used", "daily_loss_limit",
               "weekly_loss_used", "weekly_loss_limit", "profit_lock_progress",
               "profit_lock_target", "drawdown_stop", "min_capital", "capital_ok",
               "deploy_fraction", "per_trade_equity_cap", "per_trade_risk_rs", "max_lots"},
    "health": {"clock_drift_sec", "broker_connected", "broker_client_id", "api",
               "contracts_loaded", "telemetry_dropped", "last_error"},
}
POSITION = {"tsym", "side", "strike", "expiry", "view", "lots", "qty", "entry_premium",
            "live_premium", "gain_pct", "peak_pct", "unrealised", "notional", "stop_price",
            "stop_pct", "stop_state", "target_pts", "index_move_pts", "spot_entry",
            "opened_ts", "hold_min"}


def test_a_flat_status_fills_every_box_the_deck_draws():
    snap = program_snapshot(FLAT, name="og", mode="live", pid=4242, uptime_sec=90)
    for section, keys in SHAPE.items():
        assert keys <= set(snap[section]), f"{section} is missing {keys - set(snap[section])}"
    assert snap["engine"]["pid"] == 4242 and snap["engine"]["mode"] == "live"
    assert snap["engine"]["phase"] == "SCANNING"
    assert snap["account"]["equity"] == 51234.5
    assert snap["account"]["day_pl"] == 1234.5
    assert snap["account"]["start_equity"] == 50000.0
    sig = snap["signal"]
    assert sig["state"] == "inside"
    assert sig["room_up"] == pytest.approx(223.8) and sig["room_down"] == pytest.approx(9.2)
    assert snap["position"] is None
    assert snap["guards"]["consec_loss_halt"] == 4 and snap["guards"]["weekly_loss_used"] == 3000.0
    api = snap["health"]["api"]
    assert api["total_calls"] == 41 and api["rejected"] == 4
    assert {e["endpoint"] for e in api["endpoints"]} == {"ltp", "candle", "rms"}
    json.dumps(snap)  # it is stored and sent as JSON


def test_an_open_position_shows_on_the_card():
    snap = program_snapshot(IN_TRADE, name="og", mode="live", pid=4242)
    pos = snap["position"]
    assert POSITION <= set(pos)
    assert pos["side"] == "PE" and pos["strike"] == 22600 and pos["qty"] == 130
    assert pos["entry_premium"] == 150.0 and pos["live_premium"] == 165.0
    assert pos["unrealised"] == pytest.approx(1950.0)
    assert pos["gain_pct"] == pytest.approx(10.0)
    assert pos["stop_price"] == 82.5 and pos["stop_pct"] == pytest.approx(45.0)
    assert isinstance(pos["opened_ts"], str) and "T" in pos["opened_ts"]
    assert snap["signal"]["state"] == "break_down"


@pytest.mark.parametrize("orders,mode,resting", [
    ({"sl": {"oid": "1", "trig": 82.5, "status": "trigger pending"}}, "live", True),
    ({"sl": {"trig": 82.5}}, "live", True),                                          # earlier programs: no status
    ({"sl": {"oid": "1", "trig": 82.5, "status": "rejected"}}, "live", False),
    ({"sl": {"oid": "1", "trig": 82.5, "status": "cancelled"}}, "live", False),
    ({"sl": None}, "live", False),
    ({}, "live", False),
    (None, "live", None),                                                            # it does not say
    ({}, "paper", None),                                                             # nothing is ever sent there
])
def test_the_card_says_resting_at_angel_only_when_the_order_is(orders, mode, resting):
    """The label said "resting at Angel" for any stop with a price: after a refused stop order too."""
    raw = {**IN_TRADE, "position": {**IN_TRADE["position"], "stop_price": 82.5, "exchange_orders": orders}}
    pos = program_snapshot(raw, name="og", mode=mode, pid=1)["position"]
    assert pos["exchange_stop"] is resting
    assert pos["stop_state"] == ("resting at Angel" if resting else "held by the program")


def test_a_trailing_exit_has_no_target_on_the_card():
    v7 = {**IN_TRADE, "position": {**IN_TRADE["position"], "target_pts": None, "trail_pct": 20}}
    pos = program_snapshot(v7, name="og", mode="live", pid=1)["position"]
    assert pos["target_pts"] is None and pos["trail_pct"] == 20
    # earlier programs keep their fixed target
    old = {**IN_TRADE, "position": {**IN_TRADE["position"], "target_pts": 90}}
    pos = program_snapshot(old, name="og", mode="live", pid=1)["position"]
    assert pos["target_pts"] == 90 and pos["trail_pct"] is None


def test_angels_money_figures_reach_the_deck():
    v8 = {**FLAT, "equity": 46910.77, "day_pnl": 1619.56, "money": {
        "balance": 46910.77, "opening_balance": 45291.21, "day_gross": 1693.25, "realised_gross": 1693.25,
        "charges": 73.69, "charges_estimated": False, "equity": 46910.77, "day_net": 1619.56,
        "source": "Angel trading balance", "rms": {"net": "46910.77", "availablecash": "45291.21"}}}
    snap = program_snapshot(v8, name="og", mode="live", pid=1)
    m = snap["account"]["money"]
    assert m["balance"] == 46910.77 and m["opening_balance"] == 45291.21 and m["charges"] == 73.69
    assert m["opening_balance"] + m["realised_gross"] - m["charges"] == pytest.approx(m["balance"], abs=0.005)
    assert snap["account"]["equity"] == 46910.77 and snap["account"]["day_pl"] == 1619.56
    assert m["rms"] == {"net": 46910.77, "availablecash": 45291.21}
    assert program_snapshot(FLAT, name="og", mode="live", pid=1)["account"]["money"] is None


def test_funds_angel_has_not_settled_reach_the_card_and_add_up():
    """19 Oct 2026: available cash Rs 3,950.56, trading balance Rs 51,798.56. The
    card shows the difference as its own line, so it adds up to the app's figure."""
    v8 = {**FLAT, "equity": 51798.56, "day_pnl": 0.0, "money": {
        "balance": 51798.56, "opening_balance": 3950.56, "added": 47848.00, "day_gross": 0.0,
        "realised_gross": 0.0, "charges": 0.0, "charges_estimated": False, "equity": 51798.56, "day_net": 0.0,
        "source": "Angel trading balance", "rms": {"net": "51798.56", "availablecash": "3950.56"}}}
    m = program_snapshot(v8, name="og", mode="live", pid=1)["account"]["money"]
    assert m["added"] == 47848.00
    assert m["opening_balance"] + m["added"] + m["realised_gross"] - m["charges"] == pytest.approx(m["balance"], abs=0.005)


def test_the_price_feed_reaches_the_rate_card():
    v6 = {**FLAT, "feed": {"source": "stream", "stream_bars": 212, "candle_reads": 3, "fallbacks": 1,
                           "checks": 40, "check_refused": 6, "check_max_diff": 0.35, "refused": 2,
                           "last_refusal": "AB1004 Access denied because of exceeding access rate",
                           "stream": {"connected": True, "verified": True, "disabled": None,
                                      "tick_age_sec": 0.8, "connects": 2, "last_error": None}}}
    feed = program_snapshot(v6, name="og", mode="live", pid=1)["health"]["api"]["feed"]
    assert feed["source"] == "stream" and feed["stream_verified"] and feed["reconnects"] == 1
    assert feed["stream_minutes"] == 212 and feed["check_refused"] == 6 and feed["refused"] == 2
    assert feed["last_refusal"].startswith("AB1004")
    off = {**FLAT, "feed": {"source": "candles", "stream": {"disabled": "could not connect 8 times running"}}}
    feed = program_snapshot(off, name="og", mode="live", pid=1)["health"]["api"]["feed"]
    assert feed["source"] == "candles" and feed["stream_off_reason"].startswith("could not connect")
    # a v5 program writes no feed: nothing to show, nothing broken
    assert program_snapshot(FLAT, name="og", mode="live", pid=1)["health"]["api"]["feed"] is None
    junk = {**FLAT, "feed": {"source": 7, "stream": "x", "stream_bars": "lots"}}
    feed = program_snapshot(junk, name="og", mode="live", pid=1)["health"]["api"]["feed"]
    assert feed["source"] == "candles" and feed["stream_minutes"] == 0
    json.dumps(feed)


def test_junk_in_the_status_never_breaks_the_snapshot():
    junk = {"ts": "2026-09-29T10:00:00", "equity": "n/a", "spot": None, "phase": "WHATEVER",
            "position": {"right": "CE", "entry": 0, "live_premium": None}, "api": "nope"}
    snap = program_snapshot(junk, name="x", mode="paper", pid=None)
    assert snap["engine"]["phase"] == "SCANNING"
    assert snap["account"]["equity"] == 0.0
    assert snap["signal"]["state"] == "unknown"
    assert snap["position"]["unrealised"] is None and snap["position"]["gain_pct"] is None
    assert snap["health"]["api"] is None
    json.dumps(snap)


# ── a value that is not what the format says ─────────────────────────────────
WRONG = [None, "garbage", 7, 0, -5, float("nan"), float("inf"), 1e308, 10 ** 400, [1], [[1]], {"a": 1}, {}, "", "x" * 5000, True,
         "2026-12-22T10:00:00", "2026-12-22T10:00:00+05:30", "9999-12-31T23:59:59+05:30", "10:15:00"]
FULL = {**IN_TRADE,
        "entry_window": {"start": "09:30", "cutoff": "14:00", "force_close": "15:15"},
        "position": {**IN_TRADE["position"], "expiry": "2026-10-06", "tsym": "N", "opened_ts": "2026-09-29T10:00:00", "spot": 22560.0},
        "money": {"balance": 51234.5, "equity": 51234.5, "rms": {"net": 1.0}},
        "feed": {"source": "stream", "stream": {"connected": True, "connects": 1}, "stream_bars": 5},
        "api": {"calls": {"ltp": 30}, "caps": {"ltp": 10}, "recent": {"ltp": 5}, "throttled": {"ltp": 1},
                "cooling_off": ["ltp"], "window_sec": 60}}


def _paths(value, at=()):
    for key, inner in value.items():
        yield (*at, key)
        if isinstance(inner, dict):
            yield from _paths(inner, (*at, key))


def test_one_wrong_value_costs_only_itself():
    """One odd request counter took the whole deck with it, the open position included."""
    for path in _paths(FULL):
        for wrong in WRONG:
            raw = copy.deepcopy(FULL)
            at = raw
            for key in path[:-1]:
                at = at[key]
            at[path[-1]] = wrong
            snap = program_snapshot(raw, name="og", mode="live", pid=4242)
            what = f"{'.'.join(path)} = {str(wrong)[:30]}"
            assert len(json.dumps(snap, allow_nan=False)) < 6000, what        # what a browser can read, and no more
            if path[0] != "equity":
                assert snap["account"]["equity"] == 51234.5, what
            if path[0] != "position":
                assert (snap["position"]["strike"], snap["position"]["qty"]) == (22600, 130), what
            if path[0] == "position" and wrong and len(path) == 1:
                assert snap["position"] is not None, f"{what}: something is held, and it is not shown as flat"


def test_a_flat_program_may_say_so_in_words():
    for flat in (None, "", "none", " None ", "null", "flat", 0, False, [], {}):
        snap = program_snapshot({**FLAT, "position": flat}, name="og", mode="live", pid=1)
        assert (snap["position"] is None) == (not isinstance(flat, dict)), flat


def test_times_with_and_without_a_zone_go_together():
    """The status said 10:18 with its zone and the trade 10:00 without one: nothing of either was shown."""
    for ts, opened in (("2026-09-29T10:18:23+05:30", "2026-09-29T10:00:23"), ("2026-09-29T10:18:23", "2026-09-29T10:00:23+05:30"),
                       ("2026-09-29T04:48:23Z", "2026-09-29T04:30:23+00:00")):
        raw = {**FULL, "ts": ts, "position": {**FULL["position"], "opened_ts": opened}}
        snap = program_snapshot(raw, name="og", mode="live", pid=1)
        assert (snap["ts"], snap["market"]["session_date"]) == ("2026-09-29T10:18:23", "2026-09-29")
        assert (snap["position"]["opened_ts"], snap["position"]["hold_min"]) == ("2026-09-29T10:00:23", 18.0)
        assert snap["position"]["greeks"]["dte"] == 7


@pytest.fixture
def desk(tmp_db, tmp_path):
    """publish(status) as the running program would have it, and what the books took from it."""
    tmp_db.upsert_algo("og", "OG")
    sup = SimpleNamespace(program_path=tmp_path / "og.py", outfile=tmp_path / "out", is_program=lambda _pid: True,
                          state=SimpleNamespace(pid=77, mode="live", started_ts=time.time(), running=True))
    out = program_output.ProgramOutput(tmp_db, SimpleNamespace(all=lambda: {"og": sup}, get=lambda _a: sup))

    def publish(**fields):
        (tmp_path / "og_status.json").write_text(json.dumps({"pid": 77, "state": "RUNNING", "equity": 51234.5, **fields}))
        out._sampled.clear()                     # the next minute
        return out.publish_status("og", sup)

    def samples():
        with tmp_db.conn() as c:
            return [tuple(r) for r in c.execute("SELECT session_date, equity FROM equity_samples ORDER BY id")]

    return SimpleNamespace(db=tmp_db, publish=publish, samples=samples, out=out, sup=sup, folder=tmp_path,
                           shown=lambda: tmp_db.kv_get(snapshot_key("og"))["account"]["equity"])


def _at(seconds):
    return (now_ist() + timedelta(seconds=seconds)).isoformat(timespec="milliseconds")


@pytest.mark.parametrize("wrong", [float("nan"), float("inf"), "n/a", None, 1e308])
def test_an_account_value_that_is_no_number_is_never_booked_as_nothing(desk, wrong):
    """It went down as Rs 0.00, and the day's last value is what the partners' NAV is worked out from."""
    from app.fund import nav

    today = now_ist().date().isoformat()
    assert desk.publish(ts=_at(-9))
    desk.publish(ts=_at(-6), equity=wrong, money={"balance": 51234.5, "equity": 51300.0})
    assert desk.samples() == [(today, 51234.5)] and desk.shown() == 51300.0, "Angel's own, in the same status"
    desk.publish(ts=_at(-3), equity=wrong)
    assert desk.samples() == [(today, 51234.5)] and desk.shown() == 51300.0, "no figure at all: the last one stays"
    assert float(nav.closing_equity(desk.db, "og")[today]) == 51234.5
    assert desk.publish(ts=_at(0), equity=51400.0) and desk.shown() == 51400.0


def test_a_balance_is_stored_with_what_the_open_trade_adds_to_it(desk):
    """The partners' unrealised profit is that of the balance it is in (fund/nav.open_profit)."""
    from app.fund import nav

    today = now_ist().date().isoformat()
    assert desk.publish(ts=_at(-6), position=FULL["position"])
    adds = desk.db.kv_get(snapshot_key("og"))["position"]["unrealised"]
    assert adds and float(nav.open_profit(desk.db, "og", today, today)) == adds
    assert desk.publish(ts=_at(-3), position=None)
    assert nav.open_profit(desk.db, "og", today, today) == 0, "sold: nothing is open"


@pytest.mark.parametrize("wrong", ["garbage", "10:15:00", "22-12-2026 10:15:00", "9999-12-31T23:59:59", 7, None, "", "2026-12-22", "20261222"])
def test_a_time_that_cannot_be_true_gives_the_books_no_such_day(desk, wrong):
    """The day stayed in the account's record for good, and the fund overview or the replay failed from then on."""
    today = now_ist().date().isoformat()
    assert desk.publish(ts=_at(-9)) and desk.publish(ts=wrong, equity=51000.0)
    assert {day for day, _ in desk.samples()} == {today} and desk.shown() == 51000.0
    assert desk.publish(ts=wrong, equity=51111.25) and desk.shown() == 51111.25, "it goes on being shown"
    assert not desk.out.publish_status("og", desk.sup), "and once per status"
    assert desk.publish(ts=_at(0)) and desk.shown() == 51234.5


def test_a_status_that_cannot_be_shown_is_reported_once(desk, monkeypatch):
    def broken(*_a, **_k):
        raise RuntimeError("no such thing")

    with monkeypatch.context() as m:
        m.setattr(program_output, "program_snapshot", broken)
        for n in range(5):
            assert desk.publish(ts=_at(n - 9)) is False
    said = [e["message"] for e in desk.db.events(20) if "status file" in e["message"]]
    assert said == ["could not read og's status file: no such thing"]
    assert desk.publish(ts=_at(0))


def test_something_too_large_to_be_a_status_is_not_read(desk, monkeypatch):
    """It would be read every second."""
    monkeypatch.setattr(program_status, "MAX_BYTES", 500)
    assert desk.publish(ts=_at(-3)) and not desk.publish(ts=_at(0), version="x" * 600)


def test_a_chain_with_a_time_that_cannot_be_true_does_not_stop_later_ones(desk):
    """Kept, no later chain was ever newer: the option chain stood still for good."""
    from engine.market_feed import K_CHAIN

    def chain(ts):
        (desk.folder / program_output.CHAIN_FILE).write_text(json.dumps({"ts": ts, "rows": [{"strike": 22600}]}))
        return desk.out.publish_chain("og", desk.sup)

    first, later = _at(-60)[:19], _at(-1)[:19]
    assert chain(first) and not chain("9999-12-31T23:59:59") and not chain("garbage") and not chain(first)
    assert chain(later) and desk.db.kv_get(K_CHAIN)["ts"] == later
    desk.db.kv_set(K_CHAIN, {"ts": "9999-12-31T23:59:59", "rows": [1]})          # one kept before this rule
    assert chain(first) and desk.db.kv_get(K_CHAIN)["ts"] == first


def test_a_status_file_from_an_earlier_run_is_ignored(tmp_path):
    (tmp_path / "gk50k_status.json").write_text(json.dumps({**FLAT, "pid": 1111}))
    assert read_status(tmp_path, pid=2222) is None
    assert read_status(tmp_path, pid=1111)["equity"] == 51234.5


def test_the_newest_status_file_wins(tmp_path):
    old, new = tmp_path / "gk50k_paper_status.json", tmp_path / "gk50k_status.json"
    old.write_text(json.dumps({**FLAT, "equity": 1.0}))
    new.write_text(json.dumps({**FLAT, "equity": 2.0}))
    os.utime(old, (1, 1))
    assert read_status(tmp_path, pid=None)["equity"] == 2.0


STATUS_PROGRAM = '''#!/usr/bin/env python3
import argparse, json, os, time
HERE = os.path.dirname(os.path.abspath(__file__))
STATUS = %r

def trade(dry_run=True):
    n = 0
    try:
        while True:
            n += 1
            s = dict(STATUS, pid=os.getpid(), ts="2026-09-29T10:18:%%02d" %% (n %% 60))
            tmp = os.path.join(HERE, "gk50k_status.json.tmp")
            open(tmp, "w").write(json.dumps(s))
            os.replace(tmp, os.path.join(HERE, "gk50k_status.json"))
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    trade(dry_run=not a.live)
''' % (FLAT,)


def test_a_running_program_feeds_the_desk(fleet, tmp_db):  # noqa: F811
    from app.hub import Hub
    from app.program_output import ProgramOutput

    register(tmp_db, "og", STATUS_PROGRAM, mode="live")
    assert fleet.start("og")["ok"] is True
    pid = fleet.get("og").state.pid
    follower = ProgramOutput(tmp_db, fleet)

    def published():
        follower.pump()
        return tmp_db.kv_get(snapshot_key("og"), None) is not None

    assert wait_for(published), "the program's status never reached the desk"
    snap = tmp_db.kv_get(snapshot_key("og"), None)
    assert snap["engine"]["pid"] == pid, "the card matches its snapshot by pid"
    assert snap["account"]["equity"] == 51234.5
    assert snap["engine"]["mode"] == "live"

    # With only the program running, the desk's live snapshot is the program's.
    assert live_snapshot_key(tmp_db, fleet) == snapshot_key("og")
    assert tmp_db.equity_curve(algo_id="og"), "the equity curve gets its first point"

    class Sock:
        def __init__(self):
            self.sent = []

        async def send_text(self, text):
            self.sent.append(json.loads(text))

    hub = Hub(tmp_db, status_provider=lambda: {}, snapshot_key=lambda: live_snapshot_key(tmp_db, fleet))
    ws = Sock()
    asyncio.run(hub.connect(ws))
    assert ws.sent[0]["data"]["snapshot"]["engine"]["pid"] == pid

    fleet.stop("og", force=True)
    # Nothing running: the desk keeps the last recorded snapshot, labelled as such.
    assert live_snapshot_key(tmp_db, fleet) == snapshot_key("og")


def test_after_an_api_restart_the_desk_keeps_following_the_program(fleet, tmp_db):  # noqa: F811
    """The API restarting mid-session (an update) re-adopts the running program.
    It used to forget where the program lives, so the deck froze until the next
    day while the program went on trading."""
    from app import programs
    from app.program_output import ProgramOutput
    from app.supervisor import Supervisor

    register(tmp_db, "og", STATUS_PROGRAM, mode="live")
    assert fleet.start("og")["ok"] is True
    pid = fleet.get("og").state.pid

    restarted = Supervisor(tmp_db, algo_id="og")   # what a fresh API process builds
    assert restarted.state.running and restarted.state.pid == pid, "the program is re-adopted"
    assert restarted.program_path == programs.program_path("og"), "and its folder is known again"

    class OneSup:
        def __init__(self, sup):
            self.sup = sup

        def all(self):
            return {"og": self.sup}

        def get(self, algo_id):
            return self.sup

    follower = ProgramOutput(tmp_db, OneSup(restarted))
    tmp_db.kv_set(snapshot_key("og"), None)

    def published():
        follower.pump()
        snap = tmp_db.kv_get(snapshot_key("og"), None)
        return bool(snap) and snap["engine"]["pid"] == pid

    assert wait_for(published), "the deck is fed from the adopted program's status file"


def test_a_sale_on_the_way_out_moves_the_last_figures_past_it(tmp_db, tmp_path, monkeypatch):
    """21 Oct 2026: Stop while holding sold PE 22950 at 208.15 and the program
    exited. Its last status was written before the sale: equity Rs 55,632.79 at
    Angel's mark and "in a position". The deck kept both."""
    from app import ledger
    from app.program_output import ProgramOutput

    monkeypatch.setattr(ledger, "PROGRAM_DIR", tmp_path)
    raw = {
        "ts": "2026-10-21T11:37:05", "pid": 4242, "state": "RUNNING", "phase": "IN POSITION",
        "equity": 55632.79, "day_pnl": 2298.19, "peak_equity": 55900.0, "realised_today": 0.0,
        "realised_week": 1542.52,
        "position": {"tsym": "NIFTY27OCT2622950PE", "right": "PE", "strike": 22950, "qty": 65, "lots": 1,
                     "entry": 180.40, "live_premium": 208.60, "ts": "2026-10-21T11:20:03"},
        "money": {"balance": 41644.31, "opening_balance": 53334.60, "added": 0.0, "day_gross": 2327.0,
                  "realised_gross": 0.0, "charges": 28.81, "charges_estimated": True,
                  "equity": 55632.79, "day_net": 2298.19},
    }
    tmp_db.kv_set(snapshot_key("og"), program_snapshot(raw, name="og", mode="live", pid=4242))
    tmp_db.add_trade({
        "entry_ts": "2026-10-21 11:20", "exit_ts": "2026-10-21 11:37", "session_date": "2026-10-21",
        "mode": "live", "side": "PE", "strike": 22950, "lots": 1, "qty": 65, "entry_prem": 180.40,
        "exit_prem": 208.15, "gross": 1803.75, "charges": 71.57, "net": 1732.18, "reason": "STOPPED",
        "equity": 55066.78, "algo_id": "og",
    })
    (tmp_path / "og").mkdir()
    (tmp_path / "og" / "gk50k_money.jsonl").write_text(json.dumps({
        "entry_ts": "2026-10-21T11:20", "realised_gross_today": 1803.75, "charges": 71.57,
        "charges_source": "Angel trading balance", "balance_after": 55066.78, "mode": "live"}) + "\n")

    follower = ProgramOutput(tmp_db, fleet=None)
    assert follower.settle_record("og") is True
    snap = tmp_db.kv_get(snapshot_key("og"), None)
    acct = snap["account"]
    assert snap["position"] is None, "it was sold: the card must not say it is held"
    assert acct["equity"] == 55066.78 and acct["day_pl"] == 1732.18
    assert acct["day_pl_pct"] == round(100 * 1732.18 / 53334.60, 2)
    assert acct["realised_today"] == 1803.75
    m = acct["money"]
    assert (m["balance"], m["realised_gross"], m["charges"], m["charges_estimated"]) == (55066.78, 1803.75, 71.57, False)
    assert round(m["opening_balance"] + m["realised_gross"] - m["charges"], 2) == m["balance"], "the card adds up"
    assert snap["ts"] == "2026-10-21T11:37:00"
    assert tmp_db.equity_curve(algo_id="og")[-1]["equity"] == 55066.78, "the day's last point follows"
    assert follower.settle_record("og") is False, "once"


def test_an_open_position_carries_live_greeks_from_its_own_premium():
    """The card showed only "Contract price" while a trade was open; the Greeks
    lived in the option-chain card. They now ride with the position, solved
    from the premium the program reads (no Angel request)."""
    raw = {**IN_TRADE, "ts": "2026-11-06T12:30:00", "spot": 24520.0,
           "position": {**IN_TRADE["position"], "right": "CE", "strike": 24500, "expiry": "2026-11-10",
                        "entry": 150.0, "live_premium": 172.0, "qty": 65, "lots": 1}}
    pos = program_snapshot(raw, name="og", mode="live", pid=4242)["position"]
    g = pos["greeks"]
    assert g is not None and 0.5 < g["delta"] < 0.75, "an in-the-money call"
    assert 5 < g["iv"] < 60
    assert g["theta"] < 0 and g["theta_position"] < 0, "time decay costs the holder"
    assert g["dte"] == 4
    assert pos["unrealised"] == round((172.0 - 150.0) * 65, 2)


def test_greeks_are_absent_rather_than_wrong_without_a_premium():
    raw = {**IN_TRADE, "position": {**IN_TRADE["position"], "live_premium": None}}
    assert program_snapshot(raw, name="og", mode="live", pid=1)["position"]["greeks"] is None


def test_the_fast_round_publishes_only_the_status_and_on_a_fresh_figure(fleet, tmp_db):  # noqa: F811
    """The deck's figures are checked every STATUS_POLL_SECONDS (0.02 s), not every 2 s with the journal:
    a figure used to sit up to 2 s on the VM before the deck saw it. The feed asks SQLite every
    CHECK_SECONDS whether anything was committed, and reads only then."""
    from app import hub, program_output
    from app.program_output import ProgramOutput

    assert program_output.STATUS_POLL_SECONDS <= 0.02
    assert hub.CHECK_SECONDS <= 0.02
    assert hub.HEARTBEAT_SECONDS >= 1.0, "the heartbeat does not speed up with the checks"

    register(tmp_db, "og", STATUS_PROGRAM, mode="live")
    assert fleet.start("og")["ok"] is True
    follower = ProgramOutput(tmp_db, fleet)
    try:
        assert wait_for(lambda: follower.publish_statuses() == 1), "a fresh status is published"
        assert tmp_db.kv_get(snapshot_key("og"), None)["account"]["equity"] == 51234.5
        assert follower._offsets == {}, "the fast round leaves the output and trades to pump()"
        assert "og" in follower._watched, "and its status file is watched from now on"
        # The program rewrites its file every 0.1 s: the watch notices without reading it.
        assert wait_for(follower.status_files_changed, timeout=5.0)
    finally:
        fleet.stop("og", force=True)
    follower.publish_statuses()
    assert follower._watched == {}, "a stopped program's file is no longer watched"


class _Sup:
    """A running program as the follower sees it, writing into a folder of the test's own."""

    def __init__(self, folder):
        from types import SimpleNamespace

        self.program_path = folder / "program.py"
        self.outfile = folder.parent / "program.out"
        self.state = SimpleNamespace(running=True, pid=4242, mode="live", started_ts=None, adopted=False)

    def is_program(self, pid=None):
        return True


def test_a_status_file_is_read_only_when_it_changes(tmp_db, tmp_path, monkeypatch):
    from app import program_output
    from app.program_output import ProgramOutput

    folder = tmp_path / "og"
    folder.mkdir()

    def write(ts, equity):          # the way a program writes it: a whole new file put in place
        tmp = folder / "gk50k_status.json.tmp"
        tmp.write_text(json.dumps(dict(FLAT, ts=ts, equity=equity)))
        os.replace(tmp, folder / "gk50k_status.json")

    reads = []
    real = program_output.read_status
    monkeypatch.setattr(program_output, "read_status", lambda *a: reads.append(1) or real(*a))

    class Fleet:
        def all(self):
            return {"og": sup}

    sup = _Sup(folder)
    follower = ProgramOutput(tmp_db, Fleet())
    write("2026-12-20T10:00:00", 50000.0)
    assert follower.status_files_changed() is False, "nothing is watched before the first read"
    assert follower.publish_statuses() == 1
    assert len(reads) == 1
    for _ in range(50):
        assert follower.status_files_changed() is False, "an unchanged file is not read again"
    assert len(reads) == 1

    write("2026-12-20T10:00:01", 50100.0)
    assert follower.status_files_changed() is True
    assert follower.publish_statuses() == 1
    assert tmp_db.kv_get(snapshot_key("og"), None)["account"]["equity"] == 50100.0
    assert follower.status_files_changed() is False

    (folder / "gk50k_status.json").unlink()
    assert follower.status_files_changed() is True, "a file that went away is looked into once"
    follower.publish_statuses()
    assert follower._watched == {} and follower.status_files_changed() is False, "and then left alone"
