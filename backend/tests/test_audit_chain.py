"""The audit log is a hash chain: append-only, and any edit, removal or truncation shows."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from app import audit as audit_log
from shared import audit_chain
from shared.db import Database


def _raw(db: Database) -> sqlite3.Connection:
    c = sqlite3.connect(str(db.path), isolation_level=None)
    c.row_factory = sqlite3.Row
    return c


def _as_attacker(db: Database) -> sqlite3.Connection:
    """Someone with the database file: the triggers are just SQL they can drop."""
    c = _raw(db)
    c.execute("DROP TRIGGER IF EXISTS audit_log_no_update")
    c.execute("DROP TRIGGER IF EXISTS audit_log_no_delete")
    return c


def _fill(db: Database, n: int = 5) -> None:
    for i in range(n):
        db.audit("sehej", f"test.action{i}", f"detail {i}", "10.0.0.1")


def test_every_entry_is_sealed_and_linked(tmp_db):
    _fill(tmp_db)
    with _raw(tmp_db) as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM audit_log ORDER BY id")]
    assert all(r["hash"] and len(r["hash"]) == 64 for r in rows)
    assert rows[0]["prev_hash"] == audit_chain.GENESIS
    for a, b in zip(rows, rows[1:]):
        assert b["prev_hash"] == a["hash"]
    out = audit_log.verify(tmp_db)
    assert out["ok"] and out["checked"] == 5 and out["head"]["id"] == rows[-1]["id"]


def test_the_database_itself_refuses_edits_and_deletions(tmp_db):
    _fill(tmp_db, 2)
    with _raw(tmp_db) as c:
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            c.execute("UPDATE audit_log SET detail='rewritten' WHERE id=1")
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            c.execute("DELETE FROM audit_log WHERE id=1")
    assert audit_log.verify(tmp_db)["ok"]


def test_an_edited_entry_is_caught(tmp_db):
    _fill(tmp_db)
    with _as_attacker(tmp_db) as c:
        c.execute("UPDATE audit_log SET detail='nothing to see' WHERE id=3")
    out = audit_log.verify(tmp_db)
    assert not out["ok"]
    assert {"id": 3, "kind": "altered"}.items() <= out["problems"][0].items()


def test_a_removed_entry_is_caught(tmp_db):
    _fill(tmp_db)
    with _as_attacker(tmp_db) as c:
        c.execute("DELETE FROM audit_log WHERE id=2")
    out = audit_log.verify(tmp_db)
    kinds = {p["kind"] for p in out["problems"]}
    assert not out["ok"] and {"gap", "broken_link"} <= kinds


def test_entries_cut_off_the_end_are_caught(tmp_db):
    _fill(tmp_db)
    with _as_attacker(tmp_db) as c:
        c.execute("DELETE FROM audit_log WHERE id >= 4")
    out = audit_log.verify(tmp_db)
    assert not out["ok"] and out["problems"][-1]["kind"] == "truncated"


def test_an_entry_written_during_the_check_is_no_tampering(tmp_db, monkeypatch):
    """The rows and the head were read one after the other: whoever signed in during the check made a sound log
    look cut off at the end, and the journal got a critical line about it (29 times in the long run of Dec 2026)."""
    _fill(tmp_db)
    real, written = audit_chain.row_hash, []

    def somebody_signs_in(row, prev):
        if not written:
            written.append(True)
            tmp_db.audit("sehej", "login.success", "during the check", "10.0.0.2")
        return real(row, prev)

    monkeypatch.setattr(audit_chain, "row_hash", somebody_signs_in)
    out = audit_log.verify(tmp_db)
    assert written and out["ok"], out["problems"]
    assert out["checked"] == 5 and out["head"]["id"] == 5          # the log as it was when the check began
    after = audit_log.verify(tmp_db)
    assert after["ok"] and after["checked"] == 6
    # Nothing is left open: the next entry is written at once, and a real cut is still found.
    tmp_db.audit("sehej", "logout")
    with _as_attacker(tmp_db) as c:
        c.execute("DELETE FROM audit_log WHERE id = 7")
    assert [p["kind"] for p in audit_log.verify(tmp_db)["problems"]] == ["truncated"]


def test_a_rehashed_entry_still_breaks_the_next_link(tmp_db):
    """Recomputing an edited row's own hash is not enough: the next row names the old one."""
    _fill(tmp_db)
    with _as_attacker(tmp_db) as c:
        row = dict(c.execute("SELECT * FROM audit_log WHERE id=2").fetchone())
        row["detail"] = "forged"
        c.execute("UPDATE audit_log SET detail=?, hash=? WHERE id=2",
                  (row["detail"], audit_chain.row_hash(row, row["prev_hash"])))
    out = audit_log.verify(tmp_db)
    assert not out["ok"] and out["problems"][0] == {**out["problems"][0], "id": 3, "kind": "broken_link"}


def test_rows_from_before_the_chain_are_sealed_once_on_upgrade(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(str(path)) as c:
        c.execute("CREATE TABLE audit_log (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, actor TEXT NOT NULL,"
                  " action TEXT NOT NULL, detail TEXT, ip TEXT, algo_id TEXT)")
        for i in range(3):
            c.execute("INSERT INTO audit_log(ts, actor, action, detail, ip) VALUES(?,?,?,?,?)",
                      (f"2026-01-0{i + 1}T10:00:00+05:30", "sehej", "login.success", "", "1.2.3.4"))
    db = Database(path)
    out = audit_log.verify(db)
    assert out["ok"] and out["checked"] == 3
    db.audit("sehej", "after.upgrade")
    assert audit_log.verify(db)["checked"] == 4


def test_a_row_written_without_sealing_is_sealed_by_the_next_entry(tmp_db):
    """The one-off purge script writes its entry with plain SQL."""
    _fill(tmp_db, 2)
    with _raw(tmp_db) as c:
        c.execute("INSERT INTO audit_log(ts, actor, action, detail, ip) VALUES('2026-12-01T10:00:00+05:30',"
                  " 'sehej', 'fund.test_records_purged', '', 'vm-console')")
    pending = audit_log.verify(tmp_db)
    assert pending["unsealed"] == 1 and not pending["ok"]
    tmp_db.audit("sehej", "next")
    out = audit_log.verify(tmp_db)
    assert out["ok"] and out["checked"] == 4


def test_retention_keeps_everything_by_default(tmp_db):
    with _raw(tmp_db) as c:
        c.execute("INSERT INTO audit_log(ts, actor, action) VALUES('2015-01-01T10:00:00+05:30', 'sehej', 'ancient')")
    _fill(tmp_db, 1)
    assert audit_log.retention_days(tmp_db) is None
    assert audit_log.apply_retention(tmp_db, date(2026, 12, 2)) == 0
    assert audit_log.verify(tmp_db)["checked"] == 2


def test_retention_below_a_year_is_refused(tmp_db):
    with pytest.raises(ValueError):
        audit_log.set_retention_days(tmp_db, 30)
    assert audit_log.retention_days(tmp_db) is None


def test_retention_removes_old_entries_and_the_chain_still_verifies(tmp_db):
    with _raw(tmp_db) as c:
        for y in (2015, 2016):
            c.execute("INSERT INTO audit_log(ts, actor, action) VALUES(?, 'sehej', 'old')", (f"{y}-01-01T10:00:00+05:30",))
    _fill(tmp_db, 3)
    audit_log.set_retention_days(tmp_db, 365)
    assert audit_log.apply_retention(tmp_db, date(2026, 12, 2)) == 2
    out = audit_log.verify(tmp_db)
    assert out["ok"] and out["checked"] == 3 and out["pruned_through"] == 2
    # Above the watermark the log is append-only again.
    with _raw(tmp_db) as c, pytest.raises(sqlite3.DatabaseError):
        c.execute("DELETE FROM audit_log WHERE id=3")


def test_the_console_command_reports_and_fails_on_tampering(tmp_db, capsys):
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "verify_audit", Path(__file__).resolve().parent.parent / "scripts" / "verify_audit.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _fill(tmp_db, 3)
    assert mod.main(["--db", str(tmp_db.path)]) == 0
    assert capsys.readouterr().out.startswith("OK: 3 entries checked")
    with _as_attacker(tmp_db) as c:
        c.execute("UPDATE audit_log SET actor='someone-else' WHERE id=2")
    assert mod.main(["--db", str(tmp_db.path)]) == 1
    out = capsys.readouterr().out
    assert out.startswith("BROKEN") and "#2 altered" in out and "detail 1" not in out


def test_csv_cells_cannot_run_as_formulas():
    from app.params import csv_text

    assert csv_text("=HYPERLINK(1)") == "'=HYPERLINK(1)"
    assert csv_text("@SUM") == "'@SUM"
    assert csv_text("plain") == "plain"
    assert csv_text(None) == ""
