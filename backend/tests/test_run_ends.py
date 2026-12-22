"""Every run gets its end, over an API restart too (app/supervisor.py).

An API that started again took the running program over without the record of its run. The run then had no end: it
counted as running ever since, in the uptime and as a full paper session each later day (three of them are the
rule before real money), and the program's crash was a quiet line in the journal."""

from __future__ import annotations

import os
import signal
import time
from datetime import datetime, timedelta

import pytest

from tests.test_after_a_crash import SOURCE
from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fleet is a fixture)


@pytest.fixture
def running(fleet, tmp_db):  # noqa: F811
    """A program that is running, and an alert channel."""
    from app import notify
    from app.supervisor import Supervisor

    register(tmp_db, "og", SOURCE)
    assert fleet.start("og")["ok"] is True
    old = fleet.get("og")
    assert wait_for(lambda: old.outfile.stat().st_size > 0)

    class Running:
        db = tmp_db
        pid = old.state.pid
        phone: list = []
        notifier = notify.Notifier(tmp_db, sender=lambda *a, **k: Running.phone.append(a), fleet=fleet)

        def api_restarts(self):
            fleet._sups["og"] = Supervisor(tmp_db, algo_id="og")
            return fleet.get("og")

        def kill(self, sig=signal.SIGKILL):
            os.kill(self.pid, sig)
            assert wait_for(lambda: old.proc.poll() is not None)

        def run(self):
            return tmp_db.recent_runs(1, algo_id="og")[0]

        def alerts(self):
            self.notifier.tick()
            return [(title, kind, level) for title, _text, kind, level in self.phone]

        def line(self):
            return next((e["level"], e["message"]) for e in tmp_db.events(50) if "engine stopped" in e["message"])

    r = Running()
    r.alerts()
    return r


def test_a_program_taken_over_gets_its_end_and_a_crash_is_told(running):
    sup = running.api_restarts()
    assert sup.state.adopted and sup.state.run_id == running.run()["id"]
    running.kill()
    sup.refresh()
    assert running.run()["stopped_ts"] and "was gone" in running.run()["reason"]
    level, text = running.line()
    assert level == "error" and "exit unknown" in text and text.endswith("last output: up")
    assert running.alerts() == [("Engine ended, reason unknown", "ended", "critical")]
    assert "started again at once. Look in Angel for an open trade" in running.phone[0][1]


def test_one_that_ended_while_the_api_was_down_is_told_too(running):
    os.utime(running.db.path.parent, None)
    running.kill()
    sup = running.api_restarts()
    assert not sup.state.running
    run = running.run()
    assert "ended while the API was down" in run["reason"]
    last_output = datetime.fromtimestamp(sup.outfile.stat().st_mtime)
    assert abs((datetime.fromisoformat(run["stopped_ts"]) - datetime.fromisoformat(run["started_ts"])).total_seconds()) < 5
    assert last_output is not None
    assert running.alerts() == [("Engine ended, reason unknown", "ended", "critical")]
    again = running.api_restarts()                                          # said once
    assert not again.state.running and len(running.alerts()) == 1


@pytest.mark.parametrize("seen", [True, False], ids=["the new API saw it end", "it ended while the API was down"])
def test_a_stop_asked_of_the_api_before_is_no_crash(running, seen):
    sup = running.api_restarts()
    running.db.kv_set(sup._asked_key, {"pid": running.pid, "ts": time.time()})     # told, and the API went away
    if seen:
        sup = running.api_restarts()
    running.kill(signal.SIGINT)
    if not seen:
        sup = running.api_restarts()
    sup.refresh()
    assert running.run()["reason"].startswith("stopped on request (before the API restarted)")
    assert running.line()[0] == "info" and running.alerts() == []


def test_old_runs_without_an_end_are_closed_and_count_for_their_own_day(tmp_db):
    from app import paper_first, reliability
    from app.supervisor import Supervisor

    register(tmp_db, "og", SOURCE)
    vid = tmp_db.algo("og")["active_version"]
    starts = ["2026-12-14T09:05:00", "2026-12-15T09:05:00", "2026-12-15T11:00:00", "2026-12-17T16:00:00"]
    with tmp_db.conn() as c:
        c.execute("UPDATE algo_versions SET created_ts = '2026-12-13T10:00:00'")
    for i, at in enumerate(starts):
        rid = tmp_db.start_run(4_000_000 + i, "paper", "schedule", algo_id="og", version_id=vid)
        with tmp_db.conn() as c:
            c.execute("UPDATE engine_runs SET started_ts = ? WHERE id = ?", (at, rid))
    a_week_later = datetime(2026, 12, 21, 16, 0)
    Supervisor(tmp_db, algo_id="og")                                        # the API starts
    ends = [r["stopped_ts"] for r in reversed(tmp_db.recent_runs(9, algo_id="og"))]
    assert ends == ["2026-12-14T15:30:00", "2026-12-15T11:00:00", "2026-12-15T15:30:00", "2026-12-17T16:00:00"]
    assert paper_first.by_version(tmp_db, "og", now=a_week_later)[vid]["paper_days"] == ["2026-12-14", "2026-12-15"]
    days = {d["date"] for d in reliability.uptime(tmp_db.recent_runs(9), "og", now=a_week_later)["daily"]}
    assert days == {"2026-12-14", "2026-12-15"}


def test_a_day_nse_was_shut_is_no_paper_session(tmp_db):
    from app import paper_first

    register(tmp_db, "og", SOURCE)
    vid = tmp_db.algo("og")["active_version"]
    saturday = datetime(2026, 12, 19, 9, 5)
    with tmp_db.conn() as c:
        c.execute("UPDATE algo_versions SET created_ts = '2026-12-13T10:00:00'")
    for n in (-1, 0):                                                       # Friday and Saturday
        at = saturday + timedelta(days=n)
        rid = tmp_db.start_run(1, "paper", "manual:op", algo_id="og", version_id=vid)
        tmp_db.end_run(rid, 0, "process exited", at=(at + timedelta(hours=6)).isoformat())
        with tmp_db.conn() as c:
            c.execute("UPDATE engine_runs SET started_ts = ? WHERE id = ?", (at.isoformat(), rid))
    assert paper_first.by_version(tmp_db, "og", now=datetime(2026, 12, 21))[vid]["paper_days"] == ["2026-12-18"]
