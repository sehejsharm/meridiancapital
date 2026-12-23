"""Live figures do not wait for the disk; records do (Database.kv_set, ``wait_for_disk``).

SQLite confirms a save only once the disk has it (synchronous=FULL). A running program's figures and the
feed's status are replaced every few seconds, so that wait bought nothing and was most of a figure's way to
the dashboard on a slow disk. Trades, journal lines, equity samples and settings go on waiting.
"""

from __future__ import annotations

import json
import os
import sqlite3
from types import SimpleNamespace

import pytest

from app.feed import K_FEED_STATUS, StatusPublisher
from app.program_output import ProgramOutput
from shared.db import snapshot_key
from tests.test_program_status import FLAT, _Sup

NORMAL = 1
# What a connection does unless told otherwise: 2, FULL, in every build seen so far.
USUAL = sqlite3.connect(":memory:").execute("PRAGMA synchronous").fetchone()[0]


@pytest.fixture
def modes(tmp_db):
    """[(table written to, the mode it was written in)] for every save made on this thread."""
    said = []
    with tmp_db.conn() as c:
        assert c.execute("PRAGMA synchronous").fetchone()[0] == USUAL
        mode = {"now": USUAL}

        def note(sql):
            words = sql.split()
            if sql.startswith("PRAGMA synchronous="):
                value = sql.split("=")[1]
                mode["now"] = NORMAL if value == "NORMAL" else int(value)
            elif words[:2] == ["INSERT", "INTO"]:
                said.append((words[2].split("(")[0], mode["now"]))

        c.set_trace_callback(note)            # the thread's own connection, reused by every save below
    yield said
    with tmp_db.conn() as c:
        c.set_trace_callback(None)
        assert c.execute("PRAGMA synchronous").fetchone()[0] == USUAL, "left as it was found"


def test_a_live_figure_does_not_wait_and_what_is_recorded_from_it_does(tmp_db, tmp_path, modes):
    folder = tmp_path / "og"
    folder.mkdir()
    sup = _Sup(folder)
    follower = ProgramOutput(tmp_db, SimpleNamespace(all=lambda: {"og": sup}))
    (folder / "x_status.json.tmp").write_text(json.dumps(FLAT))
    os.replace(folder / "x_status.json.tmp", folder / "x_status.json")
    modes.clear()
    assert follower.publish_statuses() == 1
    assert ("kv", NORMAL) in modes
    assert ("equity_samples", USUAL) in modes, "the NAV is built from these"
    assert [m for m in modes if m[0] != "kv"] and all(m == USUAL for table, m in modes if table != "kv")

    other = sqlite3.connect(tmp_db.path)      # another process sees it at once
    held = json.loads(other.execute("SELECT value FROM kv WHERE key = ?", (snapshot_key("og"),)).fetchone()[0])
    other.close()
    assert held["account"]["equity"] == FLAT["equity"]


def test_the_feeds_status_does_not_wait(tmp_db, modes):
    publisher = StatusPublisher(tmp_db, lambda: {"engine": {"running": False}}, lambda: "snapshot")
    assert publisher.publish_once() is True
    assert modes == [("kv", NORMAL)]
    assert tmp_db.kv_get(K_FEED_STATUS)["status"] == {"engine": {"running": False}}


def test_every_other_save_waits(tmp_db, modes):
    tmp_db.kv_set("x", 1, wait_for_disk=False)
    modes.clear()
    tmp_db.kv_set("report:eod:latest:og", {"net": 1.0})
    tmp_db.add_event("info", "a line", algo_id="og")
    tmp_db.add_trade({"entry_ts": "2026-12-18 10:41:00", "session_date": "2026-12-18", "mode": "live", "algo_id": "og"})
    tmp_db.add_equity_sample("2026-12-18", 50000.0, 0.0, 50000.0, 0.0, algo_id="og")
    assert {t for t, _ in modes} >= {"kv", "events", "trades", "equity_samples"}
    assert all(mode == USUAL for _, mode in modes), modes


def test_revisions_count_the_same_either_way(tmp_db):
    assert tmp_db.kv_set("k", 1) == 1
    assert tmp_db.kv_set("k", 2, wait_for_disk=False) == 2
    assert tmp_db.kv_set("k", 3) == 3
    assert tmp_db.kv_get("k") == 3


def test_a_save_that_fails_leaves_the_next_one_waiting_for_the_disk(tmp_db):
    with tmp_db.conn() as c:
        c.execute("CREATE TRIGGER no BEFORE INSERT ON kv WHEN NEW.key = 'bad' BEGIN SELECT RAISE(ABORT, 'no'); END")
    with pytest.raises(sqlite3.IntegrityError):
        tmp_db.kv_set("bad", 1, wait_for_disk=False)
    with tmp_db.conn() as c:
        assert c.execute("PRAGMA synchronous").fetchone()[0] == USUAL
