"""A program that dies in the session is started again (F31, docs/RISK_REGISTER.md).

The scheduler wrote "restarting (attempt 1)" and never did: on every tick it counted the crash again, which
began the wait again, and the start that followed was refused for that wait. Five ticks later the budget was
gone, for that day and for the next morning. The tests in tests/test_autostart.py use a stand-in supervisor
that has no wait, so they passed. These run real processes through the real fleet and supervisor.
"""

from __future__ import annotations

import os
import signal
import time

import pytest

from app.config import settings
from app.scheduler import Scheduler
from app.supervisor import Supervisor
from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fleet is a fixture)

RUNS = '''#!/usr/bin/env python3
import argparse, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.parse_args()
    with open(os.path.join(HERE, "starts"), "a") as f:
        f.write("x")
    if DIES:
        sys.exit("cannot log in to Angel One")
    try:
        while True:
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
'''
LIVES, DIES = RUNS.replace("if DIES", "if False"), RUNS.replace("if DIES", "if True")


@pytest.fixture
def desk(fleet, tmp_db, monkeypatch):  # noqa: F811
    """An armed program, the scheduler, and how often the program has been started."""
    from app import programs

    monkeypatch.setattr(settings, "restart_backoff_sec", 1)

    class Desk:
        sched = Scheduler(tmp_db, Supervisor(tmp_db), fleet=fleet)
        warnings = staticmethod(lambda: [e["message"] for e in tmp_db.events(200) if e["source"] == "scheduler"])

        def put(self, source):
            register(tmp_db, "og", source)
            tmp_db.set_algo_fields("og", enabled=1)
            self.sup = fleet.get("og")
            self.tick()
            return self

        def starts(self):
            f = programs.program_path("og").parent / "starts"
            return len(f.read_text()) if f.exists() else 0

        def tick(self, want=True):
            self.sched.tick_fleet(want)

        def tick_until(self, cond, secs):
            end = time.time() + secs
            while time.time() < end and not cond():
                self.tick()
                time.sleep(0.05)               # much faster than the wait, as the real tick (15 s) is than 30 s
            return cond()

        def kill(self):
            assert wait_for(lambda: self.starts() >= 1)
            os.kill(self.sup.state.pid, signal.SIGKILL)
            assert wait_for(lambda: self.sup.refresh() or not self.sup.state.running)

    return Desk()


def test_a_killed_program_is_started_again_after_the_wait(desk):
    desk.put(LIVES).kill()
    died = time.time()
    assert desk.tick_until(lambda: desk.starts() == 2, 8.0), f"never started again: {desk.sched.fleet_decisions}"
    assert time.time() - died >= 0.9, "started again without the wait"
    assert desk.sup.state.running and desk.sup.state.restarts_this_session == 1
    said = desk.warnings()
    assert len(said) == 1 and "exit -9" in said[0] and "attempt 1 of 5" in said[0], said


def test_five_restarts_a_session_then_it_waits_for_a_person(desk, monkeypatch, fleet):  # noqa: F811
    monkeypatch.setattr(settings, "restart_backoff_sec", 0.2)
    desk.put(DIES)
    assert desk.tick_until(lambda: desk.sup.state.gave_up, 20.0)
    assert desk.starts() == 1 + settings.max_restarts_per_session
    for _ in range(12):
        desk.tick()
        time.sleep(0.05)
    assert desk.starts() == 6, "it went on past the budget"
    said = desk.warnings()
    assert len(said) == 6 and "press Start" in said[0], "one line a crash, and the last says what to do"
    assert "not restarting again today" in desk.sched.fleet_decisions["og"]
    # A person presses Start: that is a fresh budget.
    assert fleet.start("og", trigger="manual:op")["ok"] is True
    assert desk.tick_until(lambda: desk.starts() >= 8, 8.0)


def test_todays_crashes_do_not_keep_it_down_tomorrow(desk, monkeypatch):
    monkeypatch.setattr(settings, "restart_backoff_sec", 0.1)
    desk.put(DIES)
    assert desk.tick_until(lambda: desk.sup.state.gave_up, 20.0)
    desk.tick(want=False)                      # the session ends
    before = desk.starts()
    desk.tick()                                # the next morning
    assert wait_for(lambda: desk.starts() == before + 1), "a crash yesterday kept it down this morning"
    assert desk.sup.state.restarts_this_session == 0


def test_a_stop_that_had_to_be_forced_does_not_delay_the_next_morning(desk):
    """The session's end can end in a kill (a program that hangs). That is no crash of the next session."""
    desk.put(LIVES).kill()
    desk.tick(want=False)
    desk.tick()
    assert wait_for(lambda: desk.starts() == 2) and not desk.warnings()


def test_stop_pressed_during_the_wait_keeps_it_down(desk, fleet, tmp_db):  # noqa: F811
    desk.put(LIVES).kill()
    desk.tick()
    assert "starting again in" in desk.sched.fleet_decisions["og"]
    tmp_db.set_algo_fields("og", enabled=0)    # as the Stop route does
    fleet.stop("og", reason="manual:op")
    assert desk.tick_until(lambda: desk.starts() > 1, 2.0) is False
    assert not desk.sup.state.running


def test_the_desk_knows_when_a_restart_is_coming(desk, monkeypatch, tmp_db):
    """The alert for a trade left open waits for a restart that is due, and not for one that is not (trade_watch)."""
    from app import supervisor

    monkeypatch.setattr(settings, "restart_backoff_sec", 0.3)
    monkeypatch.setattr(supervisor, "RESTART_OVERDUE_SEC", 0.3)
    desk.put(LIVES)
    assert desk.sup.restart_due() is False                    # running
    desk.kill()
    assert desk.sup.restart_due() is False, "nobody has seen the crash yet"
    desk.tick()
    assert desk.sup.restart_due() is True
    time.sleep(0.7)
    assert desk.sup.restart_due() is False, "overdue"
    desk.tick(want=False)
    assert desk.sup.restart_due() is False, "the session is over"


def test_the_built_in_follows_the_same_rule(tmp_db, monkeypatch):
    """It shares the rule, and shared the fault."""
    monkeypatch.setattr(settings, "restart_backoff_sec", 0.3)
    sup = Supervisor(tmp_db)
    sched, started = Scheduler(tmp_db, sup), []
    sup.state.last_exit_code = 1
    monkeypatch.setattr("app.scheduler.should_be_running", lambda now, holidays: True)
    monkeypatch.setattr("app.scheduler.in_special_session", lambda now, specials: None)
    monkeypatch.setattr(sched, "_start_builtin",
                        lambda: started.append(time.time() >= sup.state.blocked_until) or {"ok": True})
    tmp_db.upsert_algo(sup.algo_id, "builtin", kind="builtin")
    tmp_db.set_algo_fields(sup.algo_id, enabled=1)
    sched.set_enabled(True)
    end = time.time() + 3.0
    while not started and time.time() < end:
        sched.tick()
        time.sleep(0.05)
    assert started == [True] and sup.state.restarts_this_session == 1
