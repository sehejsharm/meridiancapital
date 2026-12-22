"""A program that ends while the API is down is said, and its run is closed (F15, docs/RISK_REGISTER.md).

A restart of the server kills a program without letting it sell. The API came back, found the process gone and
dropped its pidfile without a word: no journal line, no alert, and a run that stayed open in the history. An open
run counts as running, so later days counted as uptime and as full paper sessions.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from app import notify, paper_first, reliability
from app import supervisor as supervisor_mod
from app.program_status import program_snapshot
from app.supervisor import Supervisor
from shared.db import snapshot_key

GONE = 4_000_000                 # above any pid this system gives out
HELD = {"tsym": "NIFTY29DEC2625500CE", "right": "CE", "strike": 25500, "qty": 65, "lots": 1, "entry": 150.0}


@pytest.fixture
def left(tmp_db, tmp_path, monkeypatch):
    """A run on record, its pidfile and its last status, with the process gone."""
    pidfile = tmp_path / "engine-og.pid"
    monkeypatch.setattr(supervisor_mod, "pidfile_for", lambda algo_id: pidfile)
    monkeypatch.setattr(supervisor_mod, "outfile_for", lambda algo_id: tmp_path / "engine-og.out")
    monkeypatch.setattr(supervisor_mod, "_boot_time", lambda: None)

    def leave(mode="live", position=None, status=True, stopping=None, pid=GONE):
        tmp_db.upsert_algo("og", "ganesh (21)")
        tmp_db.set_algo_fields("og", mode=mode)
        rid = tmp_db.start_run(pid, mode, "scheduler", algo_id="og")
        with tmp_db.conn() as c:
            c.execute("UPDATE engine_runs SET started_ts='2026-12-21T09:05:00' WHERE id=?", (rid,))
        pidfile.write_text(str(pid))
        import os

        os.utime(pidfile, (1782012900, 1782012900))        # long before the status below
        if status:
            raw = {"ts": "2026-12-21T11:42:10", "pid": pid, "equity": 45000.0, "day_pnl": 0.0, "position": position}
            tmp_db.kv_set(snapshot_key("og"), program_snapshot(raw, name="og", mode=mode, pid=pid))
        if stopping:
            pidfile.with_suffix(".stopping").write_text(stopping)
        return rid

    return leave


def _lines(db):
    return [e for e in db.events(limit=20, algo_id="og") if e["source"] == "supervisor"]


def _run(db, rid):
    with db.conn() as c:
        return dict(c.execute("SELECT * FROM engine_runs WHERE id=?", (rid,)).fetchone())


def test_a_program_killed_with_a_trade_open_is_said_and_is_urgent(tmp_db, left):
    rid = left(position=HELD)
    sup = Supervisor(tmp_db, algo_id="og")
    assert sup.state.running is False
    line, = _lines(tmp_db)
    assert line["level"] == "error" and "it ended while the API was down" in line["message"]
    assert "2026-12-21 11:42:10" in line["message"] and "holding NIFTY29DEC2625500CE (65 qty)" in line["message"]
    assert notify.classify(line) == ("vanished", "critical")
    run = _run(tmp_db, rid)
    assert run["stopped_ts"] == "2026-12-21T11:42:10", "it ended when it was last heard from, not now"
    assert not sup.pidfile.exists()
    Supervisor(tmp_db, algo_id="og")
    assert len(_lines(tmp_db)) == 1, "said once"


def test_a_restart_of_the_server_is_named_as_the_reason(tmp_db, left, monkeypatch):
    left(position=HELD)
    booted = datetime.fromisoformat("2026-12-21T11:44:30+05:30").timestamp()
    monkeypatch.setattr(supervisor_mod, "_boot_time", lambda: booted)
    Supervisor(tmp_db, algo_id="og")
    assert "this server restarted at 11:44:30" in _lines(tmp_db)[0]["message"]


@pytest.mark.parametrize("mode,position,status,want", [
    ("live", None, True, ("vanished", "warn")),
    ("live", None, False, ("vanished", "critical")),       # no status from it: what it held is not known
    ("paper", HELD, True, ("vanished", "warn")),
])
def test_how_urgent_depends_on_what_it_held(tmp_db, left, mode, position, status, want):
    left(mode=mode, position=position, status=status)
    Supervisor(tmp_db, algo_id="og")
    assert notify.classify(_lines(tmp_db)[0]) == want


def test_a_stop_that_finished_while_the_api_was_down_is_not_an_alarm(tmp_db, left):
    left(position=None, stopping='{"pid": %d, "asked_ts": 1, "reason": "manual:op", "grace_until": 0}' % GONE)
    Supervisor(tmp_db, algo_id="og")
    line, = _lines(tmp_db)
    assert line["level"] == "info" and "stopped on request (manual:op)" in line["message"]
    assert notify.classify(line) is None


def test_an_adopted_run_ends_in_the_history_when_the_program_does(tmp_db, left, monkeypatch):
    """After an API restart the run's row was no longer known, so its end was never written."""
    rid = left(position=None)
    alive = {"yes": True}
    monkeypatch.setattr(supervisor_mod, "_alive", lambda pid: alive["yes"])
    monkeypatch.setattr(supervisor_mod, "_is_engine", lambda pid: True)
    sup = Supervisor(tmp_db, algo_id="og")
    assert sup.state.running and sup.state.run_id == rid
    alive["yes"] = False
    sup.refresh()
    run = _run(tmp_db, rid)
    assert run["stopped_ts"] and "disappeared" in run["reason"]


def test_runs_left_open_before_this_are_closed_on_their_own_day(tmp_db, left, monkeypatch):
    """Rows from earlier API restarts: each ends when the next one began, or at that day's close."""
    first, second = left(pid=11), left(pid=12)
    with tmp_db.conn() as c:
        c.execute("UPDATE engine_runs SET started_ts='2026-12-15T09:05:00' WHERE id=?", (first,))
        c.execute("UPDATE engine_runs SET started_ts='2026-12-15T10:20:00' WHERE id=?", (second,))
    now = datetime(2026, 12, 21, 16, 0)
    monkeypatch.setattr(reliability, "_now", lambda: now)

    def full_days():
        with tmp_db.conn() as c:
            c.execute("UPDATE engine_runs SET version_id=1")
        return paper_first.by_version(tmp_db, "og", now)[1]["live_days"]

    before = full_days()
    (supervisor_mod.pidfile_for("og")).unlink()
    Supervisor(tmp_db, algo_id="og")
    assert _run(tmp_db, first)["stopped_ts"] == "2026-12-15T10:20:00"
    assert _run(tmp_db, second)["stopped_ts"] == "2026-12-15T15:30:00"
    assert before > full_days() == 1, "one day's runs had counted as every day since"
    assert _lines(tmp_db) == [], "old rows are tidied, not alarmed about"
