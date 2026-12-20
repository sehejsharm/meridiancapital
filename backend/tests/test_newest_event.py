"""The newest journal line holding a text, read incrementally (Database.newest_event_containing).

The Desk asks every minute for each program's startup block (app/program_config.py), and the status path
asks while a position is open. A text search walked back through every line the algorithm ever wrote when
the text was not there: about 130 ms a year in (measured 20 Dec 2026). Now each call reads only the lines
written since the one before, and answers exactly as the full search did.
"""

from __future__ import annotations

import re

from app import program_config


def _line(db, algo, message):
    return db.add_event("info", message, source="program", algo_id=algo)


def _newest_by_full_search(db, algo, text):
    hits = db.find_events(algo, text, limit=1)
    return hits[0] if hits else None


def test_it_answers_as_the_full_search_did_as_lines_arrive(tmp_db):
    script = [("og", "spot 24000"), ("og", "[09:06:41] PROFIT LADDER (per trade):"), ("check", "PROFIT LADDER x"),
              ("og", "spot 24010"), ("og", "profit ladder lower case"), ("check", "spot 1"), ("og", "spot 24020")]
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER") is None
    for algo, message in script:
        _line(tmp_db, algo, message)
        for who in ("og", "check", "nobody"):
            assert tmp_db.newest_event_containing(who, "PROFIT LADDER") == _newest_by_full_search(tmp_db, who, "PROFIT LADDER")
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER")["message"] == "profit ladder lower case"


def test_each_call_reads_only_the_lines_written_since_the_last(tmp_db):
    for k in range(50):
        _line(tmp_db, "og", f"spot {24000 + k}")
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER") is None
    seen_upto = max(e["id"] for e in tmp_db.events(limit=100))
    for k in range(5):
        _line(tmp_db, "og", f"spot {25000 + k}")
    sql: list[str] = []
    with tmp_db.conn() as c:                  # this thread's connection, which the next call reuses
        c.set_trace_callback(sql.append)
    try:
        assert tmp_db.newest_event_containing("og", "PROFIT LADDER") is None
    finally:
        with tmp_db.conn() as c:
            c.set_trace_callback(None)
    searches = [q for q in sql if "LIKE" in q]
    assert len(searches) == 1 and re.search(rf"id > {seen_upto} AND id <= {seen_upto + 5}\b", searches[0]), searches


def test_a_line_removed_by_retention_gives_way_to_the_next_newest(tmp_db):
    first = _line(tmp_db, "og", "PROFIT LADDER (per trade): first run")
    second = _line(tmp_db, "og", "PROFIT LADDER (per trade): second run")
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER")["id"] == second
    tmp_db.delete_events([second])
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER")["id"] == first
    tmp_db.delete_events([first])
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER") is None


def test_a_replaced_database_is_read_again(tmp_db):
    for k in range(10):
        _line(tmp_db, "og", f"spot {k}")
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER") is None
    with tmp_db.conn() as c:                  # as after restoring an older copy: fewer lines, new content
        c.execute("DELETE FROM events")
        c.execute("DELETE FROM sqlite_sequence WHERE name = 'events'")
    hit = _line(tmp_db, "og", "PROFIT LADDER (per trade):")
    assert tmp_db.newest_event_containing("og", "PROFIT LADDER")["id"] == hit


def test_the_startup_block_is_still_read_and_a_new_run_replaces_it(tmp_db):
    block = ["[09:06:41] PROFIT LADDER (per trade):", "  break-even : at +20% gain, stop moves to entry"]
    for line in block:
        _line(tmp_db, "og", line)
    first = program_config.running_config(tmp_db, "og")
    assert first is not None and first["values"]
    for k in range(20):
        _line(tmp_db, "og", f"spot {k}")
    assert program_config.running_config(tmp_db, "og")["event_id"] == first["event_id"]
    for line in block:
        _line(tmp_db, "og", line)
    later = program_config.running_config(tmp_db, "og")
    assert later["event_id"] > first["event_id"]
    assert program_config.running_config(tmp_db, "og", since="2999-01-01T00:00:00") is None
