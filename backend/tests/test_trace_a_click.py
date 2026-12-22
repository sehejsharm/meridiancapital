"""One click can be followed: the id its answer carries is on the API's log line, with what the click asked of
the database, and on the line of any statement that was slow. And the write-ahead file does not stay as large as
it once was."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time

import pytest

from app import telemetry
from shared import db_watch
from tests.test_api import auth, client  # noqa: F401
from tests.test_observability import _lines, access  # noqa: F401


@pytest.fixture
def slow_lines(monkeypatch):
    """What the service log is told about slow statements, every statement counting as slow."""
    monkeypatch.setattr(db_watch, "SLOW_MS", 0.0)
    monkeypatch.setattr(db_watch, "_told", {})
    seen: list[str] = []
    handler = logging.Handler()
    handler.emit = lambda record: seen.append(record.getMessage())
    db_watch.log.addHandler(handler)
    yield seen
    db_watch.log.removeHandler(handler)


def test_a_click_is_followed_to_its_statements(client, auth, access, slow_lines):  # noqa: F811
    r = client.get("/api/trades?limit=5", headers={**auth, "X-Request-ID": "click-0000-0001"})
    assert r.status_code == 200 and r.headers["X-Request-ID"] == "click-0000-0001"
    line = next(x for x in _lines(access) if x["request_id"] == "click-0000-0001")
    assert line["db_statements"] >= 1 and 0 < line["db_ms"] <= line["duration_ms"] + 5
    mine = [x for x in slow_lines if "request click-0000-0001" in x]
    assert any("FROM trades" in x for x in mine), slow_lines[:20]


def test_two_requests_at_once_are_told_apart(tmp_db):
    work = {name: db_watch.Work(name) for name in ("one", "two")}
    go = threading.Barrier(2)

    def ask(name, times):
        db_watch.request.set(work[name])
        go.wait()
        for _ in range(times):
            tmp_db.kv_get("x")

    threads = [threading.Thread(target=ask, args=a) for a in (("one", 20), ("two", 50))]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert (work["one"].statements, work["two"].statements) == (20, 50)


def test_reading_the_rows_counts_and_a_failed_statement_does_not_stop_the_clock(tmp_db):
    work = db_watch.Work("rows")
    token = db_watch.request.set(work)
    try:
        with tmp_db.conn() as c:
            for _row in c.execute("SELECT 1 UNION SELECT 2"):
                time.sleep(0.02)
        assert work.statements == 1 and work.ms >= 35
        with pytest.raises(sqlite3.OperationalError), tmp_db.conn() as c:
            c.execute("SELECT * FROM nothing_of_the_kind")
        tmp_db.kv_get("x")
        assert work.statements == 3
    finally:
        db_watch.request.reset(token)


def test_a_slow_statement_is_logged_without_its_values_and_not_over_and_over(tmp_db, slow_lines):
    for _ in range(5):
        with tmp_db.conn() as c:
            c.execute("SELECT value   FROM kv\n WHERE key=? AND value<>'it''s private'", ("also private",)).fetchall()
    found = [x for x in slow_lines if "FROM kv WHERE key=?" in x]
    assert len(found) == 1 and "request none" in found[0] and "private" not in found[0], found


def test_p99_and_the_reads_that_had_to_queue():
    t = [1000.0]
    m = telemetry.Metrics(clock=lambda: t[0])
    for ms in range(1, 1001):
        m.record("algos", 200, float(ms))
    assert m.slo()["read_queue"] == {"waited": 0, "turned_away": 0, "longest_ms": None}
    m.record_queued(120.0, False)
    m.record_queued(15_000.0, True)
    out = m.slo()
    assert 985 <= out["p99_ms"] <= 995 and out["p95_ms"] < out["p99_ms"] == out["groups"][0]["p99_ms"]
    assert out["read_queue"] == {"waited": 2, "turned_away": 1, "longest_ms": 15_000.0}
    t[0] += 3700
    assert m.slo()["read_queue"]["waited"] == 0
    assert json.dumps(out)


def test_a_read_that_queues_is_counted(client, auth, monkeypatch):  # noqa: F811
    from app import main

    monkeypatch.setattr(main, "READ_WAIT_SEC", 0.05)
    slots = main.app.state.read_slots
    held = 0
    while not slots.locked():
        client.portal.call(slots.acquire)
        held += 1
    try:
        before = telemetry.metrics.slo()["read_queue"]["turned_away"]
        assert client.get("/api/status", headers=auth).status_code == 503
        assert telemetry.metrics.slo()["read_queue"]["turned_away"] == before + 1
    finally:
        for _ in range(held):
            client.portal.call(slots.release)
    assert client.get("/api/status", headers=auth).status_code == 200


def test_the_write_ahead_file_is_cut_back_after_it_grew(tmp_db, monkeypatch):
    """A read that stays open while much is written makes it large, and it then stayed so for good."""
    from shared import db as shared_db

    monkeypatch.setattr(shared_db, "WAL_KEEP_BYTES", 1024 * 1024)
    db = shared_db.Database(tmp_db.path)
    wal = tmp_db.path.with_name(tmp_db.path.name + "-wal")
    reader = sqlite3.connect(tmp_db.path, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT count(*) FROM kv").fetchone()
    for n in range(60):
        db.kv_set(f"big{n % 3}", chr(65 + n % 26) * 200_000)      # new text each time: the same is not written
    grown = wal.stat().st_size
    assert grown > 8 * 1024 * 1024
    reader.execute("COMMIT")
    reader.close()
    for n in range(12):
        db.kv_set("big0", chr(97 + n) * 200_000)
    assert wal.stat().st_size < 3 * 1024 * 1024, (grown, wal.stat().st_size)
    assert db.kv_get("big0") == "l" * 200_000
