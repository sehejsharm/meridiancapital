"""A burst of printed lines is one save (Database.add_events), not one each.

Every save waits for the disk. A program prints in bursts (its start, an exit, the end of the day), and 100
lines used to take 100 waits, with the live figures queued behind them.
"""

from __future__ import annotations

import sqlite3

import pytest

from app.program_output import MAX_LINES_PER_POLL
from tests.test_file_watch import printing  # noqa: F401 (a fixture)

LINES = [
    "[10:41:00] ENTER CE 24450 x2 lots @ 182.50 spot 24470.10",
    "order placed BUY 130 order id 251218001",
    "Authorization: Bearer abcdefghijklmnopqrstuvwxyz0123456789abcdef",
    "[13:01:00] EXIT TRAIL CE 24450 @ 201.40 net +1920.97",
    "ERROR: something was refused",
    "WARNING: candle feed throttled",
]


@pytest.fixture
def saves(tmp_db):
    """Every statement that writes, on this thread's connection."""
    said = []
    with tmp_db.conn() as c:
        c.set_trace_callback(lambda sql: said.append(sql.split()[0]) if sql.startswith(("BEGIN", "COMMIT", "INSERT")) else None)
    yield said
    with tmp_db.conn() as c:
        c.set_trace_callback(None)


def test_a_burst_is_one_save_and_every_line_is_there_in_order(printing, tmp_db, saves):  # noqa: F811
    follower, say = printing
    saves.clear()
    say("".join(f"line {i}\n" for i in range(100)))
    assert follower.file_new_lines() == 100
    assert saves == ["BEGIN", *["INSERT"] * 100, "INSERT", "COMMIT"]       # the last one: how far this is
    filed = tmp_db.events(200, algo_id="og")
    assert [e["message"] for e in reversed(filed)] == [f"line {i}" for i in range(100)]
    assert [e["id"] for e in reversed(filed)] == list(range(filed[-1]["id"], filed[-1]["id"] + 100))


def test_lines_saved_together_are_what_they_were_one_at_a_time(tmp_db):
    """Redacted, typed and fingerprinted the same: only the save is shared."""
    for text in LINES:
        tmp_db.add_event("info", text, source="program", algo_id="one")
    assert tmp_db.add_events([{"level": "info", "message": t, "source": "program", "algo_id": "two"} for t in LINES]) == len(LINES)
    keep = ("level", "source", "message", "type", "fp", "extra")
    rows = lambda algo: [{k: e.get(k) for k in keep} for e in tmp_db.events(50, algo_id=algo)]  # noqa: E731
    assert rows("one") == rows("two")
    assert "abcdefghijklmnop" not in str(rows("two"))
    with_extra = {"level": "warn", "message": "m", "extra": {"token": "abcdefghijklmnopqrstuvwxyz0123456789"}, "type": "x.y"}
    assert tmp_db.add_events([with_extra]) == 1
    newest = tmp_db.events(1)[0]
    assert newest["type"] == "x.y" and newest["source"] == "engine" and newest["algo_id"] == "system"
    assert "abcdefghijklmnop" not in str(newest)


def test_nothing_to_file_is_no_save(printing, tmp_db, saves):  # noqa: F811
    follower, say = printing
    saves.clear()
    say("half a line")
    assert follower.file_new_lines() == 0 and tmp_db.add_events([]) == 0
    assert saves == []


def test_when_the_save_fails_none_is_filed_and_the_next_one_works(tmp_db):
    with tmp_db.conn() as c:
        c.execute("CREATE TRIGGER no BEFORE INSERT ON events WHEN NEW.message = 'bad' BEGIN SELECT RAISE(ABORT, 'no'); END")
    line = lambda m: {"level": "info", "message": m, "source": "program", "algo_id": "og"}  # noqa: E731
    with pytest.raises(sqlite3.IntegrityError):
        tmp_db.add_events([line("good"), line("bad"), line("after")])
    assert tmp_db.events(10, algo_id="og") == []
    assert tmp_db.add_events([line("next")]) == 1
    assert [e["message"] for e in tmp_db.events(10, algo_id="og")] == ["next"]


def test_a_programs_last_words_and_a_held_board_are_filed_with_the_rest(printing, tmp_db):  # noqa: F811
    """What it printed before it stopped: the unfinished line, and lines held in case a status board followed."""
    follower, say = printing
    sup = follower.fleet.get("og")
    say("\u2550" * 60 + "\nheld, no board came\nTraceback: it broke")
    sup.state.running = False
    assert follower.pump() == 2
    assert [e["message"] for e in reversed(tmp_db.events(10, algo_id="og"))] == ["held, no board came", "Traceback: it broke"]
    assert follower.pump() == 0


def test_a_flood_keeps_the_newest_lines_of_a_read_and_says_how_many_it_left_out(printing, tmp_db):  # noqa: F811
    follower, say = printing
    say("".join(f"line {i}\n" for i in range(1000)))
    assert follower.pump() == MAX_LINES_PER_POLL
    filed = [e["message"] for e in tmp_db.events(500, algo_id="og")]
    assert filed[0] == "line 999" and filed[-2] == "line 800" and len(filed) == MAX_LINES_PER_POLL + 1
    assert "800 lines of this burst are left out" in filed[-1], "said first, before the lines it is about"
