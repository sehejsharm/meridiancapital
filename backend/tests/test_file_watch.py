"""The live feed and the program follower hear from the kernel when something is written (app/file_watch.py).

They asked every 20 ms instead: fifty wake-ups a second in the feed while a dashboard was open and in the
API while a program ran, and a line the program printed waited up to 2 s for the follower's next round
before it reached the journal.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import struct
import time

import pytest

from app import file_watch, program_output
from app import hub as hub_mod
from app.file_watch import FileWatch
from app.program_output import MAX_LINES_PER_POLL, ProgramOutput
from shared.db import K_SNAPSHOT, snapshot_key
from tests.test_hub_heartbeat import FakeSocket
from tests.test_program_status import STATUS_PROGRAM, _Sup
from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fixture)

kernel_reports = pytest.mark.skipif(file_watch._LIBC is None, reason="this system has no inotify")


async def _until(condition, seconds=10.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if condition():
            return True
        await asyncio.sleep(0.005)
    return False


# ── the reports themselves ───────────────────────────────────────────────────

@kernel_reports
def test_a_write_and_a_replaced_file_are_reported_and_nothing_else_is(tmp_path):
    folder, out = tmp_path / "program", tmp_path / "engine.out"
    folder.mkdir()
    out.write_text("")
    heard = []

    async def scenario():
        watch = FileWatch(lambda *what: heard.append(what))
        assert watch.follow({str(folder), str(out)}) is True
        with out.open("a") as fh:                       # kept open, the way a program's output is
            fh.write("a line\n")
            fh.flush()
            assert await _until(lambda: heard)
            assert set(heard) == {(str(out), "", False)}, "still open: more may follow"
        assert await _until(lambda: (str(out), "", True) in heard), "closed"
        heard.clear()
        (folder / "x_status.json.tmp").write_text("{}")
        os.replace(folder / "x_status.json.tmp", folder / "x_status.json")
        assert await _until(lambda: (str(folder), "x_status.json", True) in heard)
        assert (str(folder), "x_status.json", False) not in heard, "it was never there in part"

        assert watch.follow({str(out)}) is True         # the folder is no longer followed
        await asyncio.sleep(0.05)
        heard.clear()
        (folder / "x_status.json").write_text("{}")
        (folder / "x_status.json").read_text()
        out.read_text()                                 # reading is not writing
        await asyncio.sleep(0.1)
        assert heard == []
        watch.close()
        out.write_text("after")
        await asyncio.sleep(0.05)
        assert heard == []

    asyncio.run(scenario())


@kernel_reports
def test_a_folder_that_goes_away_is_looked_for_again(tmp_path):
    folder = tmp_path / "program"
    heard = []

    async def scenario():
        watch = FileWatch(lambda *what: heard.append(what))
        assert watch.follow({str(folder)}) is False, "not there yet: the caller goes on asking"
        folder.mkdir()
        assert watch.follow({str(folder)}) is True
        folder.rmdir()
        assert await _until(lambda: watch.follow({str(folder)}) is False)
        folder.mkdir()
        assert watch.follow({str(folder)}) is True
        (folder / "x_status.json").write_text("{}")
        assert await _until(lambda: (str(folder), "x_status.json", True) in heard)
        watch.close()

    asyncio.run(scenario())


@kernel_reports
def test_reports_that_were_lost_count_as_anything_written(tmp_db, tmp_path, monkeypatch):
    heard = []

    async def scenario():
        watch = FileWatch(lambda *what: heard.append(what))
        assert watch.follow({str(tmp_path)}) is True
        monkeypatch.setattr(file_watch.os, "read", lambda fd, n: struct.pack("iIII", -1, 0x4000, 0, 0))
        watch._ready()                                  # what the kernel says when its queue was full
        monkeypatch.undo()
        watch.close()
        follower = ProgramOutput(tmp_db, fleet=None)
        follower._wake = asyncio.Event()
        follower._heard(*heard[0])
        return follower

    follower = asyncio.run(scenario())
    assert heard == [("", "", False)]
    assert follower._wake.is_set() and follower._status_written and follower._printed


# ── the live feed ────────────────────────────────────────────────────────────

def _feed(tmp_db, monkeypatch, quiet_check):
    """Seconds of quiet with a dashboard connected, then one commit. Returns (looks at the database in one
    quiet second, seconds the committed figure took to reach the dashboard or None)."""
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 30.0)          # the slow schedule never comes here
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 30.0)
    monkeypatch.setattr(hub_mod, "QUIET_CHECK_SECONDS", quiet_check, raising=False)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    ws, looks, real = FakeSocket(), [], h._changed
    h._changed = lambda: looks.append(1) or real()

    async def scenario():
        await h.start()
        await h.connect(ws)
        await asyncio.sleep(0.3)
        looks.clear()
        await asyncio.sleep(1.0)
        quiet = len(looks)
        t0 = time.monotonic()
        await asyncio.to_thread(tmp_db.kv_set, K_SNAPSHOT, {"equity": 1.0})
        came = await _until(lambda: any(m["type"] == "snapshot" for m in ws.sent), 5.0)
        took = time.monotonic() - t0 if came else None
        await h.stop()
        return quiet, took

    return asyncio.run(scenario())


@kernel_reports
def test_a_quiet_feed_rests_and_a_commit_wakes_it(tmp_db, monkeypatch):
    quiet, took = _feed(tmp_db, monkeypatch, quiet_check=30.0)  # so only a report can bring the figure
    assert quiet <= 5, f"{quiet} looks at the database in a second with nothing written (about 50 before)"
    assert took is not None, "the commit was not reported"
    assert took < 0.5, f"a committed figure took {took:.3f} s to go out"


def test_without_reports_the_feed_asks_as_often_as_before(tmp_db, monkeypatch):
    monkeypatch.setattr(file_watch, "_LIBC", None)              # not Linux, or no watches left
    quiet, took = _feed(tmp_db, monkeypatch, quiet_check=30.0)
    assert quiet >= 15, f"every CHECK_SECONDS: {quiet} looks in a second"
    assert took is not None and took < 0.5


def test_a_report_ahead_of_its_commit_is_looked_into_until_it_shows(tmp_db):
    """The kernel reports the write; the commit shows once the disk has it, some milliseconds later."""
    h = hub_mod.Hub(tmp_db, status_provider=lambda: None)
    answers = iter([False, False, False, False, True])
    h._changed = lambda: next(answers)
    h._written = True
    assert asyncio.run(h._look()) is True
    h._changed = lambda: False                                  # no report: one look, no waiting
    t0 = time.monotonic()
    assert asyncio.run(h._look()) is False
    assert time.monotonic() - t0 < 0.05


def test_the_heartbeat_does_not_wait_for_the_quiet_look(tmp_db, monkeypatch):
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(hub_mod, "QUIET_CHECK_SECONDS", 30.0, raising=False)
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 30.0)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    ws = FakeSocket()

    async def scenario():
        await h.start()
        await h.connect(ws)
        came = await _until(lambda: sum(m["type"] == "ping" for m in ws.sent) >= 8, 5.0)
        await h.stop()
        return came

    assert asyncio.run(scenario()), "heartbeats keep their own time"


# ── the program follower ─────────────────────────────────────────────────────

# Books each trade before it prints it, as docs/templates/meridian_program_template.py does.
TRADES = '''import argparse, os, time

HERE = os.path.dirname(os.path.abspath(__file__))

def trade(dry_run=True):
    n = 0
    try:
        time.sleep(1.0)
        while True:
            n += 1
            path = os.path.join(HERE, "x_trades_paper.csv")
            new = not os.path.exists(path)
            with open(path, "a") as fh:
                if new:
                    fh.write("entry_ts,exit_ts,right,strike,expiry,lots,qty,entry_prem,exit_prem,gross,net,reason\\n")
                fh.write(f"2026-12-18 10:41:{n:02d},2026-12-18 13:02:00,CE,24400,")
                fh.flush()              # a row that reaches the disk in two pieces
                time.sleep(0.02)
                fh.write("2026-12-22,2,130,182.5,221.4,5057.0,4976.97,TRAIL\\n")
            print(f"EXIT TRAIL CE 24400 @ 221.40 net +4,976.97 trade {n}", flush=True)
            time.sleep(0.3)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    trade(dry_run=not a.live)
'''
PRINTS = '''import argparse, time

def trade(dry_run=True):
    n = 0
    try:
        while True:
            n += 1
            print(f"candle {n} read", flush=True)
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    trade(dry_run=not a.live)
'''


def _followed(follower, scenario):
    """Run ``scenario()`` with the follower's loop beside it."""
    async def run():
        task = asyncio.create_task(follower._loop())
        try:
            return await scenario()
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    return asyncio.run(run())


@kernel_reports
def test_a_printed_line_reaches_the_journal_as_it_is_printed(fleet, tmp_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(program_output, "POLL_SECONDS", 60.0)   # after the first, no round comes by itself
    register(tmp_db, "og", PRINTS)
    assert fleet.start("og")["ok"] is True
    follower = ProgramOutput(tmp_db, fleet)
    lines = lambda: [e["message"] for e in tmp_db.events(200, algo_id="og") if e["message"].startswith("candle")]  # noqa: E731

    async def scenario():
        assert await _until(lambda: follower._live)
        return await _until(lambda: len(lines()) >= 12)

    assert _followed(follower, scenario), f"filed ahead of the round: {lines()}"
    seen = [int(m.split()[1]) for m in reversed(lines())]
    assert seen == list(range(1, len(seen) + 1)), f"every line once, in order: {seen}"


@kernel_reports
def test_a_trade_is_booked_whole_and_before_its_line_is_filed(fleet, tmp_db, monkeypatch):  # noqa: F811
    """The dashboard re-reads the trade list when the EXIT line arrives. A line filed at once and a trade
    booked at the next 2-second round would have it read the list without the trade."""
    monkeypatch.setattr(program_output, "POLL_SECONDS", 60.0)   # after the first, no round comes by itself
    register(tmp_db, "og", TRADES)
    assert fleet.start("og")["ok"] is True
    follower = ProgramOutput(tmp_db, fleet)
    behind = []                                                 # lines filed ahead of the trade they announce
    real = tmp_db.add_events
    exits = []

    def add_events(lines, mark=None):
        for n in (int(x["message"].rsplit(" ", 1)[1]) for x in lines if x["message"].startswith("EXIT")):
            exits.append(n)
            if not tmp_db.has_trade("og", f"2026-12-18 10:41:{n:02d}", "CE", 24400, "paper"):
                behind.append(n)
        return real(lines, mark)

    monkeypatch.setattr(tmp_db, "add_events", add_events)

    async def scenario():
        return await _until(lambda: len(tmp_db.trades(limit=50, algo_id="og")) >= 5)

    assert _followed(follower, scenario), "trades are booked without waiting for the round"
    assert exits and behind == []
    booked = tmp_db.trades(limit=50, algo_id="og")
    assert all(t["net"] == 4976.97 and t["exit_prem"] == 221.4 and t["reason"] == "TRAIL" for t in booked), \
        "a row is read only when all of it is there"
    assert len({t["entry_ts"] for t in booked}) == len(booked), "and once"


@kernel_reports
def test_a_running_program_is_heard_not_asked_fifty_times_a_second(tmp_db, tmp_path, monkeypatch):
    import json

    from tests.test_program_status import FLAT

    monkeypatch.setattr(program_output, "POLL_SECONDS", 60.0)
    monkeypatch.setattr(program_output, "QUIET_POLL_SECONDS", 60.0, raising=False)   # only a report wakes it
    folder = tmp_path / "og"
    folder.mkdir()
    sup = _Sup(folder)
    sup.outfile.write_text("")

    class Fleet:
        def all(self):
            return {"og": sup}

    follower = ProgramOutput(tmp_db, Fleet())
    looks, real = [], follower.status_files_changed
    follower.status_files_changed = lambda: looks.append(1) or real()

    async def scenario():
        await asyncio.sleep(0.3)
        looks.clear()
        await asyncio.sleep(1.0)
        quiet = len(looks)
        (folder / "x_status.json.tmp").write_text(json.dumps(dict(FLAT, ts="2026-12-20T10:00:00", equity=50000.0)))
        os.replace(folder / "x_status.json.tmp", folder / "x_status.json")
        return quiet, await _until(lambda: tmp_db.kv_get(snapshot_key("og"), None) is not None, 5.0)

    quiet, published = _followed(follower, scenario)
    assert quiet <= 5, f"{quiet} looks at the status file in a quiet second (about 45 before)"
    assert published, "a status file that has just appeared is read at once"


def test_without_reports_the_follower_looks_as_often_as_before(fleet, tmp_db, monkeypatch):  # noqa: F811
    monkeypatch.setattr(file_watch, "_LIBC", None)
    monkeypatch.setattr(program_output, "POLL_SECONDS", 60.0)
    register(tmp_db, "og", STATUS_PROGRAM)
    assert fleet.start("og")["ok"] is True
    follower = ProgramOutput(tmp_db, fleet)

    async def scenario():
        return await _until(lambda: tmp_db.kv_get(snapshot_key("og"), None) is not None)

    assert _followed(follower, scenario), "the status is found and read on the old schedule"


@pytest.fixture
def printing(tmp_db, tmp_path):
    """A follower of one running program whose output the test writes. (follower, print function)"""
    folder = tmp_path / "og"
    folder.mkdir()
    sup = _Sup(folder)
    sup.outfile.write_text("")

    class Fleet:
        def all(self):
            return {"og": sup}

        def get(self, algo_id):
            return sup

    def say(text):
        with sup.outfile.open("a") as fh:
            fh.write(text)

    follower = ProgramOutput(tmp_db, Fleet())
    follower.pump()
    return follower, say


def test_an_end_of_day_block_still_being_printed_is_not_filed_yet(printing):
    """The report is filed from the block's lines once a whole round brings no more of them. Lines filed
    ahead of the round are more of them: without that, a round just after the first lines filed the
    day's report from half a block."""
    follower, say = printing
    closed = []
    follower.close_session = lambda algo_id: (closed.append(algo_id), follower._eod_pending.discard(algo_id))
    say("END OF DAY  ·  KAVACH  ·  2026-11-06\n")
    assert follower.file_new_lines() == 1
    assert follower._eod_pending == {"og"}
    follower.pump()
    assert closed == [], "its first lines came since the last round: the block may not be all there"
    say("Trades      1\n")
    assert follower.pump() == 1
    assert closed == []
    follower.pump()
    assert closed == ["og"], "a round that brings no more of it files the report, as before"


def test_a_flood_of_lines_waits_for_the_round(printing):
    follower, say = printing
    say("".join(f"line {i}\n" for i in range(1000)))
    assert follower.file_new_lines() == MAX_LINES_PER_POLL
    say("".join(f"line {i}\n" for i in range(1000, 2000)))
    assert follower.file_new_lines() == 0, "no more than one round's worth ahead of the round"
    assert follower.pump() == MAX_LINES_PER_POLL
    say("line 2000\n")
    assert follower.file_new_lines() == 1, "and after a round, lines go ahead again"


def test_half_a_line_waits_for_its_end_and_is_filed_once(printing, tmp_db):
    follower, say = printing
    say("EXIT TRAIL CE 24400 ")
    assert follower.file_new_lines() == 0
    say("@ 221.40 net +3,500.00\n")
    assert follower.file_new_lines() == 1
    assert follower.pump() == 0
    said = [e["message"] for e in tmp_db.events(20, algo_id="og")]
    assert said == ["EXIT TRAIL CE 24400 @ 221.40 net +3,500.00"]


# ── a trade is booked whole, and before the line about it ────────────────────

HEADER = "entry_ts,exit_ts,right,strike,expiry,lots,qty,entry_prem,exit_prem,gross,net,reason\n"
ROW = "2026-12-18 10:41:00,2026-12-18 13:02:00,CE,24400,2026-12-22,2,130,182.5,221.4,5057.0,4976.97,TRAIL\n"
SOLD = "EXIT TRAIL CE 24400 @ 221.40 net +4,976.97\n"


@pytest.fixture
def trading(printing, tmp_db, tmp_path, monkeypatch):
    """The follower of a program that can sell: its row first and then its line, as programs do. ``early`` holds
    the EXIT lines filed while their trade was not on record yet."""
    from types import SimpleNamespace

    from app import programs

    follower, say = printing
    monkeypatch.setattr(programs, "PROGRAM_DIR", tmp_path)
    tmp_db.upsert_algo("og", "og", kind="uploaded")
    log = tmp_path / "og" / "x_trades_paper.csv"
    log.write_text(HEADER)
    follower.pump()
    early, real = [], tmp_db.add_event

    def add_event(level, message, *args, **kwargs):
        if message.startswith("EXIT") and not tmp_db.trades(limit=5, algo_id="og"):
            early.append(message)
        return real(level, message, *args, **kwargs)

    monkeypatch.setattr(tmp_db, "add_event", add_event)

    def write(text):
        with log.open("a") as fh:
            fh.write(text)

    def sell():
        write(ROW)
        say(SOLD)

    def lines():
        return [e["message"] for e in tmp_db.events(20, algo_id="og") if e["message"].startswith("EXIT")]

    def booked():
        return [(t["exit_prem"], t["net"], t["reason"]) for t in tmp_db.trades(limit=5, algo_id="og")]

    def sells_after_the_logs_are_read(also=lambda: None):
        """The program sells at the worst moment: the trade logs have just been read, its output has not."""
        read = follower.ingest_trades

        def ingest():
            monkeypatch.setattr(follower, "ingest_trades", read)
            n = read()
            sell()
            also()
            return n

        monkeypatch.setattr(follower, "ingest_trades", ingest)

    return SimpleNamespace(follower=follower, log=log, sell=sell, write=write, say=say, early=early, lines=lines,
                           booked=booked, sells_after_the_logs_are_read=sells_after_the_logs_are_read)


WHOLE = [(221.4, 4976.97, "TRAIL")]


@pytest.mark.parametrize("ahead_of_the_round", [False, True])
def test_a_sale_made_while_the_desk_is_reading_is_booked_before_its_line(trading, ahead_of_the_round):
    """The trade logs were read first and the printed lines after: a sale made in between had its line filed, and
    the dashboard told to read the trades again, before its trade was on record."""
    trading.sells_after_the_logs_are_read()
    look = (lambda: trading.follower.file_new_lines(True)) if ahead_of_the_round else trading.follower.pump
    look()
    look()
    assert trading.early == []
    assert trading.lines() == [SOLD.strip()] and trading.booked() == WHOLE


def test_a_line_read_before_the_report_of_its_trade_waits_for_the_trade(trading):
    """The kernel reports the row and the line apart; the line's report can be looked into first."""
    trading.sell()
    assert trading.follower.file_new_lines(False) == 1
    assert trading.early == [] and trading.booked() == WHOLE


def test_a_programs_last_sale_is_booked_before_its_last_words(trading):
    """Stop while holding: the program sells, books the trade, says so and exits, all between two looks."""
    sup = trading.follower.fleet.get("og")
    trading.sells_after_the_logs_are_read(also=lambda: setattr(sup.state, "running", False))
    trading.follower.pump()
    trading.follower.pump()
    assert trading.early == []
    assert trading.lines() == [SOLD.strip()] and trading.booked() == WHOLE


@pytest.mark.parametrize("cut", [30, 60, 80, 95])
def test_half_a_row_is_never_booked(trading, cut):
    """A round that came while the program was writing its row booked what was there, for good: a trade with no
    result, or with "497" for a net of 4,976.97. The same trade is never booked twice, so nothing put it right."""
    trading.write(ROW[:cut])
    trading.follower.pump()
    assert trading.booked() == []
    trading.write(ROW[cut:])
    trading.follower.pump()
    assert trading.booked() == WHOLE


def test_a_last_row_without_a_line_end_is_booked_once_the_program_is_done(trading):
    trading.write(ROW.rstrip("\n"))
    trading.follower.pump()
    assert trading.booked() == [], "written this moment: more of it may follow"
    old = time.time() - 60
    os.utime(trading.log, (old, old))
    trading.follower.pump()
    assert trading.booked() == WHOLE
