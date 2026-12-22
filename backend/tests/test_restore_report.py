"""Restore-test automation: the script records its duration, and every new result reaches the alert channel once."""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

from app import backups, upkeep
from tests.test_deploy_safety import box, run  # noqa: F401  (the scratch VM fixture)


def stamp(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def _write(db, **fields):
    folder = backups.folder(db)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "last-restore-test.json").write_text(json.dumps(fields))


def test_the_restore_test_records_how_long_it_took(box):  # noqa: F811
    assert run("backup.sh", box).returncode == 0
    r = run("restore-test.sh", box)
    assert r.returncode == 0, r.stderr
    out = json.loads((box["data"] / "backups" / "last-restore-test.json").read_text())
    assert isinstance(out["duration_sec"], int) and 0 <= out["duration_sec"] < 120


def test_a_failed_restore_test_records_its_duration_too(box):  # noqa: F811
    r = run("restore-test.sh", box)                 # no backup at all
    assert r.returncode == 1
    out = json.loads((box["data"] / "backups" / "last-restore-test.json").read_text())
    assert out["ok"] is False and isinstance(out["duration_sec"], int)


def test_a_backup_that_finds_the_database_damaged_says_so_at_once_and_once(box):  # noqa: F811
    """The copy is checked page by page: it is the first to meet damage in a part nobody has opened since. It only
    failed, hour after hour, and the first anybody heard of it was the next morning's "the last backup is old"."""
    from tests.test_damaged_database import damage

    db, sent = box["db"], []
    u = upkeep.Upkeep(db, sender=lambda *a: sent.append(a) or {})
    assert run("backup.sh", box).returncode == 0
    now = datetime.now(timezone.utc)
    assert u.backup_failure(now) is None and backups.last_failure(db) is None
    good = {p.name for p in (box["data"] / "backups").iterdir()}
    damage(db, "trades")
    time.sleep(1.1)                                    # the two are told apart by the second they ended in
    for _ in range(2):
        r = run("backup.sh", box, "--hourly")
        assert r.returncode == 1, "nothing is made of a damaged database"
        assert u.backup_failure(now) is not None or len(sent) == 1
    (title, text, kind, level), = sent
    assert title == "NO BACKUP COULD BE MADE" and level == "critical" and kind == "backups"
    assert "THE DATABASE IS DAMAGED" in text and "section 5" in text
    assert good < {p.name for p in (box["data"] / "backups").iterdir()}, "the good copies are kept"
    assert "backup_failed" in [p["kind"] for p in backups.alerts(db)]


def test_a_failed_backup_is_forgotten_when_one_is_made(tmp_db):
    now, sent = datetime.now(timezone.utc), []
    u = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a) or {})
    folder = backups.folder(tmp_db)
    folder.mkdir(parents=True)

    def failed(minutes: int, why: str) -> None:
        (folder / "last-backup-failure.json").write_text(json.dumps({"ts": stamp(now + timedelta(minutes=minutes)), "why": why}))
        u.backup_failure(now)

    failed(0, "there is no room for it: 900 MB free, 1500 MB needed")
    failed(60, "there is no room for it: 850 MB free, 1500 MB needed")
    assert len(sent) == 1, "the same reason an hour later"
    (folder / "last-backup.json").write_text(json.dumps({"ts": stamp(now + timedelta(minutes=90)), "off_machine": "ok"}))
    assert u.backup_failure(now) is None and backups.alerts(tmp_db, now + timedelta(minutes=91)) == []
    failed(120, "there is no room for it: 800 MB free, 1500 MB needed")
    assert len(sent) == 2, "it is news again"


def test_a_new_pass_is_reported_once_with_its_duration(tmp_db):
    now = datetime.now(timezone.utc)
    _write(tmp_db, ts=stamp(now - timedelta(minutes=5)), ok=True, source="off-machine copy",
           backup="meridian-20261201.db.gz", detail="restored and verified: 3 trades", duration_sec=74)
    sent = []
    u = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a) or {"telegram": True})
    assert u.restore_report(now) is not None
    assert u.restore_report(now) is None            # the same result is never sent twice
    assert len(sent) == 1
    title, text, kind, level = sent[0]
    assert title == "Restore test passed" and kind == "restore_test" and level == "info"
    assert "passed, took 1 min 14 s" in text and "off-machine copy" in text
    assert any("restore test passed: took 1 min 14 s" in e["message"] for e in tmp_db.events(limit=5))


def test_a_new_failure_is_critical(tmp_db):
    now = datetime.now(timezone.utc)
    _write(tmp_db, ts=stamp(now), ok=False, source="local copy", detail="integrity check: bad", duration_sec=3)
    sent = []
    u = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a) or {})
    u.restore_report(now)
    assert sent[0][0] == "RESTORE TEST FAILED" and sent[0][3] == "critical"
    assert "FAILED, took 3 s" in sent[0][1] and "integrity check: bad" in sent[0][1]
    # With no channel configured the journal says it was not sent.
    assert any("not sent" in e["message"] for e in tmp_db.events(limit=5))


def test_an_old_result_seen_first_after_an_update_is_not_announced(tmp_db):
    now = datetime.now(timezone.utc)
    _write(tmp_db, ts=stamp(now - timedelta(days=20)), ok=True, duration_sec=40)
    sent = []
    u = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a) or {})
    assert u.restore_report(now) is None and sent == []
    # The next monthly run is news.
    _write(tmp_db, ts=stamp(now), ok=True, duration_sec=41)
    u.restore_report(now)
    assert len(sent) == 1


def test_the_report_never_carries_an_address_or_a_passphrase():
    title, text, level = backups.restore_report({"ok": True, "duration_sec": 5, "source": "local copy",
                                                 "backup": "meridian-x.db.gz", "detail": "restored and verified"})
    assert "http" not in text and "passphrase" not in text.lower()
    assert backups.duration_text(None) == "duration not recorded"
