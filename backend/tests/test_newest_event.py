"""The newest journal line holding a text, read incrementally (Database.newest_event_containing).

The Desk asks every minute for each program's startup block (app/program_config.py), and the status path
asks while a position is open. A text search walked back through every line the algorithm ever wrote when
the text was not there: about 130 ms a year in (measured 20 Dec 2026). Now each call reads only the lines
written since the one before, and answers exactly as the full search did.
"""

from __future__ import annotations

import re

from app import program_config
from shared.db import K_SEARCHES, Database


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


def _searched(db, *asks):
    """What each of ``asks`` gives, and the text searches it took."""
    sql: list[str] = []
    with db.conn() as c:
        c.set_trace_callback(sql.append)
    try:
        got = [db.newest_event_containing(*a) for a in asks]
    finally:
        with db.conn() as c:
            c.set_trace_callback(None)
    return got, [q for q in sql if "LIKE" in q]


def test_the_next_process_goes_on_where_the_last_one_stopped(tmp_db):
    """Every restart of the desk's service read the whole journal again, once per program and text."""
    _line(tmp_db, "og", "PROFIT LADDER (per trade): first run")
    for k in range(30):
        _line(tmp_db, "og", f"spot {24000 + k}")
    asks = [("og", "PROFIT LADDER"), ("og", "END OF DAY"), ("check", "PROFIT LADDER")]
    ladder, *rest = _searched(tmp_db, *asks)[0]
    assert ladder["message"].startswith("PROFIT LADDER") and rest == [None, None]
    top = max(e["id"] for e in tmp_db.events(limit=100))
    tmp_db.keep_searches()

    second = Database(tmp_db.path)
    assert _searched(second, *asks[1:]) == ([None, None], []), "nothing new was written, so nothing is searched"
    new = _line(second, "check", "PROFIT LADDER (per trade): another program")
    only_new = re.compile(rf"id > {top} AND id <= {new}\b")
    (none, other), searches = _searched(second, *asks[1:])
    assert none is None and other["id"] == new and len(searches) == 2 and all(map(only_new.search, searches)), searches
    second.keep_searches()

    third = Database(tmp_db.path)                       # the second never asked for the first: it is kept all the same
    got, searches = _searched(third, *asks)
    assert got == [ladder, None, other] and len(searches) == 1 and only_new.search(searches[0]), searches
    for a in asks:
        assert third.newest_event_containing(*a) == _newest_by_full_search(third, *a)


def test_what_was_kept_and_cannot_be_read_counts_as_nothing(tmp_db):
    hit = _line(tmp_db, "og", "PROFIT LADDER (per trade): first run")
    for bad in ("text", 7, [], {"newest": 3}, {"newest": {"og": [1]}, "containing": []},
                {"newest": {"og": {"PROFIT LADDER": ["x", None]}}, "containing": []},
                {"newest": {"og": {"PROFIT LADDER": [99999, None]}}, "containing": []},       # beyond the last line
                {"newest": {}, "containing": [["a", 1]]}, {"newest": {}, "containing": [[["a"], 1, [["b"]]]]}):
        tmp_db.kv_set(K_SEARCHES, bad)
        fresh = Database(tmp_db.path)
        assert fresh.newest_event_containing("og", "PROFIT LADDER")["id"] == hit, bad
        assert [e["id"] for e in fresh.events_containing(("PROFIT",))[0]] == [hit], bad
