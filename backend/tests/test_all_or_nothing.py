"""Writes that belong together are saved together (Database.tx).

Every statement used to be saved by itself: when the disk filled, the database was locked or the API died between
two of them, the first stayed. A fund was left without its fee terms and charged the usual 2 and 20 instead of its
own; a partner's sign-in was removed and the new one never made; a refused change had half happened.
(tests/test_fund_api.py: a change to the partner books and its audit line, through the API.)"""

from __future__ import annotations

import ast
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from app import operators, totp
from app.fund import governance, investors, models
from shared import db as shared_db

WRITES = ("INSERT", "UPDATE", "DELETE", "REPLACE", "COMMIT")


class Disk:
    """Room for so many more writes; the next one fails, as on a full disk."""

    room: int | None = None

    @classmethod
    def take(cls, sql: str) -> None:
        if cls.room is None or not sql.lstrip().upper().startswith(WRITES):
            return
        if cls.room == 0:
            cls.room = None
            raise sqlite3.OperationalError("database or disk is full")
        cls.room -= 1


@pytest.fixture
def disk(monkeypatch):
    for name in ("execute", "executemany"):
        real = getattr(shared_db._Connection, name)

        def limited(self, sql, *args, _real=real):
            Disk.take(sql)
            return _real(self, sql, *args)

        monkeypatch.setattr(shared_db._Connection, name, limited)
    yield Disk
    Disk.room = None


def _code(uri: str) -> str:
    import pyotp

    return pyotp.TOTP(parse_qs(urlparse(uri).query)["secret"][0]).now()


@pytest.fixture
def books(tmp_db):
    """A desk with a fund, a partner who can sign in, an operator with an authenticator, and an algorithm."""
    db = tmp_db
    db.upsert_algo("og", "og")
    db.upsert_algo("second", "second")
    vid = db.add_version("og", "print()", "sha", "op")
    db.set_algo_fields("og", active_version=vid)
    fund = models.create_fund(db, "First fund", "2026-01-05", {"mgmt_fee_pct": 0, "perf_fee_pct": 5}, "op")["id"]
    models.add_algo(db, fund, "og", "op")
    asha = models.create_investor(db, "op", "Asha", contact={"email": "asha@example.com"})["id"]
    code = investors.issue_invite(db, asha, "op")["code"]
    _, uri = investors.start_activation(db, code, "asha", "a long enough password")
    investors.confirm_activation(db, code, _code(uri))
    investors.new_recovery_codes(db, asha)
    governance.request_override(db, asha, "the first reason given", "op")
    operators.create(db, "meera", "a long enough password", None, "op")
    totp.start(db, "meera")
    totp.new_recovery_codes(db, "meera")
    models.create_fund(db, "Test fund", "2026-01-05", None, "op", is_test=True)
    again = investors.issue_invite(db, asha, "op")["code"]
    _, uri = investors.start_activation(db, again, "asha2", "another long password")
    return SimpleNamespace(db=db, fund=fund, asha=asha, invite=again, code=_code(uri), vid=vid)


CASES = {
    "a new fund": lambda b: models.create_fund(b.db, "Second fund", "2026-02-02", {"mgmt_fee_pct": 0}, "op"),
    "a fund's name, terms and closing": lambda b: models.update_fund(
        b.db, b.fund, "op", name="Renamed", status="closed", inception="2026-01-02", terms={"mgmt_fee_pct": 1},
        is_test=True, close_reason="closed for the test"),
    "an algorithm joins a fund": lambda b: models.add_algo(b.db, b.fund, "second", "op"),
    "a fund deleted": lambda b: models.soft_delete(b.db, "fund", b.fund, "op", "not needed"),
    "a fund removed for good": lambda b: models.purge(b.db, "fund", b.fund),
    "a new partner": lambda b: models.create_investor(b.db, "op", "Ravi", contact={"email": "ravi@example.com"}),
    "a partner changed": lambda b: models.update_investor(b.db, b.asha, "op", {"name": "Asha K"}, is_test=True),
    "a partner removed for good": lambda b: models.purge(b.db, "investor", b.asha),
    "a KYC override asked for": lambda b: governance.request_override(b.db, b.asha, "a second reason given", "op"),
    "an invite": lambda b: investors.issue_invite(b.db, b.asha, "op"),
    "a partner's new sign-in": lambda b: investors.confirm_activation(b.db, b.invite, b.code),
    "a partner's recovery codes": lambda b: investors.new_recovery_codes(b.db, b.asha),
    "a partner's access withdrawn": lambda b: investors.revoke_login(b.db, b.asha),
    "an operator removed": lambda b: operators.delete(b.db, "meera"),
    "an operator's authenticator removed": lambda b: totp.remove(b.db, "meera"),
    "an operator's recovery codes": lambda b: totp.new_recovery_codes(b.db, "meera"),
    "an algorithm deleted": lambda b: b.db.delete_algo("og"),
}


def _on_record(db) -> list[str]:
    c = sqlite3.connect(f"file:{db.path}?mode=ro", uri=True)
    try:
        return list(c.iterdump())
    finally:
        c.close()


@pytest.mark.parametrize("what", CASES)
def test_all_of_it_is_saved_or_none(books, disk, what):
    before, failed = _on_record(books.db), 0
    while True:
        disk.room = failed
        try:
            CASES[what](books)
        except sqlite3.OperationalError:
            assert disk.room is None
            assert _on_record(books.db) == before, f"write {failed + 1} failed and left something behind"
            failed += 1
            assert failed < 60
            continue
        break
    disk.room = None
    assert failed >= 2, "it makes more than one write"
    assert _on_record(books.db) != before


def test_an_invite_used_a_second_time_changes_nothing(books, monkeypatch):
    """Two confirmations at once both find the code unused; the second is refused, and must have done nothing."""
    unused = investors._usable_invite(books.db, books.invite)
    investors.confirm_activation(books.db, books.invite, books.code)
    after_the_first = _on_record(books.db)
    monkeypatch.setattr(investors, "_usable_invite", lambda *_: unused)
    with pytest.raises(investors.InvestorAuthError, match="not valid"):
        investors.confirm_activation(books.db, books.invite, books.code)
    assert _on_record(books.db) == after_the_first


def test_a_refused_change_has_changed_nothing(books):
    from decimal import Decimal

    before = _on_record(books.db)
    with pytest.raises(models.FundError):                                  # its first flag was fine, its name is not
        models.update_fund(books.db, books.fund, "op", name="", is_test=True)
    assert _on_record(books.db) == before
    models.insert_transaction(books.db, books.fund, books.asha, "contribution", Decimal("100000"), "2026-02-02", "", None, "op")
    before = _on_record(books.db)
    with pytest.raises(models.FundError, match="void them before"):        # its new name was fine, its flag is not
        models.update_investor(books.db, books.asha, "op", {"name": "Asha K"}, is_test=True)
    with pytest.raises(models.FundError, match="void them before"):
        models.update_fund(books.db, books.fund, "op", name="Renamed", is_test=True)
    assert _on_record(books.db) == before


# ── the helper itself ────────────────────────────────────────────────────────
def test_a_block_saved_as_one_covers_what_it_calls(tmp_db):
    db = tmp_db
    with pytest.raises(RuntimeError), db.tx():
        db.kv_set("a", 1)
        with db.tx():
            db.kv_set("b", 2)
        db.audit("op", "x")
        assert db.kv_get("a") == 1 and db.kv_get("b") == 2 and db.audit_tail(1)        # the block sees its own writes
        raise RuntimeError
    assert db.kv_get("a") is None and db.kv_get("b") is None and not db.audit_tail(1)
    with db.tx():
        db.kv_set("a", 1)
        db.audit("op", "x")
    assert db.kv_get("a") == 1 and len(db.audit_tail(5)) == 1
    db.audit("op", "y")                                                                # and saves by itself again
    assert len(db.audit_tail(5)) == 2


def test_a_script_cannot_save_half_a_block(tmp_db):
    """Python saves the open block before it runs a script (creating tables): refused instead."""
    with pytest.raises(sqlite3.ProgrammingError, match="saved as one"), tmp_db.tx() as c:
        tmp_db.kv_set("a", 1)
        c.executescript("CREATE TABLE IF NOT EXISTS t(x)")
    assert tmp_db.kv_get("a") is None


def test_no_block_saved_as_one_waits_for_anything():
    """An ``await`` inside would let another request run on the same thread, and its writes join this save."""
    app = Path(shared_db.__file__).resolve().parents[1]
    checked = 0
    for path in [*app.glob("app/**/*.py"), *app.glob("shared/*.py")]:
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.With) and any(
                    ast.unparse(i.context_expr).endswith(".tx()") or ast.unparse(i.context_expr).startswith("_books(")
                    for i in node.items):
                checked += 1
                assert not [n for n in ast.walk(node) if isinstance(n, ast.Await | ast.AsyncWith | ast.AsyncFor | ast.Yield)
                            ] or "contextmanager" in path.read_text(), f"{path.name}:{node.lineno}"
    assert checked > 40
