"""What the backup scripts last did, read for the Reliability page and the alert.

``deploy/backup.sh`` (nightly) and ``deploy/restore-test.sh`` (monthly) each
leave a small JSON file in the backup folder. Neither file holds the
off-machine address or the passphrase. A backup that stopped running, an
off-machine copy that failed, and a restore test that failed or has not run
are each a reason to tell the operator: they are the failures nobody notices
until the day the backup is needed.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

BACKUP_STALE_HOURS = 36       # nightly: one missed night
RESTORE_STALE_DAYS = 45       # monthly, with slack
# A restore-test result older than this, first seen after an update, is recorded as
# already reported instead of being sent as news (it was the result of weeks ago).
REPORT_FRESH_HOURS = 24


def folder(db) -> Path:
    return Path(db.path).parent / "backups"


def _read(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _age_hours(ts: str | None, now: datetime) -> float | None:
    try:
        t = datetime.strptime(str(ts), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None
    return (now - t).total_seconds() / 3600.0


def last_failure(db) -> dict | None:
    """The last time a backup could not be made, {ts, why}, unless one has been made since."""
    failed = _read(folder(db) / "last-backup-failure.json")
    good = _read(folder(db) / "last-backup.json")
    if not failed or not failed.get("ts") or (good and str(good.get("ts") or "") >= str(failed["ts"])):
        return None
    return failed


def status(db, now: datetime | None = None) -> dict:
    """The last backup, the last restore test, and anything wrong with either."""
    now = now or datetime.now(timezone.utc)
    base = folder(db)
    backup = _read(base / "last-backup.json")
    restore = _read(base / "last-restore-test.json")
    problems: list[dict] = []
    if failed := last_failure(db):
        problems.append({"kind": "backup_failed", "level": "critical",
                         "text": f"the last backup could not be made: {failed.get('why') or 'no reason given'}"})
    if backup:
        age = _age_hours(backup.get("ts"), now)
        backup["age_hours"] = round(age, 1) if age is not None else None
        if age is None or age > BACKUP_STALE_HOURS:
            problems.append({"kind": "backup_stale", "level": "critical",
                             "text": f"the last backup is {age / 24:.1f} days old — the nightly backup has stopped"
                             if age is not None else "the last backup's time cannot be read"})
        if backup.get("off_machine") == "failed":
            problems.append({"kind": "off_machine_failed", "level": "critical",
                             "text": "the last backup could not be sent off the machine — it exists only on the VM"})
        elif backup.get("off_machine") != "ok":
            problems.append({"kind": "off_machine_missing", "level": "warning",
                             "text": "backups are kept on the VM only — set MERIDIAN_BACKUP_URL or "
                                     "MERIDIAN_BACKUP_REMOTE so a copy leaves the machine"})
    if restore:
        age = _age_hours(restore.get("ts"), now)
        restore["age_days"] = round(age / 24, 1) if age is not None else None
        if not restore.get("ok"):
            problems.append({"kind": "restore_failed", "level": "critical",
                             "text": f"the last restore test failed: {restore.get('detail') or 'no detail'}"})
        elif age is None or age > RESTORE_STALE_DAYS * 24:
            problems.append({"kind": "restore_stale", "level": "warning",
                             "text": f"the last restore test was {age / 24:.0f} days ago — it should run monthly"
                             if age is not None else "the last restore test's time cannot be read"})
    return {"backup": backup, "restore_test": restore, "problems": problems,
            "recorded": bool(backup or restore)}


def alerts(db, now: datetime | None = None) -> list[dict]:
    """The problems worth a message: everything but 'no off-machine target set', which is
    a standing condition shown on the page rather than news."""
    return [p for p in status(db, now)["problems"] if p["kind"] != "off_machine_missing"]


def duration_text(sec) -> str:
    try:
        sec = int(sec)
    except (TypeError, ValueError):
        return "duration not recorded"
    return f"took {sec // 60} min {sec % 60} s" if sec >= 60 else f"took {sec} s"


def restore_report(restore: dict) -> tuple[str, str, str]:
    """(title, text, level) for one restore-test result, as the alert channel gets it.

    Pass or fail, with how long the restore took and which copy was restored. No address,
    no passphrase and no row counts beyond what the script already wrote for the page."""
    ok = bool(restore.get("ok"))
    parts = [("passed" if ok else "FAILED") + f", {duration_text(restore.get('duration_sec'))}"]
    if restore.get("source"):
        parts.append(f"restored from the {restore['source']}" + (f" ({restore['backup']})" if restore.get("backup") else ""))
    if restore.get("detail"):
        parts.append(str(restore["detail"])[:400])
    title = "Restore test passed" if ok else "RESTORE TEST FAILED"
    return title, "\n".join(parts), "info" if ok else "critical"


def unreported_restore(db, reported: str | None, now: datetime | None = None) -> dict | None:
    """The restore-test result to send, or None. ``reported`` is the stamp of the last one sent.

    The first look after an update records an old result without sending it (``{"stale": True}``),
    so turning this on does not announce a test from weeks ago."""
    now = now or datetime.now(timezone.utc)
    restore = _read(folder(db) / "last-restore-test.json")
    if not restore or not restore.get("ts") or restore.get("ts") == reported:
        return None
    age = _age_hours(restore.get("ts"), now)
    if reported is None and (age is None or age > REPORT_FRESH_HOURS):
        return {**restore, "stale": True}
    return restore
