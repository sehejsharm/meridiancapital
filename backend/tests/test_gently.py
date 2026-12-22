"""Backups leave the disk to the trader (deploy/gently.py), and Ubuntu's updates leave it the session.

A copy written in one go fills the disk's queue, and every other write on the machine waits behind it: the
trading program's own files for seconds, every hour of the session. So: nothing large waits to be written, the
copy is of one moment although the desk writes all the while, and it ends.
"""

from __future__ import annotations

import gzip
import importlib.util
import io
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from shared.db import Database
from tests.test_deploy_safety import DEPLOY, box, run  # noqa: F401 (box is a fixture)


@pytest.fixture
def gently(monkeypatch):
    """(module, sizes at each flush, rests taken). The rests are noted, not slept."""
    spec = importlib.util.spec_from_file_location("gently", DEPLOY / "gently.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sizes, rests = [], []
    real = mod._flush
    monkeypatch.setattr(mod, "_flush", lambda fd: (sizes.append(os.fstat(fd).st_size), real(fd)))
    monkeypatch.setattr(mod.time, "sleep", rests.append)
    return mod, sizes, rests


def _database(path, mb: int) -> Database:
    db = Database(path)
    with db.conn() as c:
        c.execute("BEGIN")
        c.executemany("INSERT INTO events(ts, level, source, message, algo_id) VALUES('2026-12-22T10:00:00', 'info', "
                      "'program', ?, 'og')", ((f"{i} " + "x" * 1000,) for i in range(mb * 1000)))
        c.execute("COMMIT")
    return db


def _steps(sizes: list[int]) -> list[int]:
    return [b - a for a, b in zip([0, *sizes], sizes)]


def test_a_snapshot_never_has_much_waiting_for_the_disk(gently, tmp_path):
    mod, sizes, rests = gently
    _database(tmp_path / "live.db", 12)
    mod.snapshot(str(tmp_path / "live.db"), str(tmp_path / "copy.db"))
    size = (tmp_path / "copy.db").stat().st_size
    assert size > 12_000_000
    # SQLite keeps up to 2 MB of the copy to itself before it writes any of it.
    assert max(_steps(sizes)) < 3_000_000, "never written in one go: that is what held up everyone else"
    assert sizes[-1] == size, "and all of it is on the disk when the copy is done"
    assert len(rests) == len(sizes) and all(0 < r <= mod.MAX_REST for r in rests), "the disk rests after each piece"


def test_what_comes_in_is_written_whole_and_in_pieces(gently, tmp_path):
    mod, sizes, rests = gently
    data = os.urandom(3 * mod.PIECE + 1234)
    mod.write(io.BytesIO(data), str(tmp_path / "out"))
    assert (tmp_path / "out").read_bytes() == data
    assert _steps(sizes) == [mod.PIECE] * 3 + [1234] and len(rests) == 4


def test_the_rest_is_twice_as_long_as_the_piece_took(gently, tmp_path, monkeypatch):
    mod, _sizes, rests = gently
    clock = iter([0.0, 10.0, 10.05, 11.0, 20.0, 25.0, 26.0])       # opened; began, done, again; began, done, again
    monkeypatch.setattr(mod.time, "monotonic", lambda: next(clock))
    mod.write(io.BytesIO(b"x" * (2 * mod.PIECE)), str(tmp_path / "out"))
    assert rests == [pytest.approx(0.1), mod.MAX_REST], "and never so long that a held-up disk stops the copy"


def test_a_snapshot_of_a_database_being_written_to_is_of_one_moment_and_ends(tmp_path):
    """Made in pieces, SQLite's copy begins again whenever another connection has written: with the desk
    writing all day it would never end."""
    db = _database(tmp_path / "live.db", 8)
    stop, saved = threading.Event(), [0]

    def desk():
        while not stop.is_set():
            with db.conn() as c:                                     # two rows in one save: both or neither
                c.execute("BEGIN IMMEDIATE")
                for name in ("a", "b"):
                    c.execute("INSERT INTO kv(key, value, updated_ts) VALUES(?, ?, 'now') ON CONFLICT(key) "
                              "DO UPDATE SET value = excluded.value", (name, str(saved[0])))
                c.execute("COMMIT")
            saved[0] += 1
            time.sleep(0.002)

    writer = threading.Thread(target=desk)
    writer.start()
    try:
        until = time.monotonic() + 20
        while saved[0] < 5 and writer.is_alive() and time.monotonic() < until:
            time.sleep(0.01)
        before = saved[0]
        assert before >= 5, "the stand-in for the desk is not writing"
        done = subprocess.run([os.sys.executable, "-I", str(DEPLOY / "gently.py"), "snapshot",
                               str(tmp_path / "live.db"), str(tmp_path / "copy.db")],
                              capture_output=True, text=True, timeout=60, check=False)
        during = saved[0] - before
    finally:
        stop.set()
        writer.join(timeout=40)
    assert done.returncode == 0, done.stderr
    assert during > 10, "the desk went on saving while the copy was made"
    copy = sqlite3.connect(tmp_path / "copy.db")
    a, b = (copy.execute("SELECT value FROM kv WHERE key = ?", (k,)).fetchone()[0] for k in ("a", "b"))
    assert a == b and before - 1 <= int(a) < saved[0]
    assert copy.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 8000
    copy.close()


def test_a_damaged_database_fails_the_snapshot(gently, tmp_path):
    mod, _sizes, _rests = gently
    _database(tmp_path / "live.db", 4)
    with sqlite3.connect(tmp_path / "live.db") as c:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    with open(tmp_path / "live.db", "r+b") as fh:
        fh.seek(2_000_000)
        fh.write(os.urandom(200_000))
    with pytest.raises((SystemExit, sqlite3.DatabaseError)) as failed:
        mod.snapshot(str(tmp_path / "live.db"), str(tmp_path / "copy.db"))
    assert not isinstance(failed.value, SystemExit) or "integrity check failed" in str(failed.value)


def test_a_copy_that_cannot_be_encrypted_is_kept_and_said_to_be_unencrypted(box, tmp_path):  # noqa: F811
    """Compressing and encrypting are one pass now: when it fails, the plain copy is made after all."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "openssl").write_text("#!/bin/sh\nhead -c 100000 >/dev/null\nexit 1\n")
    (bin_ / "openssl").chmod(0o755)
    box["env"]["PATH"] = f"{bin_}:{os.environ['PATH']}"
    box["env_file"].write_text("MERIDIAN_BACKUP_PASSPHRASE=correct horse battery\n"
                               "MERIDIAN_BACKUP_URL=https://backup.invalid/o/\n")
    r = run("backup.sh", box)
    assert r.returncode == 1 and "ENCRYPTION FAILED" in r.stderr
    folder = box["data"] / "backups"
    assert not list(folder.glob("*.enc"))
    kept = list(folder.glob("meridian-*.db.gz"))
    assert len(kept) == 1 and gzip.decompress(kept[0].read_bytes())[:15] == b"SQLite format 3"
    last = json.loads((folder / "last-backup.json").read_text())
    assert last["encrypted"] is False and last["off_machine"] == "failed" and last["file"] == kept[0].name


def test_a_full_disk_fails_the_backup_and_keeps_the_old_ones(box, tmp_path):  # noqa: F811
    assert run("backup.sh", box).returncode == 0
    before = sorted(p.name for p in (box["data"] / "backups").iterdir())
    broken = tmp_path / "python3"
    broken.write_text('#!/bin/sh\ncase "$*" in *"gently.py write"*) head -c 1000 >/dev/null; '
                      'echo "No space left on device" >&2; exit 1;; esac\nexec python3 "$@"\n')
    broken.chmod(0o755)
    box["env"]["MERIDIAN_PYTHON"] = str(broken)
    time.sleep(1.1)                                                  # another second: another name
    r = run("backup.sh", box)
    assert r.returncode != 0 and "No space left on device" in r.stderr
    assert sorted(p.name for p in (box["data"] / "backups").iterdir()) == ["last-backup-failure.json", *before]


@pytest.mark.parametrize("name", ["apt-daily.timer", "apt-daily-upgrade.timer"])
def test_ubuntu_updates_itself_at_night_not_in_the_session(name):
    conf = (DEPLOY / f"{name}.conf").read_text()
    settings = [line for line in conf.splitlines() if line and not line.startswith("#")]
    assert settings[:2] == ["[Timer]", "OnCalendar="], "Ubuntu's own time is cleared first: it would stay beside ours"
    at = re.fullmatch(r"OnCalendar=\*-\*-\* (\d\d):(\d\d):00 UTC", settings[2])
    delay = int(re.fullmatch(r"RandomizedDelaySec=(\d+)m", settings[3])[1])
    assert at and settings[4:] == ["Persistent=false"], "a missed night never runs at boot, which may be in the session"
    first = datetime(2026, 12, 22, int(at[1]), int(at[2]), tzinfo=timezone.utc)
    ist = timezone(timedelta(hours=5, minutes=30))
    for when in (first, first + timedelta(minutes=delay + 60)):      # an hour for the updates themselves
        assert when.astimezone(ist).hour < 8, when
    install = (DEPLOY / "install.sh").read_text()
    assert name in install and '"$APP_DIR/backend/deploy/${timer}.conf"' in install
