"""app/last_run.py: how the desk's service ended the last time, said when it is back.

On 29 Dec 2026 the service came back in the middle of a session and nobody was told: it was noticed a day later, from
the uptime on the Deck.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import feed, health, last_run, notify
from app.upkeep import Upkeep
from engine.clock import IST
from tests.test_api import auth, client  # noqa: F401 - fixtures

BACKEND = Path(__file__).resolve().parents[1]
TUE = datetime(2026, 12, 29, 11, 37, 12)            # a trading day, in the session
NIGHT = datetime(2026, 12, 29, 22, 0, 0)
SUNDAY = datetime(2026, 12, 27, 12, 0, 0)


@pytest.fixture(autouse=True)
def machine(monkeypatch):
    """One start of the machine, and nothing left over from another test."""
    now = {"boot": "aaaaaaaa"}
    monkeypatch.setattr(last_run, "boot_id", lambda: now["boot"])
    monkeypatch.setattr(last_run, "_found", None)
    monkeypatch.setattr(last_run, "_folder", None)
    return now


def epoch(t: datetime) -> float:
    return t.replace(tzinfo=IST).timestamp()


def alive(db, until: datetime) -> None:
    """The service published its status until then (app/feed.py)."""
    db.kv_set(feed.K_FEED_STATUS, {"status": {}, "snapshot_key": "x", "published_at": epoch(until)})


def ordered_end(db, at: datetime) -> None:
    last_run.end()
    os.utime(Path(db.path).parent / last_run.ENDED, (epoch(at), epoch(at)))


class Phone:
    def __init__(self):
        self.took = []

    def __call__(self, title, text, kind="info", level="info", **_):
        self.took.append((title, text, kind, level))
        return {"telegram": True}


def housekeeping(db):
    phone = Phone()
    return Upkeep(db, sender=phone), phone


def test_the_first_start_has_nothing_to_report(tmp_db):
    assert last_run.begin(tmp_db, TUE) is None
    assert last_run.check(TUE) is None and last_run.to_say() is None


def test_a_service_that_ended_by_itself_in_the_session_is_said(tmp_db):
    last_run.begin(tmp_db, TUE - timedelta(hours=16))
    alive(tmp_db, TUE - timedelta(seconds=14))                      # killed: nothing renamed the file
    f = last_run.begin(tmp_db, TUE)
    assert (f["level"], f["told"], f["machine"], f["away_sec"]) == ("warn", False, False, 14.0)
    said = last_run.text(f)
    assert "ended without being told to" in said and "about 11:36:58 to 11:37:12 IST" in said and "programs run on" in said
    row = last_run.check(TUE + timedelta(hours=23))
    assert (row["state"], row["value"], row["unit"]) == ("warning", 14, "s away") and "29 Dec, 11:37 IST" in row["detail"]
    assert last_run.check(TUE + timedelta(hours=25))["state"] == "ok"


def test_an_end_nobody_ordered_is_said_at_night_too(tmp_db):
    last_run.begin(tmp_db, NIGHT - timedelta(hours=1))
    alive(tmp_db, NIGHT - timedelta(seconds=5))
    f = last_run.begin(tmp_db, NIGHT)
    assert f["level"] == "warn" and not f["in_session"]


def test_an_update_in_the_evening_is_not_news(tmp_db):
    last_run.begin(tmp_db, NIGHT - timedelta(hours=1))
    ordered_end(tmp_db, NIGHT - timedelta(seconds=4))
    f = last_run.begin(tmp_db, NIGHT)
    assert (f["told"], f["level"], f["away_sec"]) == (True, "info", 4.0)
    assert last_run.to_say() is None and last_run.check(NIGHT)["state"] == "ok"


def test_an_ordered_restart_in_the_session_is_said(tmp_db):
    last_run.begin(tmp_db, TUE - timedelta(hours=1))
    ordered_end(tmp_db, TUE - timedelta(seconds=4))
    f = last_run.begin(tmp_db, TUE)
    assert (f["told"], f["level"]) == (True, "warn")
    assert "on an order" in last_run.text(f) and "without being told" not in last_run.text(f)


@pytest.mark.parametrize("told", [True, False])
def test_a_restart_of_the_machine_in_the_session_is_critical(tmp_db, machine, told):
    last_run.begin(tmp_db, TUE - timedelta(hours=1))
    alive(tmp_db, TUE - timedelta(minutes=3))
    if told:
        ordered_end(tmp_db, TUE - timedelta(minutes=3))
    machine["boot"] = "bbbbbbbb"
    f = last_run.begin(tmp_db, TUE)
    assert (f["machine"], f["level"], last_run.title(f)) == (True, "critical", "THE SERVER RESTARTED")
    said = last_run.text(f)
    assert "Look in Angel for an open trade" in said and ("without warning" in said) is not told and "3 min" in said


def test_a_session_slept_through_counts_and_a_holiday_does_not(tmp_db):
    last_run.begin(tmp_db, TUE - timedelta(days=1))
    alive(tmp_db, datetime(2026, 12, 28, 18, 0))
    f = last_run.begin(tmp_db, datetime(2026, 12, 29, 17, 0))       # neither end is in a session, a whole one is between
    assert f["in_session"] and "28 Dec 18:00:00" in last_run.text(f)
    ordered_end(tmp_db, SUNDAY - timedelta(minutes=1))
    assert last_run.begin(tmp_db, SUNDAY)["in_session"] is False


def test_the_phone_is_told_once_and_a_service_that_keeps_ending_every_ten_minutes(tmp_db, monkeypatch):
    clock = {"t": epoch(TUE)}
    monkeypatch.setattr(last_run.time, "time", lambda: clock["t"])
    upkeep, phone = housekeeping(tmp_db)
    last_run.begin(tmp_db, TUE - timedelta(hours=1))
    for i in range(1, 9):                                           # it ends every two minutes
        at = TUE + timedelta(minutes=2 * i)
        clock["t"] = epoch(at)
        alive(tmp_db, at - timedelta(seconds=5))
        last_run.begin(tmp_db, at)
        upkeep.restart_report(at)
        upkeep.restart_report(at)
    assert [level for *_, level in phone.took] == ["warn", "warn"]  # the first, and the one ten minutes later
    assert "time in 24 hours" not in phone.took[0][1] and "the 6th time in 24 hours" in phone.took[1][1]
    assert phone.took[0][2] == "restarted" and "restarted" in notify.TITLES


def test_a_full_disk_neither_stops_the_start_nor_turns_an_ordered_end_into_a_crash(tmp_db, monkeypatch):
    last_run.begin(tmp_db, NIGHT - timedelta(hours=1))

    def full(value):
        raise OSError(28, "No space left on device")
    ordered_end(tmp_db, NIGHT - timedelta(seconds=4))               # a rename: it needs no space
    monkeypatch.setattr(last_run, "_write", full)
    f = last_run.begin(tmp_db, NIGHT)
    assert f["told"] is True
    last_run.end()                                                  # its own mark was never written: no failure either


def test_a_mark_the_machine_went_down_in_the_middle_of_is_still_a_mark(tmp_db):
    last_run.begin(tmp_db, TUE - timedelta(hours=1))
    (Path(tmp_db.path).parent / last_run.RUNNING).write_text("")
    f = last_run.begin(tmp_db, TUE)
    assert f["told"] is False and f["level"] == "warn"


def test_a_database_put_back_from_a_backup_says_nothing_about_the_service(tmp_db):
    last_run.begin(tmp_db, NIGHT - timedelta(hours=9))
    ordered_end(tmp_db, NIGHT - timedelta(minutes=2))
    alive(tmp_db, NIGHT - timedelta(days=3))                        # the older database: its last sign of life
    f = last_run.begin(tmp_db, NIGHT)
    assert f["told"] and f["away_sec"] == 120.0 and f["level"] == "info"


def test_the_whole_way_through_the_service(client, auth, monkeypatch):  # noqa: F811
    from app.config import settings
    from app.main import app

    folder = Path(settings.db_path).parent
    for name in (last_run.RUNNING, last_run.ENDED):
        (folder / name).unlink(missing_ok=True)

    def lines(c):
        rows = c.get("/api/events?limit=50", headers=auth).json()["events"]
        return [r["message"] for r in rows if r["message"].startswith("restart: ")]
    with TestClient(app) as c:
        before = len(lines(c))
        mark = (folder / last_run.RUNNING).read_text()
        assert set(json.loads(mark)) == {"started", "boot", "ends", "said_at"}
        assert "last_restart" not in {x["key"] for x in c.get("/api/health/detail", headers=auth).json()["checks"]}
    assert not (folder / last_run.RUNNING).exists() and (folder / last_run.ENDED).exists()      # shut down, on an order
    (folder / last_run.ENDED).unlink()
    (folder / last_run.RUNNING).write_text(mark)                                                # ...and now as if killed
    with TestClient(app) as c:
        assert len(lines(c)) == before + 1 and "without being told to" in lines(c)[0]
        row = next(x for x in c.get("/api/health/detail", headers=auth).json()["checks"] if x["key"] == "last_restart")
        assert row["state"] == "warning" and isinstance(row["value"], int)


def test_the_service_starts_without_searching_the_whole_journal_again(client, auth, monkeypatch):  # noqa: F811
    """At its end it keeps how far its searches have read (Database.keep_searches), so the next start reads only the
    lines since. A database that will not take it then delays the end by nothing and breaks nothing."""
    from app import late
    from app.config import settings
    from app.main import app
    from shared.db import K_SEARCHES, Database

    db = Database(settings.db_path)
    for k in range(20):
        db.add_event("info", f"spot {24000 + k}", source="program", algo_id="searched")
    with TestClient(app):
        from app.deps import ctx
        read = db.events(limit=1)[0]["id"]                      # before the search: the service writes lines of its own
        assert ctx().db.newest_event_containing("searched", "PROFIT LADDER") is None
    kept = db.kv_get(K_SEARCHES, None)
    assert kept["newest"]["searched"]["PROFIT LADDER"][0] >= read

    def refuse(*a, **kw):
        raise late.FAILED[0]("database is locked")
    monkeypatch.setattr(Database, "keep_searches", refuse)
    before = db.events(limit=1)[0]["id"]
    with TestClient(app) as c:
        assert c.get("/health").status_code == 200
    assert [e for e in db.events_after(before, 500) if e["message"].startswith("API shutting down")]


def test_the_health_card_says_what_swap_means(tmp_db, monkeypatch):
    class Fleet:
        def overview(self):
            return {"running": 0, "total": 0, "live_running": 0}
    monkeypatch.setattr(health, "_meminfo", lambda: {"total_mb": 951, "available_mb": 321, "used_mb": 630, "used_fraction": 0.662,
                                                     "swap_total_mb": 2048, "swap_used_mb": 559, "swap_used_fraction": 0.273})
    row = next(x for x in health.collect(tmp_db, Fleet())["checks"] if x["key"] == "swap")
    assert row["state"] == "warning" and "short of memory" in row["detail"] and "already running slow" not in row["detail"]


def test_the_desk_does_not_load_the_libraries_only_programs_use():
    """pandas alone took 50 MB of the service, for good, for one address lookup: on a server that may have 1 GB."""
    r = subprocess.run([sys.executable, "-c", "import sys, app.main; print(sorted({'pandas', 'numpy', 'SmartApi'} & set(sys.modules)))"],
                       cwd=BACKEND, capture_output=True, text=True, timeout=120, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert r.stdout.strip() == "[]", r.stdout + r.stderr[-500:]
