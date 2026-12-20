"""A long period of the journal reads its newest lines first (Database.events with a date range).

The Reports page asks for the whole history's newest 2,000 lines. Through the ts index that meant sorting a
year of journal (about 1M lines) for them: 400 ms of the page's 685 ms (measured 20 Dec 2026). The newest
lines are read first now; when enough of them match they are the answer exactly, otherwise the ts index
answers as before. Every case here must give exactly what the plain query gives.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from shared import db as dbmod

START = date(2026, 9, 1)


def _journal(db, days=60, per_day=200):
    rows = []
    for d in range(days):
        day = (START + timedelta(days=d)).isoformat()
        for i in range(per_day):
            algo = "og" if i % 3 else "paper"
            level = "error" if i % 97 == 0 else "info"
            etype = "order.placed" if i % 50 == 0 else "program.output"
            fp = f"f{i % 5}" if etype == "program.output" else None      # repeats collapse; orders never do
            rows.append((f"{day}T{9 + i // 60:02d}:{i % 60:02d}:00", level, "program", f"line {d}/{i}", algo, etype, fp))
    # Written last, dated early: as after the clock was set back. Ids and dates need not agree.
    for i in range(30):
        rows.append((f"{(START + timedelta(days=10)).isoformat()}T12:00:{i:02d}", "error", "program",
                     f"late line {i}", "og", "program.output", "late"))
    with db.conn() as c:
        c.executemany("INSERT INTO events(ts, level, source, message, algo_id, type, fp) VALUES(?,?,?,?,?,?,?)", rows)


def _plain(db, limit, **kw):
    """The plain query, without any steering of the planner."""
    where, args = db._event_where(**kw)
    where = [w.replace("+algo_id", "algo_id") for w in where]
    sql = "SELECT id FROM events" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?"
    with db.conn() as c:
        return [r[0] for r in c.execute(sql, [*args, limit])]


LAST = (START + timedelta(days=59)).isoformat()
PERIODS = [
    {"date_from": START.isoformat(), "date_to": LAST},                                  # the whole history
    {"date_from": (START + timedelta(days=45)).isoformat(), "date_to": LAST},           # the last fortnight
    {"date_from": (START + timedelta(days=5)).isoformat(),
     "date_to": (START + timedelta(days=20)).isoformat()},                              # long ago
    {"date_to": LAST},                                                                  # no start
    {"date_from": (START + timedelta(days=50)).isoformat()},                            # no end
    {"date_from": (START + timedelta(days=58)).isoformat(), "date_to": LAST},           # short: the ts index
]
FILTERS = [{}, {"algo_id": "og"}, {"levels": ["error"]}, {"types": ["order"]}, {"text": "late line"},
           {"algo_id": "paper", "levels": ["error"]}]


@pytest.mark.parametrize("period", PERIODS)
def test_every_period_filter_and_limit_matches_the_plain_query(tmp_db, period):
    _journal(tmp_db)
    for filt in FILTERS:
        for limit in (1, 7, 200, 2000, 50_000):
            got = [e["id"] for e in tmp_db.events(limit=limit, **period, **filt)]
            assert got == _plain(tmp_db, limit, **period, **filt), (period, filt, limit)


def test_the_whole_history_is_answered_from_the_newest_lines(tmp_db):
    _journal(tmp_db)
    sql: list[str] = []
    with tmp_db.conn() as c:
        c.set_trace_callback(sql.append)
    try:
        got = tmp_db.events(limit=2000, date_from=START.isoformat(), date_to=LAST)
    finally:
        with tmp_db.conn() as c:
            c.set_trace_callback(None)
    assert len(got) == 2000
    assert len(sql) == 1 and "ORDER BY id DESC LIMIT 20000)" in sql[0], sql    # one read, no sort of the period


def test_a_period_whose_lines_are_not_among_the_newest_falls_back(tmp_db, monkeypatch):
    _journal(tmp_db)
    monkeypatch.setattr(dbmod, "NEWEST_FIRST_MIN_ROWS", 100)
    period = {"date_from": (START + timedelta(days=5)).isoformat(), "date_to": (START + timedelta(days=20)).isoformat()}
    got = [e["id"] for e in tmp_db.events(limit=500, **period)]
    assert got == _plain(tmp_db, 500, **period) and len(got) == 500


def test_span_of_a_period():
    assert dbmod._span_days("2026-11-01", "2026-11-01") == 1
    assert dbmod._span_days("2026-11-01", "2026-11-30") == 30
    assert dbmod._span_days(None, "2026-11-30") > 10_000


def test_one_algorithms_day_is_read_from_the_ts_index(tmp_db):
    """Offered algo_id's index, the planner walked every line the algorithm ever wrote for one day's
    (176 ms for a trade's detail a year in, against 6 ms)."""
    _journal(tmp_db, days=3)
    for kw in ({"day": LAST}, {"date_from": START.isoformat(), "date_to": LAST}):
        where, args = tmp_db._event_where(algo_id="og", **kw)
        sql = "SELECT id FROM events WHERE " + " AND ".join(where) + " ORDER BY id DESC LIMIT ?"
        with tmp_db.conn() as c:
            plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + sql, [*args, 4000]))
        assert "idx_events_ts" in plan and "idx_events_algo" not in plan, (kw, plan)
    for day in ((START + timedelta(days=d)).isoformat() for d in range(3)):
        got = [e["id"] for e in tmp_db.events(limit=4000, algo_id="og", day=day)]
        assert got == _plain(tmp_db, 4000, algo_id="og", day=day) and got


def test_the_reliability_pages_journal_read_uses_the_ts_index(tmp_db):
    from app import reliability

    _journal(tmp_db, days=5)
    since = (START + timedelta(days=2)).isoformat()
    for algo in (None, "og"):
        got = reliability.journal_since(tmp_db, since, algo)
        with tmp_db.conn() as c:
            want = [dict(r) for r in c.execute(
                "SELECT id, ts, level, source, message, algo_id FROM events WHERE ts >= ? "
                "AND (level IN ('warn','error','critical') OR message LIKE '%differ by up to%')"
                + (" AND algo_id = ?" if algo else "") + " ORDER BY id", [since, *([algo] if algo else [])])]
        assert got == want and got
    sql: list[str] = []
    with tmp_db.conn() as c:
        c.set_trace_callback(sql.append)
    try:
        reliability.journal_since(tmp_db, since, "og")
    finally:
        with tmp_db.conn() as c:
            c.set_trace_callback(None)
        with tmp_db.conn() as c:
            plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN " + sql[0]))
    assert "idx_events_ts" in plan, plan


GROUP_PERIODS = PERIODS[:5]


@pytest.mark.parametrize("period", GROUP_PERIODS)
def test_collapsed_groups_match_the_full_grouping(tmp_db, monkeypatch, period):
    """Grouped from the newest lines (thresholds lowered to reach that path on a small journal) and grouped
    over the whole period give the same groups, counts, first lines and order."""
    _journal(tmp_db)
    monkeypatch.setattr(dbmod, "GROUPS_NEWEST_FIRST_MIN_ROWS", 400)
    for filt in FILTERS:
        for limit in (1, 5, 50, 300):
            monkeypatch.setattr(dbmod, "GROUPS_NEWEST_FIRST_MIN_DAYS", 3)
            got = tmp_db.event_groups(limit=limit, **period, **filt)
            monkeypatch.setattr(dbmod, "GROUPS_NEWEST_FIRST_MIN_DAYS", 10**9)
            want = tmp_db.event_groups(limit=limit, **period, **filt)
            assert got == want, (period, filt, limit)


def test_a_late_line_dated_long_ago_keeps_its_days_count(tmp_db):
    _journal(tmp_db)
    groups = tmp_db.event_groups(limit=200, date_from=START.isoformat(), date_to=LAST)
    late = groups[0]                    # the newest ids, dated day 10: first, counted over its own day
    assert late["fp"] == "late" and late["count"] == 30 and late["first_ts"].startswith((START + timedelta(days=10)).isoformat())


def test_a_year_of_groups_is_read_from_the_newest_lines(tmp_db):
    _journal(tmp_db)
    sql: list[str] = []
    with tmp_db.conn() as c:
        c.set_trace_callback(sql.append)
    try:
        tmp_db.event_groups(limit=200, date_from=START.isoformat(), date_to=LAST)
    finally:
        with tmp_db.conn() as c:
            c.set_trace_callback(None)
    grouped = [q for q in sql if "GROUP BY" in q]
    assert len(grouped) == 2 and "ORDER BY id DESC LIMIT 50000)" in grouped[0], grouped
    # The exact counts are read over the picked groups' days only: from day 10 (the late lines' group), not
    # from the period's start.
    assert f"ts >= '{(START + timedelta(days=10)).isoformat()}'" in grouped[1]
    assert f"ts >= '{START.isoformat()}'" not in grouped[1]


def test_a_rare_text_over_a_long_period_reads_a_bounded_window_first(tmp_db, monkeypatch):
    """Reports asks for every SLIPPAGE line of the period (20,000 at most): too few among the newest lines,
    so the ts index answers; the window read first is capped, not ten times the 20,000 asked for."""
    _journal(tmp_db)
    monkeypatch.setattr(dbmod, "NEWEST_FIRST_MAX_ROWS", 3000)
    sql: list[str] = []
    with tmp_db.conn() as c:
        c.set_trace_callback(sql.append)
    try:
        got = [e["id"] for e in tmp_db.events(limit=20000, text="late line", date_from=START.isoformat(), date_to=LAST)]
    finally:
        with tmp_db.conn() as c:
            c.set_trace_callback(None)
    assert got == _plain(tmp_db, 20000, text="late line", date_from=START.isoformat(), date_to=LAST) and len(got) == 30
    assert "ORDER BY id DESC LIMIT 3000)" in sql[0], sql[0]
