"""Loops with nothing to do rest instead of waking 50 times a second.

The live feed's hub (app/hub.py) checks for new data every 20 ms, and the program status follower
(app/program_output.py) looks at the running programs' status files every 20 ms and reads them on a
worker thread every 0.1 s. Both did so with no dashboard connected and no program running: about
130 ms of CPU a minute for each idle 50 Hz loop and 170 ms for the reads (measured 21 Dec 2026). The
API's own copy of the hub has no dashboards at all while the feed process is up. Now each rests
until there is something to do, and is as quick as before once there is.
"""

from __future__ import annotations

import asyncio
import contextlib
import time

from app import hub as hub_mod
from app import program_output
from app.program_output import ProgramOutput
from shared.db import K_SNAPSHOT
from tests.test_hub_heartbeat import FakeSocket


class CountingSet(set):
    """The hub's dashboards; counts how often the loop looks at them (once per wake-up)."""

    looks = 0

    def __len__(self):
        CountingSet.looks += 1
        return super().__len__()


def test_with_no_dashboard_the_hub_rests_and_a_connecting_one_wakes_it(tmp_db, monkeypatch):
    monkeypatch.setattr(hub_mod, "IDLE_CHECK_SECONDS", 30.0)     # only connect() can wake it here
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 30.0)
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 30.0)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    h.clients = CountingSet()
    ws = FakeSocket()

    async def scenario():
        await h.start()
        CountingSet.looks = 0
        await asyncio.sleep(0.5)
        idle_looks = CountingSet.looks
        await h.connect(ws)
        tmp_db.kv_set(K_SNAPSHOT, {"ts": "2026-12-21T10:00:00"})       # a commit, to be pushed
        for _ in range(50):
            if any(m["type"] == "snapshot" for m in ws.sent):
                break
            await asyncio.sleep(0.01)
        await h.stop()
        return idle_looks

    idle_looks = asyncio.run(scenario())
    assert idle_looks <= 2, f"the loop woke {idle_looks} times in 0.5 s with no one to send to (25 before)"
    assert [m["type"] for m in ws.sent][:1] == ["hello"]
    assert any(m["type"] == "snapshot" for m in ws.sent), "a dashboard that connects gets the next change at once"


def test_with_no_dashboard_the_hub_still_looks_now_and_then(tmp_db, monkeypatch):
    """A socket added without connect() (the tests do this) is still served, within IDLE_CHECK_SECONDS."""
    monkeypatch.setattr(hub_mod, "IDLE_CHECK_SECONDS", 0.1)
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 0.05)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    ws = FakeSocket()

    async def scenario():
        await h.start()
        await asyncio.sleep(0.05)
        h.clients.add(ws)
        for _ in range(100):
            if any(m["type"] == "ping" for m in ws.sent):
                break
            await asyncio.sleep(0.02)
        await h.stop()

    asyncio.run(scenario())
    assert any(m["type"] == "ping" for m in ws.sent)


def test_the_production_idle_check_is_short():
    assert hub_mod.IDLE_CHECK_SECONDS <= 1.0


def _follow(tmp_db, running, seconds, monkeypatch, poll=None):
    """Run the follower's loop for ``seconds`` with stand-ins for its two rounds; ``running()`` says which
    programs a round finds running. Returns (rounds of everything, status rounds, status-file checks)."""
    if poll is not None:
        monkeypatch.setattr(program_output, "POLL_SECONDS", poll)
    follower = ProgramOutput(tmp_db, fleet=None)
    calls = {"pump": 0, "status": 0, "checks": 0}

    def pump():
        calls["pump"] += 1
        follower._keep_watching(running())

    def publish_statuses():
        calls["status"] += 1
        follower._keep_watching(running())

    def status_files_changed():
        calls["checks"] += 1
        return False

    follower.pump, follower.publish_statuses = pump, publish_statuses
    follower.status_files_changed = status_files_changed

    async def scenario():
        task = asyncio.create_task(follower._loop())
        await asyncio.sleep(seconds)
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    return calls


def test_with_no_program_running_the_status_follower_rests_until_the_next_round(tmp_db, monkeypatch):
    calls = _follow(tmp_db, lambda: set(), 0.6, monkeypatch)
    assert calls["pump"] == 1, "the first round at once, the next after POLL_SECONDS"
    assert calls["status"] == 0, "no status to read with nothing running (6 reads on a worker thread before)"
    assert calls["checks"] == 0, "and no status file to look at (30 checks before)"


def test_a_running_program_is_followed_as_closely_as_before(tmp_db, monkeypatch):
    calls = _follow(tmp_db, lambda: {"og"}, 0.6, monkeypatch)
    assert calls["status"] >= 3, f"its status read every STATUS_READ_SECONDS: {calls}"
    assert calls["checks"] >= 10, f"and its file looked at every STATUS_POLL_SECONDS in between: {calls}"


def test_a_program_that_starts_is_found_by_the_next_round(tmp_db, monkeypatch):
    first = []

    def running():                       # nothing for the first 0.15 s, then a program
        first.append(time.monotonic())
        return {"og"} if first[-1] - first[0] >= 0.15 else set()

    calls = _follow(tmp_db, running, 0.8, monkeypatch, poll=0.25)
    assert calls["pump"] >= 2, calls
    assert calls["status"] >= 2, f"once a round finds it running, its status is read every 0.1 s: {calls}"
