"""OMS prototype: replaying recorded days through the paper gateway (oms/replay.py).

The recording is the real one-minute closes of fixtures/exit_paths.json, stored the
way the control plane stores them (chain_minutes, or the after-close candle file).
The plan is a toy (buy one minute after the fixture's entry, sell at 15:00); it is
not the owner's program and says nothing about any strategy.
"""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timedelta

import pytest

from oms.recorded import CANDLES, CHAIN, RecordedMinutes
from oms.replay import Intent, main, plan_from_json, replay_day
from tests.oms_support import MADE_UP, TRADES, at, req, symbol, write_recording
from oms.model import Side


def _plus(hhmm: str, minutes: int) -> str:
    return (datetime.strptime(hhmm, "%H:%M") + timedelta(minutes=minutes)).strftime("%H:%M")


def toy_plan(day: str) -> list[Intent]:
    t = TRADES[day]
    # the first recorded minute is entry_time + 1, known once it is over: enter just after
    return [Intent(f"{_plus(t['entry_time'], 2)}:10", req("in", day=day)),
            Intent("15:00:10", req("out", side=Side.SELL, reduce_only=True, day=day))]


@pytest.fixture(scope="module")
def recorded_db(tmp_path_factory):
    path = tmp_path_factory.mktemp("rec") / "meridian.db"
    write_recording(path)
    return path


@pytest.mark.parametrize("day", sorted(TRADES))
def test_every_fill_is_a_recorded_price_of_a_later_minute(recorded_db, tmp_path, day):
    market = RecordedMinutes.from_control_plane(recorded_db, day)
    res = replay_day(market, toy_plan(day), MADE_UP, tmp_path / "oms.db")
    px = dict(TRADES[day]["bars"])
    fill_minute = _plus(TRADES[day]["entry_time"], 3)
    fills = res["fills"]
    assert [f["side"] for f in fills] == ["BUY", "SELL"]
    assert fills[0]["price"] == px[fill_minute] and fills[0]["ts"] == at(f"{fill_minute}:59", day)
    assert fills[1]["price"] == px["15:01"] and fills[1]["ts"] == at("15:01:59", day)
    assert res["positions"] == {"PAPER-A": {symbol(day): 0}}
    assert res["day_pnl"] == pytest.approx((fills[1]["price"] - fills[0]["price"]) * 14)
    assert res["sources"] == {symbol(day): CHAIN}


def test_a_replay_is_deterministic(recorded_db, tmp_path):
    day = "2021-12-13"
    a = replay_day(RecordedMinutes.from_control_plane(recorded_db, day), toy_plan(day), MADE_UP, tmp_path / "a.db")
    b = replay_day(RecordedMinutes.from_control_plane(recorded_db, day), toy_plan(day), MADE_UP, tmp_path / "b.db")
    assert a == b


def test_replaying_the_fall_trips_the_loss_lock_and_still_lets_the_exit_out(recorded_db, tmp_path):
    day = "2021-06-09"
    plan = [Intent("11:58:10", req("in", day=day)),
            Intent("13:20:10", req("again", day=day)),
            Intent("13:30:10", req("out", side=Side.SELL, reduce_only=True, day=day))]
    res = replay_day(RecordedMinutes.from_control_plane(recorded_db, day), plan, MADE_UP, tmp_path / "oms.db")
    states = {o["client_order_id"]: (o["state"], o["reason"]) for o in res["orders"]}
    assert states["in"][0] == "FILLED"
    assert states["again"][0] == "RISK_REJECTED" and "DAILY_LOSS_LOCK" in states["again"][1]
    assert states["out"][0] == "FILLED"
    assert res["switches"]["loss_locked"] is True
    assert res["positions"] == {"PAPER-A": {symbol(day): 0}}


def test_candle_file_beside_the_database_wins_over_the_chain(recorded_db, tmp_path):
    import shutil

    db = tmp_path / "meridian.db"
    shutil.copy(recorded_db, db)
    day = "2021-05-24"
    folder = tmp_path / "research"
    folder.mkdir()
    # only the close (index 4) is ever read; the other fields are left empty rather than invented
    bars = [[h, None, None, None, p] for h, p in TRADES[day]["bars"]]
    with gzip.open(folder / f"candles-{day}.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"day": day, "index": [], "contracts": [{"tsym": symbol(day), "bars": bars}]}, fh)
    m = RecordedMinutes.from_control_plane(db, day)
    assert m.sources[symbol(day)] == CANDLES
    assert m.minutes(symbol(day)) == [(h, float(p)) for h, p in TRADES[day]["bars"]]


def test_reading_the_database_changes_nothing(recorded_db, tmp_path):
    import hashlib
    import shutil

    db = tmp_path / "meridian.db"
    shutil.copy(recorded_db, db)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    assert RecordedMinutes.from_control_plane(db, "2021-05-24").symbols() == [symbol("2021-05-24")]
    replay_day(RecordedMinutes.from_control_plane(db, "2021-05-24"), toy_plan("2021-05-24"), MADE_UP,
               tmp_path / "oms.db")
    # (a WAL database grows -wal/-shm index files on any read; the data file itself is untouched)
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before


def test_a_day_with_no_recording_replays_nothing(recorded_db, tmp_path):
    res = replay_day(RecordedMinutes.from_control_plane(recorded_db, "2021-01-01"), [], MADE_UP, tmp_path / "o.db")
    assert res["error"] and res["fills"] == []


def test_the_command_line(recorded_db, tmp_path):
    day = "2021-07-08"
    t = TRADES[day]
    plan = [{"at": f"{_plus(t['entry_time'], 2)}:10", "symbol": symbol(day), "side": "BUY", "quantity": 7},
            {"at": "14:00:10", "symbol": symbol(day), "side": "SELL", "quantity": 7, "reduce_only": True}]
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    (tmp_path / "risk.json").write_text(json.dumps(MADE_UP.__dict__))
    out = tmp_path / "out.json"
    assert main(["--db", str(recorded_db), "--day", day, "--plan", str(tmp_path / "plan.json"),
                 "--risk", str(tmp_path / "risk.json"), "--store", str(tmp_path / "oms.db"), "--out", str(out)]) == 0
    res = json.loads(out.read_text())
    assert [o["state"] for o in res["orders"]] == ["FILLED", "FILLED"]
    assert plan_from_json(plan)[0].request.client_order_id == "plan-1"
    with pytest.raises(SystemExit):
        main(["--db", str(recorded_db), "--day", day, "--plan", str(tmp_path / "plan.json"),
              "--risk", str(tmp_path / "risk.json"), "--store", str(recorded_db)])
