"""The database cannot be written: what must work all the same, and what comes back by itself.

With the server's disk full nothing can be saved. On 22 Dec 2026, on a full disk, every stop answered an error
and the program traded on: each began by writing its own audit entry. The loops that follow a running program
ended for good, and stayed dead once there was room again. Here another connection holds the database, which
refuses every save in the same way ("database is locked" for "database or disk is full") and needs no full disk;
the same was measured on a real one.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import signal
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from starlette.testclient import TestClient

from app import late
from shared import db as shared_db
from tests.auth_helpers import approve, device_headers, owner_name
from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fleet is a fixture)
from tests.test_stop_once import SELLER

PIN = "2468-corner"
# Reads the desk's control file, as programs from v13 do.
READER = SELLER.replace("HERE = os.path.dirname(os.path.abspath(__file__))",
                        'HERE = os.path.dirname(os.path.abspath(__file__))\nFILE = "gk50k_control.json"\n'
                        "def control_state():\n    return {}\n").replace("SELL_SECONDS = 2.0", "SELL_SECONDS = 0.2")


@contextlib.contextmanager
def held(db):
    """Nothing can be written to this database inside the block, and a save gives up sooner than in life.

    Only inside it. For a whole test, the sign-in it begins with gave up after 0.2 s as well, and failed on a test
    machine whose disk paused for that long (31 Dec 2026)."""
    usual = late.WAIT_SEC, shared_db.LOOP_BUSY_MS
    other = sqlite3.connect(str(db.path), isolation_level=None, timeout=30)
    other.execute("BEGIN IMMEDIATE")
    late.WAIT_SEC, shared_db.LOOP_BUSY_MS = 0.1, 200
    try:
        yield
    finally:
        late.WAIT_SEC, shared_db.LOOP_BUSY_MS = usual
        with contextlib.suppress(sqlite3.Error):
            other.execute("ROLLBACK")
        other.close()


def written_late(db) -> list[str]:
    return [e["message"] for e in db.events(100) if "could not be written then" in e["message"]]


@pytest.fixture
def desk(monkeypatch, tmp_path):
    """The API as it runs, with the real supervisor. (client, headers, db)"""
    from app import programs
    from app.config import settings
    from app.deps import ctx
    from app.main import app
    from app.security import hash_password

    monkeypatch.setattr(settings, "db_path", tmp_path / "desk.db")
    monkeypatch.setattr(settings, "password_hash", hash_password(PIN, rounds=1000))
    monkeypatch.setattr(programs, "PROGRAM_DIR", tmp_path / "programs")
    with TestClient(app) as client:
        r = sign_in(client)
        assert r.status_code == 200, r.text
        yield client, {"Authorization": f"Bearer {r.json()['token']}"}, ctx().db
        for sup in ctx().fleet.all().values():
            if sup.state.running:
                sup.stop(force=True)


def sign_in(client, first=True, **more):
    if first:
        approve()
    return client.post("/api/auth/login", json={"operator": owner_name(), "password": PIN, **more},
                       headers=device_headers())


@pytest.fixture
def trading(desk):
    """...and a made-up program running on paper as a process of its own. (client, headers, db, its folder)"""
    from app import programs
    from app.deps import ctx

    client, headers, db = desk
    register(db, "kavach", READER)
    r = client.post("/api/algos/kavach/start", json={"mode": "paper"}, headers=headers)
    assert r.status_code == 200, r.text
    here = programs.program_path("kavach").parent
    assert wait_for(lambda: (here / "running").exists())
    assert ctx().fleet.is_running("kavach")
    return client, headers, db, here


# ── stops ────────────────────────────────────────────────────────────────────
STOPS = {"stop": ("/api/algos/kavach/stop", {}, "algo.stop"),
         "flatten": ("/api/control/flatten", {"algo_id": "kavach", "confirm": "FLATTEN"}, "risk.flatten"),
         "emergency stop": ("/api/control/nuke", {"confirm": "NUKE ALL"}, "risk.nuke")}


@pytest.mark.parametrize("name", STOPS)
def test_every_stop_reaches_the_program(trading, name):
    from app.deps import ctx
    from shared import audit_chain

    client, headers, db, here = trading
    path, body, action = STOPS[name]
    with held(db):
        r = client.post(path, json=body, headers=headers)
        assert r.status_code == 200, r.text
        assert (here / "sold").exists() and not ctx().fleet.is_running("kavach")
        assert "could not record this yet (its database was busy)" in r.json()["detail"], "the operator is told"
        assert client.get("/api/status", headers=headers).status_code == 200
    # Written down as soon as it can be, with when it happened.
    assert wait_for(lambda: late.waiting(db) == 0)
    assert any("with SIGINT" in m for m in written_late(db))
    entry = next(a for a in db.audit_tail(20) if a["action"] == action)
    assert entry["actor"] == owner_name() and "could not be written then" in entry["detail"]
    with db.conn() as c:
        assert audit_chain.verify(c)["ok"] is True
    with db.conn() as c:
        assert c.execute("SELECT exit_code FROM engine_runs ORDER BY id DESC LIMIT 1").fetchone()[0] == 0


def test_a_halt_reaches_the_program(trading):
    from app import program_control

    client, headers, db, _here = trading
    with held(db):
        r = client.post("/api/control/halt", json={"algo_id": "kavach"}, headers=headers)
        assert r.status_code == 200 and "could not record this yet" in r.json()["detail"], r.text
        assert program_control.read("kavach")["entries"] == "halt"
    assert wait_for(lambda: any(m.startswith("HALT") for m in written_late(db)))


def test_the_room_for_a_halt_is_taken_when_the_program_starts(trading, monkeypatch):
    """A full disk has no room for a new file, so there must be none to ask for."""
    from pathlib import Path

    from app import program_control

    client, headers, _db, _here = trading

    def no_space(*_a, **_k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(Path, "write_bytes", no_space)
    monkeypatch.setattr(Path, "write_text", no_space)
    assert client.post("/api/control/halt", json={"algo_id": "kavach"}, headers=headers).status_code == 200
    assert program_control.read("kavach")["entries"] == "halt"
    # Used, and none could be taken for the next: refused, and it says what still works.
    r = client.post("/api/control/halt", json={"algo_id": "kavach"}, headers=headers)
    assert r.status_code == 503 and "Flatten and Emergency stop still work" in r.json()["detail"]


def test_a_stop_that_could_not_be_saved_holds_and_is_saved_later(trading, monkeypatch):
    """Stopped means off: not brought back by the scheduler meanwhile, nor at the next open."""
    from app import scheduler
    from app.deps import ctx

    client, headers, db, here = trading
    c = ctx()
    c.sched.set_enabled(True)
    monkeypatch.setattr(scheduler, "should_be_running", lambda *_: True)
    with held(db):
        assert client.post("/api/algos/kavach/stop", headers=headers).status_code == 200
        assert db.algo("kavach")["enabled"], "the database still says armed"
        c.sched.tick()
        assert not c.fleet.is_running("kavach")
        assert c.fleet.start("kavach", trigger="schedule")["ok"] is False
    c.fleet.sync()
    assert db.algo("kavach")["enabled"] == 0
    c.sched.tick()
    assert not c.fleet.is_running("kavach")
    # The operator starting it again is what undoes it.
    assert c.fleet.start("kavach", trigger="manual:test")["ok"] is True


def test_an_emergency_stop_leaves_automation_off_even_if_that_cannot_be_saved(trading):
    from app.deps import ctx
    from shared.db import K_SCHEDULE

    client, headers, db, _here = trading
    c = ctx()
    c.sched.set_enabled(True)
    with held(db):
        r = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=headers)
        assert r.status_code == 200 and r.json()["ok"] is True
        assert db.kv_get(K_SCHEDULE) is True and c.sched.enabled() is False
    c.sched.tick()
    assert db.kv_get(K_SCHEDULE) is False and c.sched.enabled() is False


def test_long_stops_leave_room_for_everything_else(trading, monkeypatch):
    """A stop holds a worker for as long as the program takes to sell. A handful used to be all there were."""
    from app.deps import ctx

    client, headers, _db, _here = trading
    sold = threading.Event()
    monkeypatch.setattr(ctx().fleet, "stop", lambda *_a, **_k: (sold.wait(20), {"ok": True, "detail": "stopped"})[1])
    with ThreadPoolExecutor(12) as buttons:
        pressed = [buttons.submit(client.post, "/api/algos/kavach/stop", headers=headers) for _ in range(12)]
        time.sleep(0.5)
        began = time.monotonic()
        r = sign_in(client, first=False)
        took = time.monotonic() - began
        sold.set()
        assert all(p.result().status_code == 200 for p in pressed)
    assert r.status_code == 200 and took < 5, f"signing in waited {took:.0f} s for the stops"


# ── starts ───────────────────────────────────────────────────────────────────
def test_nothing_is_started_that_could_not_be_recorded(fleet, tmp_db):  # noqa: F811
    from app import programs

    register(tmp_db, "og", SELLER)
    with held(tmp_db):
        res = fleet.start("og")
    assert res["ok"] is False and "cannot write to its database" in res["detail"]
    assert not fleet.is_running("og") and not (programs.program_path("og").parent / "running").exists()
    assert fleet.start("og")["ok"] is True


def test_a_program_already_started_is_never_lost_for_want_of_a_record(fleet, tmp_db, monkeypatch):  # noqa: F811
    """The save after the launch failed, so the desk did not know the program: it could start another beside it."""
    from app import supervisor

    register(tmp_db, "og", SELLER)
    lock = held(tmp_db)
    launched = []
    real = supervisor.subprocess.Popen

    def popen(*a, **k):
        launched.append(real(*a, **k))
        lock.__enter__()                          # the database goes the moment the program is there
        return launched[-1]

    monkeypatch.setattr(supervisor.subprocess, "Popen", popen)
    try:
        assert fleet.start("og")["ok"] is True
        sup = fleet.get("og")
        assert sup.state.running and sup.state.pid == launched[0].pid
        assert sup.pidfile.read_text() == str(launched[0].pid), "an API that starts again finds it"
        assert "already running" in fleet.start("og")["detail"] and len(launched) == 1
        lock.__exit__(None, None, None)
        assert late.flush(tmp_db) >= 1
        assert any("engine started" in m for m in written_late(tmp_db))
        assert fleet.stop("og", force=True)["ok"] is True
    finally:
        with contextlib.suppress(Exception):
            lock.__exit__(None, None, None)
        for p in launched:
            if p.poll() is None:
                os.kill(p.pid, signal.SIGKILL)
                p.wait()


def test_a_full_disk_does_not_use_up_the_days_restarts(fleet, tmp_db, monkeypatch):  # noqa: F811
    from app import scheduler
    from app.config import settings
    from app.scheduler import Scheduler

    monkeypatch.setattr(settings, "restart_after_crash", True)
    monkeypatch.setattr(settings, "restart_backoff_sec", 0)
    register(tmp_db, "og", SELLER)
    tmp_db.set_algo_fields("og", enabled=1)
    sched = Scheduler(tmp_db, fleet._factory(tmp_db), fleet=fleet)
    sched.set_enabled(True)
    fleet.get("og").state.last_exit_code = 1
    monkeypatch.setattr(scheduler, "should_be_running", lambda *_: True)
    with held(tmp_db):
        for _ in range(5):
            sched.tick_fleet(True)
        assert "cannot write to its database" in sched.fleet_decisions["og"]
        assert fleet.get("og").state.restarts_this_session == 0
    sched.tick_fleet(True)
    assert fleet.is_running("og")


# ── getting in ───────────────────────────────────────────────────────────────
def test_the_owner_can_sign_in_and_stay_signed_in(desk):
    client, headers, db = desk
    with db.conn() as c:
        c.execute("UPDATE devices SET last_seen_ms = last_seen_ms - 600000")   # so that using it is worth noting
    with held(db):
        r = sign_in(client, first=False)
        assert r.status_code == 200, r.text
        fresh = {"Authorization": f"Bearer {r.json()['token']}"}
        assert client.post("/api/auth/renew", headers={**fresh, **device_headers()}).status_code == 200
        assert client.get("/api/status", headers=fresh).status_code == 200
    assert wait_for(lambda: late.waiting(db) == 0)
    assert any("could not be written then" in a["detail"] for a in db.audit_tail(5) if a["action"] == "login.success")


def test_an_authenticator_code_still_works_only_once(desk):
    from app import totp
    from tests.test_phase4_auth import _enrol

    client, headers, db = desk
    secret, _codes = _enrol(client, headers)
    code = totp.code_at(secret, time.time() + 30)
    with held(db):
        assert sign_in(client, first=False, totp=code).status_code == 200
        assert sign_in(client, first=False, totp=code).status_code == 401
    assert sign_in(client, first=False, totp=code).status_code == 401, "nor once the database is back"


def test_the_api_starts(monkeypatch, tmp_path):
    """A server restarted while its disk was full must come up, or nothing at all could be stopped from the desk."""
    from app.config import settings
    from app.main import app
    from app.security import hash_password
    from shared.db import Database

    monkeypatch.setattr(settings, "db_path", tmp_path / "desk.db")
    monkeypatch.setattr(settings, "password_hash", hash_password(PIN, rounds=1000))
    monkeypatch.setenv("MERIDIAN_BUILTIN_RETIRED", "1")
    with TestClient(app):
        pass
    with contextlib.ExitStack() as full:
        full.enter_context(held(Database(tmp_path / "desk.db")))
        with TestClient(app) as client:
            assert client.get("/health").json()["ok"] is True
            full.close()        # before it ends: a housekeeping round may be waiting, up to 30 s at every step


# ── what is refused, and how ─────────────────────────────────────────────────
def test_a_change_that_cannot_be_saved_says_so_and_what_still_works(desk):
    client, headers, db = desk
    with held(db):
        r = client.post("/api/control/holidays", json={"day": "2027-01-26", "label": "Republic Day"}, headers=headers)
        assert r.status_code == 503 and "its database is busy" in r.json()["detail"]
        assert "Emergency stop still work" in r.json()["detail"] and r.json()["request_id"]
    assert not [e for e in db.events(50) if "API error" in e["message"]], "not reported as a fault in the code"


def test_a_held_database_does_not_freeze_everything_that_is_asked(tmp_db):
    """The event loop answers every request: a save made on it waits a moment, never half a minute."""
    async def save():
        began = time.monotonic()
        with pytest.raises(sqlite3.OperationalError):
            tmp_db.kv_set("k", 1)
        return time.monotonic() - began

    with held(tmp_db):
        assert asyncio.run(save()) < 3
    tmp_db.kv_set("k", 1)
    with tmp_db.conn() as c:
        assert c.execute("PRAGMA busy_timeout").fetchone()[0] == 30_000, "elsewhere it waits as it did"


def test_brief_is_for_its_block_and_its_thread_only(tmp_db):
    def waits():
        with tmp_db.conn() as c:
            return c.execute("PRAGMA busy_timeout").fetchone()[0]

    with tmp_db.brief(0.5):
        with tmp_db.conn() as c, tmp_db.conn() as inner:
            assert {x.execute("PRAGMA busy_timeout").fetchone()[0] for x in (c, inner)} == {500}
        with ThreadPoolExecutor(1) as other:
            assert other.submit(waits).result() == 30_000
    assert waits() == 30_000


# ── loops that end only when they are told to ────────────────────────────────
@pytest.mark.parametrize("which", ["scheduler", "output", "upkeep"])
def test_a_loop_survives_not_being_able_to_report_its_own_failure(tmp_db, monkeypatch, which):
    from app import program_output, scheduler, upkeep

    calls = []

    def broken(*_a, **_k):
        calls.append(1)
        raise sqlite3.OperationalError("database or disk is full")

    class NoFleet:
        def all(self):
            return {}

    if which == "scheduler":
        monkeypatch.setattr(scheduler, "TICK_SECONDS", 0.02)
        loop = scheduler.Scheduler(tmp_db, None)
        loop.tick = broken
    elif which == "output":
        monkeypatch.setattr(program_output, "POLL_SECONDS", 0.02)
        loop = program_output.ProgramOutput(tmp_db, NoFleet())
        loop.pump = broken
    else:
        monkeypatch.setattr(upkeep, "TICK_SECONDS", 0.02)
        loop = upkeep.Upkeep(tmp_db)
        loop.tick = broken

    async def scenario():
        task = asyncio.create_task(loop._loop())
        for _ in range(200):
            await asyncio.sleep(0.02)
            if len(calls) >= 3 or task.done():
                break
        alive = not task.done()
        task.cancel()
        with contextlib.suppress(BaseException):
            await task
        return alive

    with held(tmp_db):
        assert asyncio.run(scenario()), "it ended"
    assert len(calls) >= 3


# ── what waits to be written (app/late.py) ───────────────────────────────────
def test_records_are_written_in_order_with_when_they_happened(tmp_db):
    with held(tmp_db):
        assert late.event(tmp_db, "warn", "first", source="api") is False
        late.audit(tmp_db, "op", "risk.halt", "og", "1.2.3.4", "og")
        for _ in range(3):
            late.event(tmp_db, "warn", "again and again", source="api")
        late.audit(tmp_db, "op", "risk.halt", "og", "1.2.3.4", "og")
        assert late.waiting(tmp_db) == 4, "a loop's line once with how often; every audit entry"
        assert late.flush(tmp_db) == 0 and late.waiting(tmp_db) == 4
    assert late.event(tmp_db, "warn", "after them", source="api") is False, "behind what already waits"
    assert late.flush(tmp_db) == 5 and late.waiting(tmp_db) == 0
    said = [e["message"] for e in reversed(tmp_db.events(10))]
    assert [m.split(" (")[0] for m in said] == ["first", "again and again", "after them"]
    assert ", 3 times;" in said[1] and " IST; the database could not be written then)" in said[0]
    assert [a["action"] for a in tmp_db.audit_tail(5)] == ["risk.halt", "risk.halt"]
    assert late.event(tmp_db, "info", "as usual") is True and tmp_db.events(1)[0]["message"] == "as usual"


def test_the_answer_says_what_refused_it(tmp_db, monkeypatch):
    """A save that another one held up is not a full disk. On 30 Dec 2026 a test machine's disk stalled for a second
    during an emergency stop, and the answer to it told the operator that the disk may be full."""
    with held(tmp_db):
        assert late.event(tmp_db, "info", "first") is False
        said = late.answer(tmp_db, "Stopped.")
    assert said == ("Stopped. The server could not record this yet (its database was busy) and will as soon as it can. "
                    "If the server restarts before that, check this again.")
    assert late.flush(tmp_db) == 1 and late.answer(tmp_db, "Stopped.") == "Stopped."

    def full(*_a, **_k):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(type(tmp_db), "add_event", full)
    assert late.event(tmp_db, "info", "second") is False
    assert "could not record this yet (its disk may be full)" in late.answer(tmp_db, "Stopped.")


def test_a_stop_waits_once_not_once_a_record(tmp_db):
    def patience():
        with late.trying(tmp_db), tmp_db.conn() as c:
            return c.execute("PRAGMA busy_timeout").fetchone()[0]

    assert patience() == 1000 * late.WAIT_SEC
    with held(tmp_db):
        late.WAIT_SEC = 0.4                         # held() puts it back
        began = time.monotonic()
        for i in range(8):
            late.event(tmp_db, "info", f"line {i}")
        with pytest.raises(sqlite3.OperationalError), late.trying(tmp_db):
            tmp_db.kv_set("k", 1)
        assert time.monotonic() - began < 1.2
        assert patience() == 0, "refused a moment ago: the next save of the same stop does not wait for it again"


def test_our_own_mistakes_are_not_taken_for_a_full_disk(tmp_db):
    with pytest.raises(sqlite3.IntegrityError):
        late.event(tmp_db, "info", "no algorithm", algo_id=None)
    assert late.waiting(tmp_db) == 0
    with held(tmp_db):
        late.event(tmp_db, "info", "no algorithm", algo_id=None)
        late.event(tmp_db, "info", "a good one")
    assert late.flush(tmp_db) == 1, "one that can never be written does not keep the others waiting"
    assert late.waiting(tmp_db) == 0 and tmp_db.events(1)[0]["message"].startswith("a good one")


def test_the_operator_is_told_without_the_journal_and_when_it_is_over(tmp_db, monkeypatch):
    from app import notify

    got = []
    monkeypatch.setattr(late, "ALARM_SEC", 0.0)
    monkeypatch.setattr(late, "on_trouble", lambda began, what: got.append((began, what)))
    with held(tmp_db):
        late.event(tmp_db, "critical", "FLATTEN requested")
        for _ in range(3):
            late.flush(tmp_db)
        assert wait_for(lambda: got) and [g[0] for g in got] == [True], "once"
        assert "FLATTEN requested" in got[0][1] and "locked" in got[0][1]
    late.flush(tmp_db)
    assert wait_for(lambda: len(got) == 2) and got[1][0] is False
    sent = []
    monkeypatch.setattr(notify, "deliver", lambda *a, **k: sent.append(a) or {})
    notify.database_trouble(True, "database or disk is full")
    notify.database_trouble(False, "3 records that waited for it are written.")
    assert [(s[2], s[3]) for s in sent] == [("cannot_save", "critical"), ("can_save", "info")]
    assert "Stop and Emergency stop still work" in sent[0][1] and "Angel One app" in sent[0][1]
    assert "Most likely the server's disk is full" in sent[0][1]
    notify.database_trouble(True, got[0][1])                    # ...which was held, and is not said to be full
    assert "Something else on the server is holding it" in sent[2][1] and "disk is full" not in sent[2][1]


def test_it_is_noticed_even_with_nothing_to_record(tmp_db, monkeypatch):
    """A program whose own files cannot be written prints nothing and shows no new figure, so nothing was refused
    and nobody told."""
    from app import feed

    told = []
    monkeypatch.setattr(late, "ALARM_SEC", 0.2)
    monkeypatch.setattr(late, "on_trouble", lambda began, what: told.append(began))
    monkeypatch.setattr(feed, "PUBLISH_SECONDS", 0.02)
    monkeypatch.setattr(feed, "PUBLISH_WAIT_SEC", 0.05)
    publisher = feed.StatusPublisher(tmp_db, lambda: {"engine": {"running": True}}, lambda: "snapshot")

    async def scenario():
        await publisher.start()
        for _ in range(100):
            await asyncio.sleep(0.05)
            await asyncio.to_thread(late.flush, tmp_db)          # as the output follower does in every round
            if told:
                break
        await publisher.stop()

    with held(tmp_db):
        asyncio.run(scenario())
    assert told == [True]
    late.flush(tmp_db)
    assert len(written_late(tmp_db)) == 1, "one line however often"


def test_an_alert_goes_out_even_when_that_it_did_cannot_be_saved(tmp_db):
    """It was marked as said, the save failed before it was sent, and the next pass took it for a repeat."""
    from app.notify import Notifier

    sent = []
    n = Notifier(tmp_db, sender=lambda *a: sent.append(a))
    n.tick()
    tmp_db.add_event("critical", "EXIT COULD NOT BE PLACED — IS STILL OPEN — square it off", source="program", algo_id="og")
    with held(tmp_db):
        n.tick()
        n.tick()
        assert len(sent) == 1
    n.tick()
    tmp_db.add_event("critical", "EXIT COULD NOT BE PLACED for another — IS STILL OPEN — square it off", source="program",
                     algo_id="og2")
    n.tick()
    assert len(sent) == 2
    assert Notifier(tmp_db, sender=lambda *a: sent.append(a)).tick() == 0, "nor again after a restart"


def test_a_full_disk_is_said_before_it_is_recorded_and_again_when_it_gets_worse(tmp_db, monkeypatch):
    from datetime import datetime

    from app import health, upkeep

    sent, level = [], ["warning"]
    monkeypatch.setattr(upkeep, "MACHINE_EVERY_SEC", 0.0)
    monkeypatch.setattr(health, "host", lambda db: {"warnings": [{"level": level[0], "text": "disk"}] if level[0] else []})
    up = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a[3]))
    now = datetime(2026, 12, 22, 11, 0)
    up.machine_warnings(now)
    up.machine_warnings(now)
    assert sent == ["warn"], "once a day"
    level[0] = "critical"
    with held(tmp_db), tmp_db.brief(0.1), contextlib.suppress(sqlite3.OperationalError):
        up.machine_warnings(now)
    assert sent == ["warn", "critical"], "sent although nothing can be written"
    up.machine_warnings(now)
    assert sent == ["warn", "critical"]
    up.machine_warnings(datetime(2026, 12, 23, 11, 0))
    assert sent == ["warn", "critical", "critical"], "and the next day again"


def test_a_trade_that_closed_meanwhile_is_booked_once(fleet, tmp_db):  # noqa: F811
    """The program's own trade log is the record: read again until the database has taken it."""
    from app import programs
    from app.program_output import ProgramOutput
    from tests.test_file_watch import TRADES

    register(tmp_db, "og", TRADES)
    follower = ProgramOutput(tmp_db, fleet)
    assert fleet.start("og")["ok"] is True
    log = programs.program_path("og").parent / "x_trades_paper.csv"
    with held(tmp_db):
        assert wait_for(lambda: log.exists() and log.read_text().count("TRAIL") >= 2)
        with tmp_db.brief(0.1), contextlib.suppress(sqlite3.OperationalError):
            follower.pump()
        assert tmp_db.trades(limit=50, algo_id="og") == []
    fleet.stop("og", force=True)
    follower.pump()
    follower.pump()
    booked = tmp_db.trades(limit=50, algo_id="og")
    assert booked and len({t["entry_ts"] for t in booked}) == len(booked)


def test_the_status_says_it_as_it_is_after_a_program_has_gone(fleet, tmp_db):  # noqa: F811
    """Its end was written down before the desk took note of it, so a program that had gone stayed "running"."""
    register(tmp_db, "og", SELLER)
    assert fleet.start("og")["ok"] is True
    pid = fleet.get("og").state.pid
    with held(tmp_db):
        os.kill(pid, signal.SIGKILL)
        assert wait_for(lambda: fleet.overview()["running"] == 0)
        assert json.dumps(fleet.overview(), default=str)
    late.flush(tmp_db)
    assert any("engine stopped" in m for m in written_late(tmp_db))
