"""An armed program that ended with an error, with the real scheduler, fleet and supervisor (app/scheduler.py).

It was never started again, though the journal counted five attempts and the documents promised it, that day or any
later one; the operator's own Start was refused meanwhile; and nothing said that it stayed down. It is started again
now (tests/test_crash_restart.py too), or waits for a person: the server's setting decides."""

from __future__ import annotations

import os
import signal
import time

import pytest

from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fleet is a fixture)

SOURCE = '''import argparse, time
ap = argparse.ArgumentParser()
ap.add_argument("--paper", action="store_true")
ap.add_argument("--live", action="store_true")
ap.parse_args()
if __name__ == "__main__":
    print("up", flush=True)
    while True:
        time.sleep(0.05)
'''


class Clock:
    """The desk's own clock, moved by the test. The programs run in real time."""

    ahead = 0.0

    def __getattr__(self, name):
        return getattr(time, name)

    def time(self):
        return time.time() + self.ahead


@pytest.fixture
def desk(fleet, tmp_db, monkeypatch):  # noqa: F811
    from datetime import datetime, timedelta

    from app import notify, scheduler, supervisor
    from app.supervisor import Supervisor

    clock = Clock()
    noon = datetime(2026, 12, 14, 12, 0)                            # a Monday; Clock.ahead moves the desk's day along
    started = time.time()
    monkeypatch.setattr(supervisor, "time", clock)
    monkeypatch.setattr(scheduler, "time", clock)
    now = lambda: noon + timedelta(seconds=clock.time() - started)  # noqa: E731
    monkeypatch.setattr(scheduler, "now_ist", now)
    monkeypatch.setattr(scheduler, "ended_day", lambda ts: (noon + timedelta(seconds=ts - started)).date())
    register(tmp_db, "og", SOURCE)
    tmp_db.set_algo_fields("og", enabled=1)

    class Desk:
        sup = fleet.get("og")
        sched = scheduler.Scheduler(tmp_db, Supervisor(tmp_db), fleet=fleet)
        phone: list = []

        def tick(self, seconds=scheduler.TICK_SECONDS):
            clock.ahead += seconds
            self.sched.tick_fleet(want=True)
            return self.sup.state.running

        def crash(self, how=signal.SIGKILL):
            time.sleep(0.3)                                         # Python itself is up
            os.kill(self.sup.state.pid, how)
            assert wait_for(lambda: self.sup.refresh() or not self.sup.state.running)

        def next_morning(self):
            self.sched.tick_fleet(want=False)
            return self.tick(24 * 3600)

        def said(self, words):
            return [e["level"] for e in tmp_db.events(200) if words in e["message"]]

    d = Desk()
    d.phone = []
    d.notifier = notify.Notifier(tmp_db, sender=lambda *a, **k: d.phone.append(a), fleet=fleet)
    d.notifier.tick()
    assert d.tick(0) is True
    return d


# ── switched off (MERIDIAN_RESTART_AFTER_CRASH=0): it waits for a person ──────
@pytest.fixture
def waits(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "restart_after_crash", False)


def test_it_waits_for_a_person_and_says_so(desk, waits):
    desk.crash()
    assert not any(desk.tick() for _ in range(12))
    assert desk.said("is armed but NOT RUNNING: it ended with an error (exit -9) and is not started again by itself") == ["warn"]
    assert not desk.said("starting") and not desk.said("restarting")
    desk.notifier.tick()
    assert [t for t, *_ in desk.phone] == ["Engine crashed"], "once, with what to do"
    assert "NOT started again by itself. Look in Angel for an open trade, then press Start" in desk.phone[0][1]


def test_a_stop_that_had_to_be_forced_is_no_crash(desk, waits, fleet):  # noqa: F811
    """A program that hangs at the session's end is killed: the next morning it was taken for one that had crashed."""
    fleet.stop("og", reason="session ended", force=True, manual=False)
    desk.sup.state.last_exit_code = -9
    assert desk.next_morning() is True


@pytest.mark.parametrize("by_itself", [True, False])
def test_the_operators_own_start_is_never_refused_for_it(desk, fleet, monkeypatch, by_itself):  # noqa: F811
    from app.config import settings

    monkeypatch.setattr(settings, "restart_after_crash", by_itself)
    desk.crash()
    desk.tick()
    assert fleet.start("og", trigger="manual:op")["ok"] is True
    assert desk.tick() is True


def test_the_next_morning_the_phone_says_that_it_is_down(desk, waits):
    desk.crash()
    desk.tick()
    desk.notifier.tick()
    desk.phone.clear()
    assert desk.next_morning() is False
    assert not any(desk.tick() for _ in range(12))
    desk.notifier.tick()
    assert [(t, level) for t, _text, _kind, level in desk.phone] == [("NOT RUNNING", "critical")], "once a day"
    assert "'og' is armed but NOT RUNNING: it ended with an error (exit -9)" in desk.phone[0][1]
    assert desk.next_morning() is False
    assert not any(desk.tick() for _ in range(4))
    desk.notifier.tick()
    assert len(desk.phone) == 2


def test_an_armed_program_that_may_not_start_is_reported_too(desk, fleet, tmp_db, monkeypatch):  # noqa: F811
    desk.crash(signal.SIGTERM)
    desk.sup.state.last_exit_code = 0
    monkeypatch.setattr(fleet, "start", lambda *a, **k: {"ok": False, "detail": "another one is trading real money"})
    assert not any(desk.tick() for _ in range(6))
    assert desk.said("'og' is armed but NOT RUNNING: another one is trading real money") == ["critical"]


# ── started again by itself ──────────────────────────────────────────────────
@pytest.fixture
def restarts(monkeypatch):
    from app.config import settings

    assert settings.restart_after_crash, "as it is unless the server's settings say otherwise"
    monkeypatch.setattr(settings, "max_restarts_per_session", 2)


def test_it_comes_back_after_the_wait_and_so_often_a_day(desk, restarts):
    desk.crash()
    assert desk.tick(15) is False and "starting again in 30 s" in desk.sched.fleet_decisions["og"]
    assert desk.tick(15) is False and desk.tick(16) is True
    assert desk.said("is down mid-session (exit -9) — restarting in 30 s (attempt 1 of 2)") == ["warn"]
    desk.notifier.tick()
    assert [t for t, *_ in desk.phone] == ["Engine crashed"]
    assert "It is started again by itself after 30 s, 2 times a day at most" in desk.phone[0][1]
    desk.phone.clear()
    desk.crash()
    assert desk.tick() is False and desk.tick(31) is True
    desk.crash()
    assert not any(desk.tick() for _ in range(8))
    assert desk.said("it was restarted 2 times today and is not started again on its own") == ["critical"]
    desk.notifier.tick()
    assert ("NOT RUNNING", "critical") in [(t, level) for t, _text, _kind, level in desk.phone], \
        "the phone was told that it would come back"
    assert desk.next_morning() is True, "a new day"


def test_a_refused_start_does_not_use_up_the_days_restarts(desk, restarts, fleet, monkeypatch):  # noqa: F811
    desk.crash()
    start = fleet.start
    monkeypatch.setattr(fleet, "start", lambda *a, **k: {"ok": False, "detail": "another one is trading real money"})
    assert not any(desk.tick() for _ in range(9))
    assert desk.said("'og' is armed but NOT RUNNING: another one is trading real money") == ["critical"]
    monkeypatch.setattr(fleet, "start", start)
    assert desk.tick() is True and desk.sup.state.restarts_this_session == 1


def test_the_status_says_how_often_it_would_come_back(desk, restarts, monkeypatch):
    from app.config import settings

    assert desk.sched.status()["max_restarts_per_session"] == 2
    monkeypatch.setattr(settings, "restart_after_crash", False)
    assert desk.sched.status()["max_restarts_per_session"] == 0
