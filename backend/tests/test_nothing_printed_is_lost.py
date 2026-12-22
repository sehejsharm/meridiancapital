"""What a program prints reaches the journal, the phone and the open dashboards: across an API restart, in a burst,
and when a save fails on the way.

A line that says an exit could not be placed is how the desk learns that a position is still open. Measured on
22 Dec 2026: printed while the API was down, or first in a burst of a thousand lines, it was never filed and nobody
was told.
"""

from __future__ import annotations

import asyncio
import json
import os
import sqlite3
from types import SimpleNamespace

import pytest

from app import program_output
from app.program_output import KEEP_OUTPUT_BYTES, MAX_LINES_PER_POLL, ProgramOutput, read_mark
from tests.test_file_watch import printing  # noqa: F401  (a fixture)
from tests.test_hub_heartbeat import FakeSocket
from tests.test_program_status import _Sup
from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fleet is a fixture)

STUCK = "EXIT COULD NOT BE PLACED for NIFTY 24400 CE — IS STILL OPEN — square it off in the Angel app"
BORDER = "═" * 60
BOARD = f"{BORDER}\nKAVACH\n2026-12-22 10:41:07 IST  live\n{BORDER}\nequity 50,000\n{BORDER}\n"


def journal(db, algo_id="og") -> list[str]:
    """What the program printed, as filed, oldest first."""
    return [e["message"] for e in reversed(db.events(2000, algo_id=algo_id)) if e["source"] == "program"]


@pytest.fixture
def world(tmp_db, tmp_path):
    """One running program whose output the test writes, and followers of it: one for each start of the API."""
    folder = tmp_path / "og"
    folder.mkdir()
    sup = _Sup(folder)
    sup.outfile.write_text("")
    tmp_db.kv_set(read_mark("og"), {"pid": None, "at": 0})        # as a start leaves it (app/supervisor.py)

    class Fleet:
        def all(self):
            return {"og": sup}

        def get(self, algo_id):
            return sup

    def say(text):
        with sup.outfile.open("ab") as fh:
            fh.write(text if isinstance(text, bytes) else text.encode())

    def api_starts():
        """The API starts again beside a program that is already running."""
        sup.state.adopted = True
        return ProgramOutput(tmp_db, Fleet())

    return SimpleNamespace(db=tmp_db, sup=sup, say=say, api_starts=api_starts, fleet=Fleet())


# ── while the API was down ───────────────────────────────────────────────────
def test_what_was_printed_while_the_api_was_down_is_filed_when_it_is_back(world):
    first = ProgramOutput(world.db, world.fleet)
    world.say("one\ntwo\n")
    assert first.pump() == 2
    world.say(f"three\n{STUCK}\nfour\n")                     # nobody is reading
    assert world.api_starts().pump() == 3
    assert journal(world.db) == ["one", "two", "three", STUCK, "four"], "each once, in order"
    assert world.api_starts().pump() == 0, "nor again at the next start"


def test_and_reaches_the_phone(world):
    from app.notify import Notifier

    sent = []
    ProgramOutput(world.db, world.fleet).pump()
    Notifier(world.db, sender=lambda *a: sent.append(a)).tick()
    world.say(STUCK + "\n")
    world.api_starts().pump()
    Notifier(world.db, sender=lambda *a: sent.append(a)).tick()
    assert len(sent) == 1 and sent[0][3] == "critical"


def test_the_last_words_of_a_program_that_ended_meanwhile_are_filed(world):
    first = ProgramOutput(world.db, world.fleet)
    world.say("one\n")
    first.pump()
    world.say(f"{STUCK}\nTraceback: it broke")
    world.sup.state.running, world.sup.state.pid = False, None
    again = world.api_starts()
    assert again.pump() == 2 and journal(world.db)[-2:] == [STUCK, "Traceback: it broke"]
    assert again.pump() == 0 and world.api_starts().pump() == 0, "once"
    assert world.db.kv_get(read_mark("og")) is None


def test_a_program_that_ends_before_anyone_has_looked_leaves_its_reason(fleet, tmp_db):  # noqa: F811
    """It crashed within the 2 seconds between two rounds: a stopped card with no cause on it."""
    from tests.test_stop_once import SELLER

    follower = ProgramOutput(tmp_db, fleet)
    register(tmp_db, "og", SELLER.replace("def trade(dry_run=True):",
                                          "def trade(dry_run=True):\n"
                                          "    raise SystemExit('refusing to start: no expiry in the file')"))
    follower.pump()
    for n in (1, 2):
        assert fleet.start("og")["ok"] is True
        assert wait_for(lambda: (fleet.get("og").refresh(), not fleet.get("og").state.running)[1])
        follower.pump()
        follower.pump()
        assert [m for m in journal(tmp_db) if "refusing to start" in m] == ["refusing to start: no expiry in the file"] * n


def test_a_program_started_by_an_api_that_kept_no_position_is_not_filed_twice(world):
    """The first start after the upgrade: what is in the file already is in the journal already."""
    world.db.kv_set(read_mark("og"), None)
    world.say("one\ntwo\n")
    api = world.api_starts()
    assert api.pump() == 0
    world.say("three\n")
    assert api.pump() == 1 and journal(world.db) == ["three"]


def test_the_position_is_that_of_this_run_of_the_program(world):
    """Another process's position says nothing about this one's output."""
    world.db.kv_set(read_mark("og"), {"pid": 999, "at": 2})
    world.say("one\ntwo\n")
    assert world.api_starts().pump() == 0
    world.db.kv_set(read_mark("og"), {"pid": None, "at": 0})      # what a start writes, before there is a pid
    assert world.api_starts().pump() == 2


def test_a_new_start_of_a_program_begins_at_its_first_line(fleet, tmp_db):  # noqa: F811
    from tests.test_stop_once import SELLER

    register(tmp_db, "og", SELLER)
    tmp_db.kv_set(read_mark("og"), {"pid": 1, "at": 12345})
    assert fleet.start("og")["ok"] is True
    assert tmp_db.kv_get(read_mark("og")) == {"pid": None, "at": 0}


# ── status boards ────────────────────────────────────────────────────────────
def test_a_restart_in_the_middle_of_a_status_board_files_none_of_it(world):
    first = ProgramOutput(world.db, world.fleet)
    head, tail = BOARD[:BOARD.index("equity")], BOARD[BOARD.index("equity"):]
    world.say("one\n" + head)
    first.pump()
    world.say(tail + "two\n")
    world.api_starts().pump()
    assert journal(world.db) == ["one", "two"]


def test_hours_of_boards_alone_still_move_the_saved_position(world):
    """Otherwise a restart would read them all again, and call most of them unread."""
    first = ProgramOutput(world.db, world.fleet)
    world.say("one\n")
    first.pump()
    for _ in range(40):
        world.say(BOARD * 20)
        first.pump()
    assert world.db.kv_get(read_mark("og"))["at"] >= world.sup.outfile.stat().st_size - program_output.MARK_EVERY_BYTES
    assert journal(world.db) == ["one"]


# ── a save that fails ────────────────────────────────────────────────────────
def test_lines_whose_save_failed_are_read_again(world, monkeypatch):
    follower = ProgramOutput(world.db, world.fleet)
    follower.pump()
    real, refuse = world.db.add_events, [True]

    def add_events(*a, **k):
        if refuse[0]:
            raise sqlite3.OperationalError("database or disk is full")
        return real(*a, **k)

    monkeypatch.setattr(world.db, "add_events", add_events)
    world.say(f"one\n{BORDER}\nheld one\n{STUCK}\n")
    for _ in range(3):
        with pytest.raises(sqlite3.OperationalError):
            follower.pump()
    refuse[0] = False
    world.say("last\n")
    follower.pump()
    world.sup.state.running = False
    follower.pump()
    assert journal(world.db) == ["one", "held one", STUCK, "last"], "each once, in order"


# ── bursts ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("where", ["first", "in the middle", "last"])
def test_what_matters_in_a_flood_is_filed_wherever_it_is(world, where):
    follower = ProgramOutput(world.db, world.fleet)
    plain = [f"tick {i}" for i in range(5000)]
    at = {"first": 0, "in the middle": 2500, "last": 5000}[where]
    world.say("\n".join(plain[:at] + [STUCK] + plain[at:]) + "\n")
    follower.pump()
    filed = journal(world.db)
    assert STUCK in filed and filed[-1] == (STUCK if where == "last" else "tick 4999")
    assert len(filed) <= 2 * MAX_LINES_PER_POLL
    said = [e["message"] for e in world.db.events(5000, algo_id="og") if e["source"] == "api"]
    assert len(said) == 1 and f"{5001 - len(filed):,} lines of this burst are left out" in said[0]


def test_one_line_repeated_does_not_push_out_the_one_that_says_an_exit_failed(world):
    follower = ProgramOutput(world.db, world.fleet)
    world.say("".join(f"ORDER REJECTED by Angel: margin short by {i}\n" for i in range(3000)) + STUCK + "\n"
              + "".join(f"ORDER REJECTED by Angel: margin short by {i}\n" for i in range(3000)))
    follower.pump()
    filed = journal(world.db)
    assert STUCK in filed and len(filed) <= 2 * MAX_LINES_PER_POLL


def test_an_end_of_day_block_followed_by_a_flood_is_kept_whole(world):
    follower = ProgramOutput(world.db, world.fleet)
    block = ["END OF DAY  ·  KAVACH  ·  2026-12-22", "Trades      1", "Net         +1,920.97", "Equity      51,920.97"]
    world.say("\n".join(block + [f"tick {i}" for i in range(2000)]) + "\n")
    follower.pump()
    assert journal(world.db)[:4] == block


def test_more_than_can_be_read_at_once_is_said_and_the_newest_is_read(world, monkeypatch):
    monkeypatch.setattr(program_output, "MAX_BYTES_PER_ROUND", 10_000)
    follower = ProgramOutput(world.db, world.fleet)
    world.say("".join(f"a longer line of plain text, number {i:06d}\n" for i in range(5000)) + STUCK + "\n")
    follower.pump()
    filed = journal(world.db)
    assert filed[-1] == STUCK and all(m.startswith("a longer line of plain text") for m in filed[:-1]), "whole lines only"
    said = next(e["message"] for e in world.db.events(5000, algo_id="og") if e["source"] == "api")
    assert "0.2 MB before them was not read at all" in said
    world.say("next\n")
    assert follower.pump() == 1


def test_a_line_that_never_ends_is_not_waited_for(world):
    follower = ProgramOutput(world.db, world.fleet)
    follower.pump()
    world.say(b"x" * 1000)
    assert follower.pump() == 0, "its end may be on its way"
    world.say(b"x" * program_output.MAX_LINE_BYTES)
    assert follower.pump() == 1
    world.say("\n" + STUCK + "\n")
    assert follower.pump() == 1 and journal(world.db)[-1] == STUCK
    world.say(b"\xff\xfe broken \xe2\x95\n")
    assert follower.pump() == 1, "bytes that are not text do not stop it"


# ── the output file itself ───────────────────────────────────────────────────
def test_a_program_in_a_loop_does_not_fill_the_disk(world, monkeypatch):
    """What has been read is given back while the program goes on writing: neither it nor the reader notices."""
    probe = world.sup.outfile.with_name("probe")
    probe.write_bytes(b"x" * (1 << 20))
    if not program_output.free_beginning(probe, 1 << 19):
        pytest.skip("this file system cannot give back the beginning of a file")
    keep = 1 << 20
    monkeypatch.setattr(program_output, "KEEP_OUTPUT_BYTES", keep)
    follower = ProgramOutput(world.db, world.fleet)
    with world.sup.outfile.open("wb") as program:             # as a program's own output: one file, held open
        for n in range(12):
            program.write((f"tick {n} " + "x" * 90 + "\n").encode() * 8000)
            program.flush()
            follower.pump()
        program.write(STUCK.encode() + b"\n")
        program.flush()
        size, used = os.stat(program.fileno()).st_size, os.stat(program.fileno()).st_blocks * 512
        follower.pump()
    assert size > 8 * keep and used < 4 * keep, f"{used:,} bytes of the disk for {size:,}"
    assert journal(world.db)[-1] == STUCK
    with world.sup.outfile.open("rb") as fh:
        fh.seek(-keep // 2, os.SEEK_END)
        assert b"\0" not in fh.read(), "the last of it is all there to be read"
    assert KEEP_OUTPUT_BYTES >= 16 << 20


# ── on to the open dashboards ────────────────────────────────────────────────
def test_every_line_of_a_burst_reaches_an_open_dashboard_in_order(tmp_db, monkeypatch):
    """The live feed sent the newest 100 lines of a burst: the order before them never showed."""
    from app import hub as hub_mod

    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 0.05)
    hub = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    ws = FakeSocket()
    rows = [{"level": "info", "message": f"line {i}", "source": "program", "algo_id": "og"} for i in range(1234)]

    async def scenario():
        await hub.start()
        tmp_db.add_events(rows[:200])                         # with no dashboard open: in the hello, not sent as news
        await hub.connect(ws)
        tmp_db.add_events(rows[200:])
        for _ in range(200):
            await asyncio.sleep(0.02)
            if any("line 1233" in json.dumps(m) for m in ws.sent):
                break
        await hub.stop()

    asyncio.run(scenario())
    news = [e["message"] for m in ws.sent if m["type"] == "events" for e in m["data"]]
    assert news == [f"line {i}" for i in range(200, 1234)]
    assert max(len(m["data"]) for m in ws.sent if m["type"] == "events") <= hub_mod.LINES_PER_MESSAGE


def test_every_line_of_a_burst_is_looked_at_for_an_alert(tmp_db):
    from app import notify

    sent = []
    n = notify.Notifier(tmp_db, sender=lambda *a: sent.append(a))
    n.tick()
    rows = [{"level": "info", "message": f"line {i}", "source": "program", "algo_id": "og"} for i in range(6000)]
    rows[0] = {"level": "critical", "message": STUCK, "source": "program", "algo_id": "og"}
    tmp_db.add_events(rows)
    n.tick()
    n.tick()
    assert len(sent) == 1 and "STILL OPEN" in sent[0][1]
