"""The server's disk fills up: room is kept back for that day, a backup does not cause it, and a program written from
the template goes on managing its trade (tests/test_cannot_write.py is what the desk itself does then)."""

from __future__ import annotations

import csv
import json
import os
import resource
import signal
import subprocess
import sys
import time

import pytest

from app import notify, room
from tests.test_deploy_safety import box, run  # noqa: F401  (box is a fixture)
from tests.test_program_template import TEMPLATE
from tests.test_programs import wait_for

MB = 1024 * 1024


# ── room kept back (app/room.py) ─────────────────────────────────────────────
@pytest.fixture
def kept(tmp_path):
    """8 MB kept back on a disk whose free space the test decides. (room, set the free space, what was told)"""
    told = []
    r = room.Room(tmp_path, 8 * MB, tell=lambda given_up, free: told.append((given_up, free // MB)))
    free = [100]
    r.free = lambda: free[0] * MB
    return r, lambda mb: free.__setitem__(0, mb), told


def test_room_is_held_given_up_when_the_disk_is_nearly_full_and_held_again(kept):
    r, free, told = kept
    r.check()
    st = r.path.stat()
    assert st.st_size == 8 * MB and st.st_blocks * 512 >= 8 * MB, "really taken, not only a size"
    assert st.st_mode & 0o077 == 0 and told == []
    free(3)
    r.check()
    assert r.path.exists(), "not yet"
    free(1)
    r.check()
    assert not r.path.exists()
    assert wait_for(lambda: told == [(True, 1)])
    free(30)
    r.check()
    r.check()
    assert not r.path.exists() and len(told) == 1, "not taken back at the first few free megabytes"
    free(41)
    r.check()
    assert r.path.exists() and wait_for(lambda: told[1:] == [(False, 41)])


def test_room_already_held_is_kept_by_the_next_start_and_taken_quietly_by_the_first(kept, tmp_path):
    r, _free, told = kept
    r.check()
    before = r.path.stat().st_ino
    again = room.Room(tmp_path, 8 * MB, tell=lambda *a: told.append(a))
    again.free = r.free
    again.check()
    assert again.path.stat().st_ino == before and told == []


def test_a_disk_without_the_room_to_spare_is_left_alone(kept):
    r, free, told = kept
    free(40)
    r.check()
    assert not r.path.exists() and told == []


def test_what_goes_wrong_with_it_never_reaches_the_caller(kept, monkeypatch, tmp_path):
    r, _free, _told = kept

    def no_space(*_a):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "posix_fallocate", no_space)
    r.check()
    assert list(tmp_path.iterdir()) == [], "nor leaves a half-made file"
    room.Room(tmp_path / "gone", 8 * MB).check()
    room.Room(tmp_path, 0).check()
    assert list(tmp_path.iterdir()) == []


def test_it_is_looked_at_in_every_round_even_when_nothing_can_be_saved(tmp_db):
    from app.program_output import ProgramOutput
    from tests.test_cannot_write import held

    class NoPrograms:
        def all(self):
            return {}

    looks = []
    follower = ProgramOutput(tmp_db, NoPrograms(), room=type("R", (), {"check": lambda self: looks.append(1)})())
    with held(tmp_db):
        follower.pump()
    assert looks == [1]


def test_the_operator_is_told_what_is_left_and_what_uses_the_disk(tmp_db, monkeypatch):
    sent = []
    monkeypatch.setattr(notify, "deliver", lambda *a, **k: sent.append(a) or {})
    (tmp_db.path.parent / "backups").mkdir()
    (tmp_db.path.parent / "backups" / "a.gz").write_bytes(b"x" * 3 * MB)
    notify.disk_full(tmp_db, True, 610 * MB, 512 * MB)
    notify.disk_full(tmp_db, False, 9000 * MB, 512 * MB)
    assert [(s[2], s[3]) for s in sent] == [("disk_full", "critical"), ("disk_ok", "info")]
    assert "610 MB are free" in sent[0][1] and "backups 3 MB" in sent[0][1]
    assert any("disk is full" in e["message"] and e["level"] == "critical" for e in tmp_db.events(5))
    from app import escalation
    assert escalation.RESOLVES["disk_ok"] == "disk_full", "its reminders stop"


def test_the_service_keeps_room_and_a_new_vm_does_not_get_a_copy_of_it():
    from tests.test_deploy_safety import DEPLOY

    unit = (DEPLOY / "meridian-api.service").read_text()
    assert unit.index("Environment=MERIDIAN_RESERVE_MB=512") < unit.index("EnvironmentFile="), "the env file wins"
    assert f"--exclude='./{room.NAME}'" in (DEPLOY / "migrate.sh").read_text()


# ── a backup does not fill the disk ──────────────────────────────────────────
def test_a_backup_without_room_for_it_writes_nothing_and_says_so(box):  # noqa: F811
    assert run("backup.sh", box).returncode == 0
    folder = box["data"] / "backups"
    before = {p.name: p.stat().st_mtime for p in folder.iterdir()}
    box["env"]["MERIDIAN_BACKUP_SPARE_MB"] = str(10 ** 9)            # as if the disk were nearly full
    r = run("backup.sh", box, "--hourly")
    assert r.returncode == 1 and "NO ROOM FOR A BACKUP" in r.stderr, "the timer's service fails: it is not passed over"
    after = {p.name: p.stat().st_mtime for p in folder.iterdir()}
    assert after.pop("last-backup-failure.json") and after == before


# ── a program written from the template ──────────────────────────────────────
def program_that_buys(folder):
    """The template with a made-up signal and price, in its paper mode: it enters at once and holds."""
    src = TEMPLATE.read_text(encoding="utf-8")
    for a, b in (('ENTRY_START = "10:15"', 'ENTRY_START = "00:00"'), ('ENTRY_CUTOFF = "14:00"', 'ENTRY_CUTOFF = "24:00"'),
                 ('FORCE_CLOSE = "15:10"', 'FORCE_CLOSE = "24:00"'), ("LOOP_SEC = 2.0", "LOOP_SEC = 0.1"),
                 ('    return ""\n\n\ndef choose_strike', '    return "CE"\n\n\ndef choose_strike'),
                 ("return None  # >>> BROKER: underlying index LTP", "return 24500.0"),
                 ("return None  # >>> BROKER: option LTP", "return 100.0"),
                 ('expiry = ""   #', 'expiry = "2026-12-29"   #'), ('tsym = ""     #', 'tsym = "NIFTY29DEC2624500CE"     #')):
        assert src.count(a) == 1, a
        src = src.replace(a, b)
    path = folder / "og.py"
    path.write_text(src, encoding="utf-8")
    return path


class Running:
    """It runs as the desk runs it, its output going to a file, on a disk the test can fill for it alone: past the
    limit set here every write of this process fails, a printed line included."""

    def __init__(self, folder):
        self.folder, self.out = folder, folder / "og.out"
        with self.out.open("wb") as out:
            self.proc = subprocess.Popen([sys.executable, "-u", str(program_that_buys(folder)), "--paper"], cwd=folder,
                                         stdout=out, stderr=subprocess.STDOUT, env={"PATH": os.environ["PATH"]})

    def disk(self, full: bool) -> None:
        resource.prlimit(self.proc.pid, resource.RLIMIT_FSIZE, (0 if full else resource.RLIM_INFINITY,
                                                                resource.RLIM_INFINITY))

    def printed(self) -> str:
        return self.out.read_text(encoding="utf-8")

    def json(self, name):
        return json.loads((self.folder / name).read_text(encoding="utf-8"))

    def trades(self) -> list[dict]:
        path = self.folder / "og_trades_paper.csv"
        return list(csv.DictReader(path.open(encoding="utf-8"))) if path.exists() else []


@pytest.fixture
def program(tmp_path):
    p = Running(tmp_path)
    try:
        assert wait_for(lambda: "ENTER CE 24500" in p.printed()), p.printed()
        yield p
    finally:
        if p.proc.poll() is None:
            p.proc.kill()
        p.proc.wait()


def test_a_program_goes_on_with_its_trade_while_the_disk_is_full(program):
    program.disk(full=True)
    stamp = program.json("og_status.json")["ts"]
    time.sleep(1.2)
    assert program.proc.poll() is None, program.printed()
    program.disk(full=False)
    assert wait_for(lambda: program.json("og_status.json")["ts"] > stamp)
    assert program.json("og_status.json")["position"]["tsym"] == "NIFTY29DEC2624500CE"


def test_a_trade_sold_with_the_disk_full_is_written_down_whole_and_once_when_there_is_room(program):
    program.disk(full=True)
    program.proc.send_signal(signal.SIGINT)
    time.sleep(0.3)
    assert program.proc.poll() is None and program.trades() == [], "sold, and waiting a moment to write it down"
    program.disk(full=False)
    assert program.proc.wait(10) == 0, program.printed()
    rows = program.trades()
    assert len(rows) == 1 and rows[0]["reason"] == "STOPPED" and rows[0]["net"] and rows[0]["equity"]
    assert program.json("og_state_paper.json")["position"] is None
    printed = program.printed()
    assert "STATE FILE COULD NOT BE SAVED" in printed and "EXIT STOPPED CE 24500" in printed and "Traceback" not in printed


def test_a_stop_ends_even_if_there_is_never_room(program):
    program.disk(full=True)
    program.proc.send_signal(signal.SIGINT)
    assert program.proc.wait(10) == 0


def test_a_trade_that_could_never_be_written_down_is_in_the_log_with_its_figures(program):
    (program.folder / "og_trades_paper.csv").mkdir()        # nothing can be written there
    program.proc.send_signal(signal.SIGINT)
    assert program.proc.wait(10) == 0
    (line,) = [x for x in program.printed().splitlines() if "NOT IN THE TRADES FILE" in x]
    row = json.loads(line[line.index("{"):])
    assert (row["tsym"], row["reason"], row["entry_prem"], row["exit_prem"]) == ("NIFTY29DEC2624500CE", "STOPPED", 100.0, 100.0)


def test_no_new_trade_is_taken_that_could_not_be_written_down(tmp_path):
    p = Running(tmp_path)
    p.disk(full=True)                    # before it has signed in
    try:
        time.sleep(1.5)
        p.disk(full=False)
        assert wait_for(lambda: "ENTER CE" in p.printed()), p.printed()
        entered = p.printed().index("ENTER CE")
        assert "STATE FILE COULD NOT BE SAVED" in p.printed()[:entered] and "state file saved again" in p.printed()[:entered]
    finally:
        p.proc.kill()
        p.proc.wait()
