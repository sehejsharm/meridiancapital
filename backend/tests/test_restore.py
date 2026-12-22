"""Putting a backup back (deploy/restore.sh), run for real against a scratch VM.

The runbook used to say: copy the backup over meridian.db. That leaves the old database's meridian.db-wal beside it,
and SQLite folds whatever -wal it finds into the file: with an hour of trading in it, the restored database was ruined
("database disk image is malformed") while the desk still answered as if all were well (22 Dec 2026)."""

from __future__ import annotations

import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from app import devices
from shared.db import Database
from tests.test_deploy_safety import DEPLOY, box, run  # noqa: F401  (box is a fixture)

# What systemctl was told, and what the data folder held at that moment.
SYSTEMCTL = """#!/bin/bash
echo "$* | $(cd "$MERIDIAN_DATA_DIR" && ls meridian.db* 2>/dev/null | tr '\\n' ' ')" >> "$MERIDIAN_DATA_DIR/../systemctl.log"
[[ "$1" != "${FAIL_ON:-none}" ]]
"""


def query(path, sql: str):
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return con.execute(sql).fetchall()
    finally:
        con.close()


def let_go(db: Database) -> None:
    """Close this process's connection as a stopped service has, leaving the -wal as a killed one does."""
    slot = db._slot()
    if slot.conn is not None:
        slot.conn.close()
        slot.conn = None


def write_on(box, lines: int = 400) -> None:  # noqa: F811
    """What a desk writes after the backup, in a process that is then killed: its -wal stays behind."""
    code = f"""
import os, sys
sys.path.insert(0, {str(DEPLOY.parent)!r})
from shared.db import Database
db = Database({str(box["data"] / "meridian.db")!r})
for i in range({lines}):
    db.add_event("info", f"after the backup {{i}} " + "x" * 300, source="program", algo_id="og")
os._exit(0)
"""
    subprocess.run([sys.executable, "-c", code], check=True, env={**os.environ, "MERIDIAN_JWT_SECRET": "x" * 48})
    assert (box["data"] / "meridian.db-wal").stat().st_size > 100_000


@pytest.fixture
def vm(box, tmp_path):  # noqa: F811
    """The scratch VM with an armed algorithm on real money, a backup, and an hour of work after it. Its services
    are stand-ins that note when they were told what."""
    db = box["db"]
    db.upsert_algo("og", "Og", kind="uploaded")
    db.set_algo_fields("og", mode="live", enabled=1)
    assert run("backup.sh", box).returncode == 0
    let_go(db)
    write_on(box)
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "systemctl").write_text(SYSTEMCTL)
    (bin_ / "curl").write_text("#!/bin/bash\nexit ${HEALTH:-0}\n")
    for f in bin_.iterdir():
        f.chmod(0o755)
    box["env"]["PATH"] = f"{bin_}:{os.environ['PATH']}"
    box["log"] = tmp_path / "systemctl.log"
    return box


def restored(vm) -> Path:
    return vm["data"] / "meridian.db"


def asides(vm) -> list[Path]:
    return sorted(vm["data"].parent.glob("data.before-restore-*"))


def held(folder) -> dict[str, bytes]:
    """What the database holds: the file and its -wal. (-shm is only an index of the -wal, which readers write in.)"""
    return {name: (folder / name).read_bytes() for name in ("meridian.db", "meridian.db-wal")}


# ── the database it leaves ───────────────────────────────────────────────────
def test_the_old_way_ruins_it_and_this_does_not(vm, tmp_path):
    """The proof that the -wal has to go: the same backup, put back both ways."""
    import gzip

    old = tmp_path / "old-way"
    old.mkdir()
    newest = sorted((vm["data"] / "backups").glob("meridian-*.db.gz"))[-1]
    for name in ("meridian.db-wal", "meridian.db-shm"):
        shutil.copy(vm["data"] / name, old / name)
    (old / "meridian.db").write_bytes(gzip.decompress(newest.read_bytes()))
    con = sqlite3.connect(old / "meridian.db")
    try:
        lines = con.execute("SELECT COUNT(*) FROM events WHERE message LIKE 'after the backup%'").fetchone()[0]
        ruined = lines > 0 or con.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
    except sqlite3.DatabaseError:
        ruined = True
    con.close()
    assert ruined, "the old database's last pages are in the restored one"

    r = run("restore.sh", vm, "--yes")
    assert r.returncode == 0, r.stderr
    assert query(restored(vm), "PRAGMA integrity_check") == [("ok",)]
    assert query(restored(vm), "SELECT COUNT(*) FROM events WHERE message LIKE 'after the backup%'") == [(0,)]
    assert query(restored(vm), "SELECT COUNT(*) FROM trades") == [(3,)]


def test_nothing_is_armed_and_nobody_is_signed_in(vm):
    """The backup says "armed, on real money". Since then it may have been stopped, or moved to paper."""
    r = run("restore.sh", vm, "--yes")
    assert r.returncode == 0, r.stderr
    assert query(restored(vm), "SELECT enabled, mode FROM algos WHERE id='og'") == [(0, "live")]
    assert "NOTHING STARTS BY ITSELF NOW" in r.stdout and "- Og (REAL MONEY)" in r.stdout
    db = Database(restored(vm))
    import time

    now = time.time()
    assert abs(int(db.kv_get(devices.K_SESSIONS_AFTER)) - now * 1000) < 60_000
    old = {"iatms": int((now - 600) * 1000), "iat": int(now - 600), "dev": "d1"}
    assert devices.session_problem(db, old) == "every session was signed out — sign in again"


def test_the_restore_itself_is_on_record(vm):
    r = run("restore.sh", vm, "--yes")
    assert r.returncode == 0, r.stderr
    db = Database(restored(vm))
    from app import audit

    (row,) = [a for a in db.audit_tail(5) if a["action"] == "database.restore"]
    assert "restored from the backup of" in row["detail"] and "meridian-" in row["detail"]
    assert audit.verify(db)["ok"], "the audit chain still holds"
    assert any("restored from the backup" in e["message"] and e["level"] == "warn" for e in db.events(5))


def test_partners_are_signed_out_too(vm):
    from app.fund import models

    db = vm["db"]
    models.ensure(db)
    with db.conn() as c:
        c.execute("INSERT INTO fund_logins(investor_id, username, password_hash, totp_secret, session_id, created_ms) "
                  "VALUES(1, 'demo', 'x', 'x', 'the-session-they-had', 1)")
    assert run("backup.sh", vm).returncode == 0
    let_go(db)
    assert run("restore.sh", vm, "--yes").returncode == 0
    ((session,),) = query(restored(vm), "SELECT session_id FROM fund_logins")
    assert session != "the-session-they-had" and len(session) == 32


# ── how it gets there ────────────────────────────────────────────────────────
def test_all_of_the_old_database_is_kept_together_and_can_be_put_back(vm):
    before = held(vm["data"])
    r = run("restore.sh", vm, "--yes")
    assert r.returncode == 0, r.stderr
    (aside,) = asides(vm)
    assert held(aside) == before
    assert sorted(p.name for p in vm["data"].glob("meridian.db*")) == ["meridian.db"], "no -wal of either is left"
    r = run("restore.sh", vm, "--yes", str(aside / "meridian.db"))          # what the script says to do to go back
    assert r.returncode == 0, r.stderr
    assert query(restored(vm), "SELECT COUNT(*) FROM events WHERE message LIKE 'after the backup%'") == [(400,)]


def test_the_services_are_stopped_before_and_started_after(vm):
    r = run("restore.sh", vm, "--yes")
    assert r.returncode == 0, r.stderr
    stop, start = vm["log"].read_text().splitlines()
    assert stop.startswith("stop meridian-api meridian-feed |") and "meridian.db-wal" in stop
    assert start.startswith("start meridian-api meridian-feed |") and "wal" not in start and "meridian.db" in start
    assert "The desk was down for" in r.stdout


def test_it_belongs_to_whom_the_old_one_did(vm):
    db = vm["data"] / "meridian.db"
    db.chmod(0o640)
    was = db.stat()
    assert run("restore.sh", vm, "--yes").returncode == 0
    now = db.stat()
    assert (now.st_uid, now.st_gid, now.st_mode) == (was.st_uid, was.st_gid, was.st_mode) and now.st_ino != was.st_ino


def test_what_will_be_lost_is_said_and_nothing_is_done_without_the_word(vm):
    before = held(vm["data"])
    r = subprocess.run(["bash", str(DEPLOY / "restore.sh")], env=vm["env"], input="yes\n", capture_output=True, text=True,
                       check=False)
    assert r.returncode == 1 and "Nothing was changed" in r.stderr
    assert "It is whole: 3 trades (the last on 2026-11-04)" in r.stdout
    assert "NOT in it: 400 journal lines." in r.stdout
    assert not vm["log"].exists() and asides(vm) == []
    assert held(vm["data"]) == before
    assert list(vm["data"].parent.glob("data.restore-*")) == [], "nor is the unpacked copy left behind"
    r = subprocess.run(["bash", str(DEPLOY / "restore.sh")], env=vm["env"], input="RESTORE\n", capture_output=True,
                       text=True, check=False)
    assert r.returncode == 0, r.stderr


# ── what it refuses, with nothing touched ────────────────────────────────────
def untouched(vm, r) -> None:
    assert r.returncode == 1 and "Nothing was changed" in r.stderr, r.stdout + r.stderr
    assert not vm["log"].exists() and asides(vm) == [] and (vm["data"] / "meridian.db-wal").exists()


def test_a_backup_that_is_damaged_is_refused(vm):
    import gzip

    newest = sorted((vm["data"] / "backups").glob("meridian-*.db.gz"))[-1]
    whole = gzip.decompress(newest.read_bytes())
    for bad in (gzip.compress(b"not a database at all"), newest.read_bytes()[:-2000],
                gzip.compress(whole[:40_960] + b"\xff" * 40_960 + whole[81_920:])):
        newest.write_bytes(bad)
        untouched(vm, run("restore.sh", vm, "--yes"))


def test_a_database_that_is_not_the_desks_is_refused(vm, tmp_path):
    other = tmp_path / "other.db"
    con = sqlite3.connect(other)
    con.execute("CREATE TABLE a(b)")
    con.commit()
    con.close()
    r = run("restore.sh", vm, "--yes", str(other))
    untouched(vm, r)
    assert "it has no trades, events" in r.stderr


def test_an_encrypted_one_needs_its_passphrase(vm):
    vm["env"]["MERIDIAN_BACKUP_PASSPHRASE"] = "correct horse"
    assert run("backup.sh", vm).returncode == 0
    vm["env"]["MERIDIAN_BACKUP_PASSPHRASE"] = "wrong"
    r = run("restore.sh", vm, "--yes")
    untouched(vm, r)
    assert "not the one it was made with" in r.stderr
    del vm["env"]["MERIDIAN_BACKUP_PASSPHRASE"]
    assert "not in" in run("restore.sh", vm, "--yes").stderr
    vm["env_file"].write_text("MERIDIAN_BACKUP_PASSPHRASE='correct horse'\n")
    r = run("restore.sh", vm, "--yes")
    assert r.returncode == 0, r.stderr
    assert "correct horse" not in r.stdout + r.stderr


def test_no_room_and_no_backup_are_refused(vm):
    vm["env"]["MERIDIAN_BACKUP_SPARE_MB"] = str(10 ** 9)
    r = run("restore.sh", vm, "--yes")
    untouched(vm, r)
    assert "NO ROOM" in r.stderr
    for f in (vm["data"] / "backups").glob("meridian-*"):
        f.unlink()
    assert "There is no backup in" in run("restore.sh", vm, "--yes").stderr


def test_a_database_still_in_use_is_not_touched_and_the_desk_comes_back(vm):
    con = sqlite3.connect(vm["data"] / "meridian.db")
    con.execute("SELECT COUNT(*) FROM trades").fetchone()
    try:
        r = run("restore.sh", vm, "--yes")
    finally:
        con.close()
    assert r.returncode == 1 and "still has the database open" in r.stderr and str(os.getpid()) in r.stderr
    assert asides(vm) == []
    assert [x.split()[0] for x in vm["log"].read_text().splitlines()] == ["stop", "start"], "started again"


def test_a_desk_that_does_not_answer_afterwards_is_said_with_the_way_back(vm, monkeypatch):
    vm["env"]["HEALTH"] = "7"
    (Path(vm["env"]["PATH"].split(":")[0]) / "sleep").write_text("#!/bin/bash\nexit 0\n")
    (Path(vm["env"]["PATH"].split(":")[0]) / "sleep").chmod(0o755)
    r = run("restore.sh", vm, "--yes")
    assert r.returncode == 1 and "THE DESK DOES NOT ANSWER" in r.stderr
    assert f"restore.sh {asides(vm)[0]}/meridian.db" in r.stderr


# ── which one, and what is running ───────────────────────────────────────────
def test_the_newest_is_taken_a_link_never_and_they_can_be_listed(vm, tmp_path):
    folder = vm["data"] / "backups"
    (first,) = folder.glob("meridian-*.db.gz")
    an_hour_ago = first.stat().st_mtime - 3600
    os.utime(first, (an_hour_ago, an_hour_ago))
    let_go(Database(restored(vm)))
    assert run("backup.sh", vm, "--hourly").returncode == 0
    (hourly,) = folder.glob("meridian-hourly-*.db.gz")
    (folder / "meridian-zzz.db.gz").symlink_to(tmp_path / "elsewhere")
    listed = run("restore.sh", vm, "--list").stdout.splitlines()
    assert [line.split()[-1] for line in listed] == [str(first), str(hourly)] and "IST" in listed[0]
    assert f"Unpacking {hourly.name}" in run("restore.sh", vm, "--yes").stdout


def test_a_program_the_backup_does_not_know_is_named_before_anything_is_done(vm):
    """Uploaded and started after the backup: the restored desk would neither show it nor be able to stop it."""
    (vm["data"] / "engine-new_one.pid").write_text(str(os.getpid()))
    (vm["data"] / "engine-og.pid").write_text(str(os.getpid()))
    (vm["data"] / "engine-gone.pid").write_text("999999999")
    r = subprocess.run(["bash", str(DEPLOY / "restore.sh")], env=vm["env"], input="no\n", capture_output=True, text=True,
                       check=False)
    assert r.stdout.count("WARNING") == 1 and "new_one is running" in r.stdout
    assert f"sudo kill -INT {os.getpid()}" in r.stdout


def test_the_runbook_says_to_use_it_and_moves_all_the_files_when_done_by_hand():
    text = (DEPLOY.parent.parent / "docs" / "RUNBOOK.md").read_text()
    section = text[text.index("## 5. Restoring the database"):text.index("### Recovery point")]
    assert "sudo bash backend/deploy/restore.sh" in section
    assert "meridian.db-wal" in section and "meridian.db-shm" in section
