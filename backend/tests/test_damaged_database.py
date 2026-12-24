"""Part of the database file is damaged: every stop still works, the operator is told what it is, and nothing that
started is answered as if it had not.

SQLite raises a plain DatabaseError for a damaged file, not the OperationalError of a full disk, so all that keeps
the desk going when nothing can be saved (app/late.py) did not apply. With one table damaged under a running program,
Halt, Stop, Flatten and Emergency stop all answered "internal error", and the phone was told nothing (22 Dec 2026)."""

from __future__ import annotations

import os
import sqlite3
import time

import pytest
from starlette.testclient import TestClient

from app import late, notify
from shared import db as shared_db
from shared.db import Damaged, Database
from tests.test_cannot_write import READER, desk  # noqa: F401  (desk is a fixture)
from tests.test_programs import register, wait_for


def damage(db, *tables: str) -> None:
    """Overwrite the first page of each table and of its indexes, as a bad block on the disk would."""
    con = sqlite3.connect(str(db.path), isolation_level=None, timeout=10)
    size = con.execute("PRAGMA page_size").fetchone()[0]
    pages = [page for table in tables for (page,) in
             con.execute("SELECT rootpage FROM sqlite_master WHERE tbl_name = ? AND rootpage > 0", (table,))]
    assert pages and wait_for(lambda: con.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0)
    con.close()
    with open(db.path, "r+b", buffering=0) as fh:
        for page in pages:
            fh.seek((page - 1) * size)
            fh.write(b"\xff" * size)


@pytest.fixture
def phone(monkeypatch):
    """What goes to the phone. The alert is said once an hour: each test begins a new one."""
    sent = []
    monkeypatch.setattr(notify, "deliver", lambda title, text, kind="", level="": sent.append((kind, level, text)) or {"telegram": True})
    monkeypatch.setattr(notify, "_damage_said", [float("-inf")])
    return sent


def running(algo_id: str = "og") -> bool:
    from app.deps import ctx

    return ctx().fleet.is_running(algo_id)


# ── recognised for what it is ────────────────────────────────────────────────
def test_a_damaged_file_is_a_kind_of_cannot_be_written_and_is_reported_once(tmp_db, monkeypatch):
    seen = []
    monkeypatch.setattr(shared_db, "on_damage", seen.append)
    damage(tmp_db, "events")
    with pytest.raises(Damaged, match="malformed"):
        tmp_db.events(5)
    with pytest.raises(late.FAILED):
        tmp_db.add_event("info", "a line")
    assert len(seen) == 2 and "malformed" in seen[0]
    tmp_db.kv_set("still", "works")                         # the rest of the file does
    assert tmp_db.kv_get("still") == "works"


def test_a_file_that_is_no_database_at_all_is_one_too(tmp_path):
    (tmp_path / "x.db").write_bytes(b"\xff" * 8192)
    with pytest.raises(Damaged, match="not a database"):
        Database(tmp_path / "x.db")


def test_a_mistake_of_ours_is_not_taken_for_damage(tmp_db):
    for sql, kind in (("INSERT INTO kv(key) VALUES(NULL)", sqlite3.IntegrityError), ("SELECT nothing", sqlite3.OperationalError)):
        with pytest.raises(kind) as e, tmp_db.conn() as c:
            c.execute(sql)
        assert not isinstance(e.value, Damaged)


def test_the_phone_is_told_at_once_and_not_again_for_an_hour(phone):
    notify.database_damaged("database disk image is malformed")
    notify.database_damaged("database disk image is malformed")
    assert wait_for(lambda: phone)
    time.sleep(0.1)
    (kind, level, text), = phone
    assert (kind, level) == ("db_damaged", "critical")
    assert "malformed" in text and "RUNBOOK.md, section 5" in text and "Angel One app" in text


def start(monkeypatch, path):
    """The API as it starts on this database. Returns what stopped it, or None."""
    from app.config import settings
    from app.main import app
    from app.security import hash_password

    monkeypatch.setattr(settings, "db_path", path)
    monkeypatch.setattr(settings, "password_hash", hash_password("2468-corner", rounds=1000))
    try:
        with TestClient(app):
            return None
    except Damaged as e:
        return e


def test_a_desk_that_cannot_start_says_so_once_an_hour(tmp_path, phone, monkeypatch):
    """After a power cut the API can meet the damage at its start. It then ends, is started again every few seconds,
    and there is no dashboard to say why."""
    monkeypatch.setattr(notify, "_CANNOT_START_SAID", tmp_path / "said")
    (tmp_path / "x.db").write_bytes(b"\xff" * 8192)
    for _ in range(3):
        assert "not a database" in str(start(monkeypatch, tmp_path / "x.db"))
    (kind, level, text), = phone
    assert (kind, level) == ("db_damaged", "critical") and "cannot start" in text and "section 5" in text
    (tmp_path / "said").unlink()
    monkeypatch.setattr(notify, "deliver", lambda *a: phone.append(("lost",)) or {"telegram": False})
    for _ in range(2):
        start(monkeypatch, tmp_path / "x.db")
    assert phone[1:] == [("lost",), ("lost",)], "one that did not go is sent again"
    monkeypatch.setattr(notify, "deliver", lambda *a: phone.append(("sent",)) or {"telegram": True})
    start(monkeypatch, tmp_path / "x.db")
    past = time.time() - 3700
    os.utime(tmp_path / "said", (past, past))
    start(monkeypatch, tmp_path / "x.db")
    assert phone[3:] == [("sent",), ("sent",)]


def test_whatever_table_is_damaged_it_starts_or_says_that_it_cannot(tmp_path, phone, monkeypatch):
    monkeypatch.setattr(notify, "_CANNOT_START_SAID", tmp_path / "said")
    good = Database(tmp_path / "good.db")
    assert start(monkeypatch, good.path) is None
    with good.conn() as c:
        tables = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'")]
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    assert {"kv", "events", "audit_log", "algos", "devices"} <= set(tables)      # others are made when first used
    for table in tables:
        path = tmp_path / f"{table}.db"
        path.write_bytes(good.path.read_bytes())
        damage(type("D", (), {"path": path}), table)
        phone.clear()
        (tmp_path / "said").unlink(missing_ok=True)
        notify._damage_said[0] = float("-inf")
        if start(monkeypatch, path):
            assert [k for k, *_ in phone] == ["db_damaged"], table


# ── every stop, with a program running ───────────────────────────────────────
TABLES = ["events", "audit_log", "engine_runs", "algos", "algo_versions"]


@pytest.fixture
def trading(desk):  # noqa: F811
    """The desk with a program running. (press a button, db)"""
    client, h, db = desk
    register(db, "og", READER)
    assert client.post("/api/algos/og/start", json={"mode": "paper"}, headers=h).status_code == 200 and running()
    return lambda path, **body: client.post(path, json=body, headers=h), db


@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize("path,body", [("/api/algos/og/stop", {}), ("/api/control/flatten", {"confirm": "FLATTEN", "algo_id": "og"}),
                                       ("/api/control/nuke", {"confirm": "NUKE ALL"})])
def test_a_stop_reaches_its_program(trading, phone, table, path, body):
    press, db = trading
    damage(db, table)
    r = press(path, **body)
    assert r.status_code == 200, r.text
    assert not running() and "disk may be full" not in r.json()["detail"]
    if table in ("events", "audit_log", "engine_runs"):     # where a stop leaves its records
        assert "database is damaged" in r.json()["detail"]
    assert wait_for(lambda: any(k == "db_damaged" for k, *_ in phone)), "said on the phone, whichever table it is"


@pytest.mark.parametrize("path,body", [("/api/control/flatten", {"confirm": "FLATTEN", "algo_id": "og"}),
                                       ("/api/control/nuke", {"confirm": "NUKE ALL"})])
def test_a_stop_does_not_wait_for_what_its_program_last_said(trading, monkeypatch, path, body):
    """Both first read the program's status, to say what it held. Where that part of the file is damaged they ended
    there, with nothing stopped."""
    press, _db = trading
    real = Database.kv_get

    def kv_get(self, key, default=None):
        if key.startswith("snapshot"):
            raise Damaged("database disk image is malformed")
        return real(self, key, default)

    monkeypatch.setattr(Database, "kv_get", kv_get)
    r = press(path, **body)
    assert r.status_code == 200, r.text
    assert not running() and "Angel One app" in r.json()["detail"]


@pytest.mark.parametrize("table", TABLES)
def test_a_halt_reaches_its_program_and_leaves_it_running(trading, phone, table):
    from app import program_control

    press, db = trading
    damage(db, table)
    r = press("/api/control/halt", algo_id="og")
    assert r.status_code == 200, r.text
    assert program_control.read("og")["entries"] == "halt" and running()


def test_a_start_that_worked_is_never_answered_as_one_that_did_not(desk, phone):  # noqa: F811
    """It answered an error with the program running: whoever pressed it would think nothing was trading."""
    client, h, db = desk
    register(db, "og", READER)
    damage(db, "events")
    r = client.post("/api/algos/og/start", json={"mode": "paper"}, headers=h)
    assert (r.status_code == 200) == running(), r.text


def test_what_cannot_be_done_says_why_and_what_to_do(desk, phone):  # noqa: F811
    client, h, db = desk
    damage(db, "trades")
    r = client.get("/api/trades", headers=h)
    assert r.status_code == 503, r.text
    assert "database is damaged" in r.json()["detail"] and "section 5" in r.json()["detail"]
    assert r.headers["retry-after"]


def test_nobody_gets_in_when_the_sessions_cannot_be_read(trading, phone):
    """The one case in which a stop from the dashboard does not work: who is asking cannot be checked. The desk's own
    stop, at the end of the session, still does; the runbook says how to stop one on the server (section 1)."""
    from app.deps import ctx

    press, db = trading
    damage(db, "kv")
    r = press("/api/algos/og/stop")
    assert r.status_code == 503 and "database is damaged" in r.json()["detail"] and running()
    assert wait_for(lambda: any(k == "db_damaged" for k, *_ in phone))
    assert ctx().fleet.stop("og", reason="session ended", manual=False)["ok"] and not running()
