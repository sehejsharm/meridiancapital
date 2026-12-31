"""Lines holding a rare text, remembered between calls (Database.events_containing).

Reports reads every SLIPPAGE and ENTER BUY line of its period (app/slippage.py). Searching a year of journal
for the two texts took 450 ms on every Reports page (measured 20 Dec 2026). Which lines hold them is now
remembered, and only lines written since the last call are read. Every answer must be exactly what the plain
search (events(text=...)) gives.
"""

from __future__ import annotations

from datetime import date, timedelta

from app import slippage
from shared import db as dbmod
from tests.test_slippage import ENTER_OLD, ENTER_V21, ENTRY_SLIP, EXIT_BOT, EXIT_EXCH

TEXTS = ("SLIPPAGE", "ENTER BUY")
START = date(2026, 11, 2)


def _line(db, ts, message, algo="og", source="program"):
    eid = db.add_event("info", message, source=source, algo_id=algo)
    with db.conn() as c:
        c.execute("UPDATE events SET ts = ? WHERE id = ?", (ts, eid))
    return eid


def _day(k):
    return (START + timedelta(days=k)).isoformat()


def _fill_days(db, first, last):
    for k in range(first, last):
        for algo in ("og", "paper"):
            _line(db, f"{_day(k)}T09:20:00", f"[09:20:00] spot {24000 + k}", algo)
            _line(db, f"{_day(k)}T10:19:05", ENTER_V21, algo)
            _line(db, f"{_day(k)}T10:19:05", ENTRY_SLIP, algo)
            _line(db, f"{_day(k)}T13:03:27", EXIT_EXCH, algo)
            _line(db, f"{_day(k)}T15:10:04", EXIT_BOT, algo)
            _line(db, f"{_day(k)}T15:20:00", "end of day: no slippage today", algo)     # lower case: LIKE matches it
    _line(db, f"{_day(first)}T11:00:00", "SLIPPAGE noted after ENTER BUY", "og")        # both texts on one line
    _line(db, f"{_day(first)}T11:00:01", "ENTER BUY note from the desk", "og", source="api")


QUERIES = [
    {},
    {"algo_id": "og"},
    {"date_from": _day(2), "date_to": _day(5)},
    {"algo_id": "paper", "date_from": _day(0), "date_to": _day(9)},
    {"date_from": _day(7)},
    {"date_to": _day(3)},
]


def _plain(db, limit, **kw):
    return [db.events(limit=limit, text=t, **kw) for t in TEXTS]


def test_every_answer_is_the_plain_searchs_as_lines_arrive(tmp_db):
    _fill_days(tmp_db, 0, 4)
    for first, last in ((4, 6), (6, 10)):
        for kw in QUERIES:
            for limit in (1, 3, 200, 20000):
                assert tmp_db.events_containing(TEXTS, limit=limit, **kw) == _plain(tmp_db, limit, **kw), (kw, limit)
        _fill_days(tmp_db, first, last)
    for kw in QUERIES:
        assert tmp_db.events_containing(TEXTS, limit=20000, **kw) == _plain(tmp_db, 20000, **kw), kw


def _traced(db, **kw):
    """events_containing(TEXTS, **kw) and the SQL it ran."""
    sql: list[str] = []
    with db.conn() as c:
        c.set_trace_callback(sql.append)
    try:
        got = db.events_containing(TEXTS, **kw)
    finally:
        with db.conn() as c:
            c.set_trace_callback(None)
    return got, sql


def test_each_call_reads_only_the_lines_written_since_the_last(tmp_db):
    _fill_days(tmp_db, 0, 3)
    tmp_db.events_containing(TEXTS, limit=20000)
    seen = max(e["id"] for e in tmp_db.events(limit=1000))
    _fill_days(tmp_db, 3, 4)
    got, sql = _traced(tmp_db, limit=20000)
    searches = [q for q in sql if "LIKE" in q]
    assert len(searches) == 1 and f"id > {seen} AND id <=" in searches[0], searches
    assert got == _plain(tmp_db, 20000)
    _, sql = _traced(tmp_db, limit=20000)                        # nothing new: no search at all
    assert not [q for q in sql if "LIKE" in q], sql


def test_removed_lines_moved_dates_and_a_replaced_database(tmp_db):
    _fill_days(tmp_db, 0, 4)
    assert tmp_db.events_containing(TEXTS, limit=20000) == _plain(tmp_db, 20000)
    gone = [e["id"] for e in tmp_db.events(limit=5, text="SLIPPAGE")]
    tmp_db.delete_events(gone)                                   # journal retention
    with tmp_db.conn() as c:                                     # a line's date moved (the tests' own helper does it)
        c.execute("UPDATE events SET ts = ? WHERE id = (SELECT MIN(id) FROM events WHERE message LIKE '%ENTER BUY%')",
                  (f"{_day(20)}T10:00:00",))
    for kw in QUERIES:
        assert tmp_db.events_containing(TEXTS, limit=20000, **kw) == _plain(tmp_db, 20000, **kw), kw
    with tmp_db.conn() as c:                                     # as after restoring an older copy
        c.execute("DELETE FROM events")
        c.execute("DELETE FROM sqlite_sequence WHERE name = 'events'")
    _line(tmp_db, f"{_day(0)}T10:00:00", ENTER_OLD)
    assert tmp_db.events_containing(TEXTS, limit=20000) == _plain(tmp_db, 20000)


def test_lines_retention_removed_are_forgotten(tmp_db):
    _fill_days(tmp_db, 0, 4)
    tmp_db.events_containing(TEXTS, limit=20000)
    tmp_db.delete_events([e["id"] for e in tmp_db.events(limit=100000, date_to=_day(1))])   # the oldest two days
    _fill_days(tmp_db, 4, 5)
    assert tmp_db.events_containing(TEXTS, limit=20000) == _plain(tmp_db, 20000)
    low = min(e["id"] for e in tmp_db.events(limit=100000))
    kept = [i for x in tmp_db._containing[TEXTS][1] for i in x]
    assert kept and min(kept) >= low


def test_a_text_with_like_wildcards_matches_only_itself(tmp_db):
    _line(tmp_db, f"{_day(0)}T10:00:00", "fill at 50%_off")
    _line(tmp_db, f"{_day(0)}T10:00:01", "fill at 50 off")
    texts = ("50%_", "SLIPPAGE")
    got = tmp_db.events_containing(texts, limit=10)
    assert got == [tmp_db.events(limit=10, text=t) for t in texts] and len(got[0]) == 1


def test_common_texts_are_searched_as_before_from_then_on(tmp_db, monkeypatch):
    _fill_days(tmp_db, 0, 3)
    monkeypatch.setattr(dbmod, "CONTAINING_MAX_IDS", 5)
    assert tmp_db.events_containing(TEXTS, limit=20000) == _plain(tmp_db, 20000)
    assert tmp_db._containing[TEXTS][1] is None                  # no ids kept
    _fill_days(tmp_db, 3, 5)
    for kw in QUERIES:
        got, sql = _traced(tmp_db, limit=50, **kw)
        assert got == _plain(tmp_db, 50, **kw), kw
        assert not [q for q in sql if " AND id <= " in q], sql   # the journal is not read again to remember


def test_the_slippage_report_is_unchanged(tmp_db):
    _fill_days(tmp_db, 0, 6)
    trades = [{"id": 1, "session_date": _day(2), "algo_id": "og", "mode": "live", "tsym": "NIFTY22DEC2625550CE",
               "strike": 25550, "side": "CE", "entry_prem": 204.10, "exit_prem": 253.78},
              {"id": 2, "session_date": _day(3), "algo_id": "paper", "mode": "paper", "tsym": "NIFTY22DEC2625550CE",
               "strike": 25550, "side": "CE", "entry_prem": 204.10, "exit_prem": 253.78}]
    for algo, lo, hi in ((None, _day(0), _day(9)), ("og", _day(1), _day(4)), ("paper", _day(3), _day(3))):
        kw = {"algo_id": algo, "date_from": lo, "date_to": hi, "limit": 20000}
        before = slippage.rows_from(tmp_db.events(text="SLIPPAGE", **kw) + tmp_db.events(text="ENTER BUY", **kw), trades)
        got = slippage.report(tmp_db, algo, lo, hi, trades)
        assert got["rows"] == before and got["rows"], (algo, lo, hi)
        assert got["summary"] == slippage.summarise(before)


def test_the_next_process_reads_only_what_is_new(tmp_db):
    """Every restart of the desk's service searched the whole journal again for the first page that asks."""
    _fill_days(tmp_db, 0, 3)
    tmp_db.events_containing(TEXTS, limit=20000)
    top = max(e["id"] for e in tmp_db.events(limit=20000))
    tmp_db.keep_searches()

    second = dbmod.Database(tmp_db.path)
    got, sql = _traced(second)
    assert got == _plain(tmp_db, 200) and not [q for q in sql if "LIKE" in q]
    _fill_days(second, 3, 5)
    got, sql = _traced(second)
    searches = [q for q in sql if "LIKE" in q]
    assert got == _plain(tmp_db, 200) and len(searches) == 1 and f"id > {top} " in searches[0]
    for kw in QUERIES:
        assert second.events_containing(TEXTS, limit=20000, **kw) == _plain(tmp_db, 20000, **kw), kw

    third = dbmod.Database(tmp_db.path)                 # one that never asks does not lose it for the next
    third.newest_event_containing("og", "spot")
    third.keep_searches()
    assert not [q for q in _traced(dbmod.Database(tmp_db.path))[1] if "LIKE" in q and f"id > {top} " not in q]
