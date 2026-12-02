"""The one-off UAT clean-up script: it deletes only the test fund and test investor (and what hangs
off them), in one transaction with an audit entry, leaves every other figure unchanged, refuses when
anything else references them, and changes nothing without --confirm.

Every name, amount and code here is made up for the test.
"""

from __future__ import annotations

import importlib.util
import sqlite3
import time
from decimal import Decimal
from pathlib import Path

import pytest

from app.fund import models, views
from shared.db import Database

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "purge_test_records.py"
spec = importlib.util.spec_from_file_location("purge_test_records", SCRIPT)
purge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(purge)

D = Decimal


def build_replica(path: Path) -> Database:
    """The UAT state: test fund 1 (closed), test investor 1 (redeemed) with a portal login, invite,
    a commitment of 1,000, a voided contribution of 1,000 and a test letter; plus a real fund with
    real investors, contributions, equity and letters that must come through untouched."""
    db = Database(path)
    models.ensure(db)
    t = models.create_fund(db, "ZZ TEST FUND - delete", "2026-11-02", None, "owner", status="closed")
    ti = models.create_investor(db, "owner", "ZZ Test Partner - delete", status="redeemed")
    assert (t["id"], ti["id"]) == (1, 1)
    models.add_commitment(db, 1, 1, "1000", "2026-11-02", "owner")
    tx = models.insert_transaction(db, 1, 1, "contribution", D("1000"), "2026-11-02", "", None, "owner")
    models.void_transaction(db, tx, "owner")
    models.add_update(db, "TEST LETTER - please ignore", "test", None, "2026-11-03", "owner")
    now = int(time.time() * 1000)
    with db.conn() as c:
        c.execute("INSERT INTO fund_logins(investor_id, username, password_hash, totp_secret, session_id, created_ms)"
                  " VALUES(1,'test','x','x','s1',?)", (now,))
        c.execute("INSERT INTO fund_invites(investor_id, code_hash, created_ms, expires_ms, used_ms, created_by)"
                  " VALUES(1,'h1',?,?,?,'owner')", (now, now + 1, now))

    db.upsert_algo("alpha", "Alpha")
    real = models.create_fund(db, "Growth Fund", "2026-10-01", None, "owner")
    models.add_algo(db, real["id"], "alpha", "owner", since="2026-10-01")
    a = models.create_investor(db, "owner", "Partner A", status="active")["id"]
    b = models.create_investor(db, "owner", "Partner B", status="active")["id"]
    for iid, amt in ((a, "600000"), (b, "400000")):
        models.add_commitment(db, iid, real["id"], amt, "2026-10-01", "owner")
        models.insert_transaction(db, real["id"], iid, "contribution", D(amt), "2026-10-01", "", "alpha", "owner")
    for day, eq in (("2026-10-01", 1_000_000), ("2026-10-02", 1_012_500.5), ("2026-10-05", 1_007_250.25)):
        db.add_equity_sample(day, eq, 0.0, eq, 0.0, algo_id="alpha")
    models.add_update(db, "October letter", "real", real["id"], "2026-11-01", "owner")
    with db.conn() as c:
        c.execute("INSERT INTO fund_logins(investor_id, username, password_hash, totp_secret, session_id, created_ms)"
                  " VALUES(?,'partner.a','x','x','s2',?)", (a, now))
    return db


def counts(path: Path) -> dict:
    con = sqlite3.connect(path)
    out = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in
           ("fund_funds", "fund_investors", "fund_commitments", "fund_transactions", "fund_updates",
            "fund_logins", "fund_invites", "fund_terms", "fund_algos", "audit_log")}
    con.close()
    return out


def test_dry_run_changes_nothing(tmp_path, capsys):
    p = tmp_path / "m.db"
    build_replica(p)
    before = counts(p)
    assert purge.main(["--db", str(p), "--backup-dir", str(tmp_path / "bk")]) == 0
    assert counts(p) == before
    out = capsys.readouterr().out
    assert "fund_transactions" in out and "Dry run" in out
    assert not (tmp_path / "bk").exists()


def test_confirm_deletes_only_the_test_records(tmp_path, capsys):
    p = tmp_path / "m.db"
    db = build_replica(p)
    real_before = views.fund_summary(db, models.get_fund(db, 2))
    accts_before = {i: views.accounts(db, i) for i in (2, 3)}
    before = counts(p)

    assert purge.main(["--db", str(p), "--backup-dir", str(tmp_path / "bk"), "--confirm"]) == 0
    out = capsys.readouterr().out
    assert "unchanged" in out
    after = counts(p)
    assert after["fund_funds"] == before["fund_funds"] - 1
    assert after["fund_investors"] == before["fund_investors"] - 1
    assert after["fund_commitments"] == before["fund_commitments"] - 1
    assert after["fund_transactions"] == before["fund_transactions"] - 1
    assert after["fund_updates"] == before["fund_updates"] - 1
    assert after["fund_logins"] == before["fund_logins"] - 1
    assert after["fund_invites"] == before["fund_invites"] - 1
    assert after["fund_terms"] == before["fund_terms"] - 1
    assert after["fund_algos"] == before["fund_algos"]
    assert after["audit_log"] == before["audit_log"] + 1

    db2 = Database(p)
    assert views.fund_summary(db2, models.get_fund(db2, 2)) == real_before
    assert {i: views.accounts(db2, i) for i in (2, 3)} == accts_before
    ov = views.overview(db2)
    assert ov["firm"]["committed"] == real_before["committed"] and ov["firm"]["aum"] == real_before["nav"]
    assert [f["id"] for f in models.list_funds(db2)] == [2]
    assert [i["id"] for i in models.list_investors(db2)] == [2, 3]
    with db2.conn() as c:
        assert c.execute("SELECT 1 FROM fund_logins WHERE username='test'").fetchone() is None
        assert c.execute("SELECT 1 FROM fund_logins WHERE username='partner.a'").fetchone() is not None
        a = c.execute("SELECT actor, action, detail FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    assert a["action"] == "fund.test_records_purged" and a["actor"].startswith("console:")
    backups = list((tmp_path / "bk").glob("*.db"))
    assert len(backups) == 1 and counts(backups[0]) == before
    assert oct(backups[0].stat().st_mode & 0o777) == "0o600"


def test_refuses_when_another_investor_is_in_the_test_fund(tmp_path, capsys):
    p = tmp_path / "m.db"
    db = build_replica(p)
    models.add_commitment(db, 2, 1, "5000", "2026-11-02", "owner")
    before = counts(p)
    assert purge.main(["--db", str(p), "--confirm", "--backup-dir", str(tmp_path / "bk")]) == 1
    assert "linking the test records to other records" in capsys.readouterr().err
    assert counts(p) == before


def test_refuses_when_the_test_investor_is_in_a_real_fund(tmp_path, capsys):
    p = tmp_path / "m.db"
    db = build_replica(p)
    models.insert_transaction(db, 2, 1, "contribution", D("10"), "2026-10-02", "", None, "owner")
    assert purge.main(["--db", str(p), "--confirm", "--backup-dir", str(tmp_path / "bk")]) == 1
    assert "linking" in capsys.readouterr().err


@pytest.mark.parametrize("flag,value", [("--fund-name", "Growth Fund"), ("--investor-name", "Partner A"),
                                        ("--username", "partner.a")])
def test_refuses_when_the_names_do_not_match(tmp_path, capsys, flag, value):
    p = tmp_path / "m.db"
    build_replica(p)
    before = counts(p)
    assert purge.main(["--db", str(p), "--confirm", flag, value, "--backup-dir", str(tmp_path / "bk")]) == 1
    assert counts(p) == before


def test_refuses_on_an_unknown_table_referencing_the_test_records(tmp_path, capsys):
    p = tmp_path / "m.db"
    db = build_replica(p)
    with db.conn() as c:
        c.execute("CREATE TABLE fund_side_letters(id INTEGER PRIMARY KEY, investor_id INTEGER)")
        c.execute("INSERT INTO fund_side_letters(investor_id) VALUES(1)")
    assert purge.main(["--db", str(p), "--confirm", "--backup-dir", str(tmp_path / "bk")]) == 1
    assert "fund_side_letters" in capsys.readouterr().err


def test_refuses_a_test_letter_addressed_to_a_real_fund(tmp_path, capsys):
    p = tmp_path / "m.db"
    db = build_replica(p)
    models.add_update(db, "TEST LETTER - please ignore", "x", 2, "2026-11-04", "owner")
    assert purge.main(["--db", str(p), "--confirm", "--backup-dir", str(tmp_path / "bk")]) == 1
    assert "addressed to fund 2" in capsys.readouterr().err


def test_takes_the_partner_security_trail_too(tmp_path, capsys):
    p = tmp_path / "m.db"
    db = build_replica(p)
    now = int(time.time() * 1000)
    with db.conn() as c:
        for iid in (1, 2):
            c.execute("INSERT INTO fund_login_events(investor_id, ts_ms, kind, ok) VALUES(?,?,'login',1)", (iid, now))
            c.execute("INSERT INTO fund_recovery_codes(investor_id, code_hash, created_ms) VALUES(?,?,?)",
                      (iid, f"rc{iid}", now))
    assert purge.main(["--db", str(p), "--confirm", "--backup-dir", str(tmp_path / "bk")]) == 0
    con = sqlite3.connect(p)
    assert con.execute("SELECT investor_id FROM fund_login_events").fetchall() == [(2,)]
    assert con.execute("SELECT investor_id FROM fund_recovery_codes").fetchall() == [(2,)]
    con.close()
