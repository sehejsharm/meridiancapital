#!/usr/bin/env python3
"""One-off: remove the UAT test fund and test investor of 1 Dec 2026, and everything linked to them.

    # on the VM, outside market hours (09:00-15:30 IST), as the service user:
    sudo -u meridian /opt/meridian/backend/.venv/bin/python purge_test_records.py            # dry run
    sudo -u meridian /opt/meridian/backend/.venv/bin/python purge_test_records.py --confirm  # delete

What it does, in order:
 1. Checks the records are the test ones (names, the portal username), refusing otherwise.
 2. Looks in EVERY table with a fund_id / investor_id column for rows that reference fund 1 or
    investor 1; any row it does not know how to treat (another investor in the test fund, the test
    investor in another fund, a letter for several funds, a table added later) aborts the run.
 3. Prints the exact row count it will delete per table.
 4. Without --confirm it stops there (a dry run changes nothing).
 5. With --confirm: takes a backup (SQLite online backup, integrity-checked), rehearses the delete
    on a scratch copy and checks every non-test fund's and investor's figures and the Mission control
    totals come out unchanged, then deletes for real in ONE transaction (BEGIN IMMEDIATE) together
    with an audit-log entry, and checks the figures again on the live database.

Statements are generated on request and never stored, so there are none to delete. Investor portal
sessions are checked against the login row on every request: deleting the row ends them at once.
The audit log is never touched (earlier entries about these records stay; that is the trail).
"""
from __future__ import annotations

import argparse
import getpass
import json
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_FUND = (1, "ZZ TEST FUND - delete")
DEFAULT_INVESTOR = (1, "ZZ Test Partner - delete")
DEFAULT_USERNAME = "test"
DEFAULT_LETTER = "TEST LETTER - please ignore"


INVESTOR_TABLES = ("fund_login_events", "fund_recovery_codes", "fund_security_requests", "fund_kyc_overrides")


class Refused(Exception):
    """The run must stop; nothing has been changed."""


def _backend_dir(given: str | None) -> Path:
    for cand in (given, os.environ.get("MERIDIAN_BACKEND_DIR"), "/opt/meridian/backend", str(HERE.parent)):
        if cand and (Path(cand) / "app" / "fund").is_dir():
            return Path(cand)
    raise Refused("cannot find the backend (app/fund); pass --backend /opt/meridian/backend")


def _tables(con) -> list[str]:
    return [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]


def _cols(con, table: str) -> list[str]:
    return [r[1] for r in con.execute(f'PRAGMA table_info("{table}")')]


def plan(con, fund_id: int, investor_id: int, fund_name: str, investor_name: str,
         username: str, letter_title: str) -> dict[str, list[int | str]]:
    """{table: [primary keys to delete]}; raises Refused on anything unexpected."""
    con.row_factory = sqlite3.Row
    fund = con.execute("SELECT * FROM fund_funds WHERE id=?", (fund_id,)).fetchone()
    inv = con.execute("SELECT * FROM fund_investors WHERE id=?", (investor_id,)).fetchone()
    if fund is None or fund["name"] != fund_name:
        raise Refused(f"fund {fund_id} is not {fund_name!r} (found {fund['name'] if fund else None!r})")
    if inv is None or inv["name"] != investor_name:
        raise Refused(f"investor {investor_id} is not {investor_name!r} (found {inv['name'] if inv else None!r})")
    login = con.execute("SELECT username FROM fund_logins WHERE investor_id=?", (investor_id,)).fetchone()
    if login is not None and login["username"].lower() != username.lower():
        raise Refused(f"investor {investor_id}'s portal login is not {username!r}")

    out: dict[str, list] = {}

    def take(table: str, key: str, rows) -> None:
        ids = [r[key] for r in rows]
        if ids:
            out.setdefault(table, []).extend(ids)

    # Commitments and transactions: only the test investor in the test fund (plus the fund's own
    # manager-side rows: fee payments have no investor). Anything crossing over aborts.
    for table in ("fund_commitments", "fund_transactions"):
        cross = con.execute(
            f"SELECT id, fund_id, investor_id FROM {table} WHERE (fund_id=? AND investor_id IS NOT NULL AND investor_id<>?)"
            f" OR (investor_id=? AND fund_id<>?)", (fund_id, investor_id, investor_id, fund_id)).fetchall()
        if cross:
            raise Refused(f"{table} has rows linking the test records to other records: "
                          + ", ".join(f"id {r['id']} (fund {r['fund_id']}, investor {r['investor_id']})" for r in cross))
        take(table, "id", con.execute(f"SELECT id FROM {table} WHERE fund_id=? OR investor_id=?", (fund_id, investor_id)))

    take("fund_terms", "id", con.execute("SELECT id FROM fund_terms WHERE fund_id=?", (fund_id,)))
    take("fund_algos", "algo_id", con.execute("SELECT algo_id FROM fund_algos WHERE fund_id=?", (fund_id,)))
    take("fund_crystallizations", "id", con.execute("SELECT id FROM fund_crystallizations WHERE fund_id=?", (fund_id,)))
    take("fund_invites", "id", con.execute("SELECT id FROM fund_invites WHERE investor_id=?", (investor_id,)))
    take("fund_logins", "investor_id", con.execute("SELECT investor_id FROM fund_logins WHERE investor_id=?", (investor_id,)))
    # The partner's own security trail, on servers that have it: sign-in events, recovery codes,
    # reset requests and KYC overrides. All of it belongs to the test investor alone.
    present = set(_tables(con))
    for t in INVESTOR_TABLES:
        if t in present:
            take(t, "id", con.execute(f"SELECT id FROM {t} WHERE investor_id=?", (investor_id,)))

    # Letters: every letter addressed to the test fund, and the named test letter (which must not be
    # addressed to another fund).
    letters = con.execute("SELECT id, title, fund_id FROM fund_updates WHERE fund_id=? OR title=?",
                          (fund_id, letter_title)).fetchall()
    for r in letters:
        if r["fund_id"] not in (None, fund_id):
            raise Refused(f"letter {r['id']} {r['title']!r} is addressed to fund {r['fund_id']}, not the test fund")
    take("fund_updates", "id", letters)

    out["fund_funds"] = [fund_id]
    out["fund_investors"] = [investor_id]

    # Any other table (one added later) that points at the test fund or investor: stop, do not guess.
    known = set(out) | {"fund_commitments", "fund_transactions", "fund_terms", "fund_algos",
                        "fund_crystallizations", "fund_invites", "fund_logins", "fund_updates",
                        "fund_funds", "fund_investors", "audit_log", *INVESTOR_TABLES}
    for t in _tables(con):
        if t in known:
            continue
        cols = _cols(con, t)
        for col, val in (("fund_id", fund_id), ("investor_id", investor_id)):
            if col in cols:
                n = con.execute(f'SELECT COUNT(*) FROM "{t}" WHERE "{col}"=?', (val,)).fetchone()[0]
                if n:
                    raise Refused(f"table {t} has {n} row(s) with {col}={val}; this script does not know that table")
    return out


_KEY = {"fund_algos": "algo_id", "fund_logins": "investor_id"}


def apply(con, todo: dict[str, list], actor: str, detail: str) -> None:
    """Delete everything in ``todo`` and write the audit entry, in one transaction."""
    con.isolation_level = None
    con.execute("BEGIN IMMEDIATE")
    try:
        for table, ids in todo.items():
            key = _KEY.get(table, "id")
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                q = ",".join("?" * len(chunk))
                cur = con.execute(f'DELETE FROM "{table}" WHERE "{key}" IN ({q})', chunk)
                if cur.rowcount != len(chunk):
                    raise Refused(f"{table}: expected to delete {len(chunk)} row(s), deleted {cur.rowcount}")
        con.execute("INSERT INTO audit_log(ts, actor, action, detail, ip, algo_id) VALUES(?,?,?,?,?,NULL)",
                    (datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"), actor,
                     "fund.test_records_purged", detail[:500], "vm-console"))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def figures(backend: Path, db_path: Path, skip_fund: int, skip_investor: int) -> dict:
    """Every non-test fund's summary, every non-test investor's accounts, and the firm totals."""
    sys.path.insert(0, str(backend))
    from shared.db import Database  # noqa: PLC0415
    from app.fund import models, views  # noqa: PLC0415

    db = Database(db_path)
    ov = views.overview(db)
    funds = {f["id"]: views.fund_summary(db, f) for f in models.list_funds(db) if f["id"] != skip_fund}
    invs = {i["id"]: views.accounts(db, i["id"]) for i in models.list_investors(db) if i["id"] != skip_investor}
    keys = ("aum", "investor_capital", "committed", "called", "uncalled", "contributed")
    firm_from_real = {k: round(sum(s[k] if k != "aum" else s["nav"] for s in funds.values()), 2) for k in keys}
    return {"funds": funds, "investors": invs, "firm": {k: ov["firm"].get(k) for k in keys},
            "firm_from_non_test": firm_from_real}


def compare(before: dict, after: dict) -> list[str]:
    problems = []
    if json.dumps(before["funds"], sort_keys=True, default=str) != json.dumps(after["funds"], sort_keys=True, default=str):
        problems.append("a non-test fund's figures changed")
    if json.dumps(before["investors"], sort_keys=True, default=str) != json.dumps(after["investors"], sort_keys=True, default=str):
        problems.append("a non-test investor's figures changed")
    if after["firm"] != before["firm_from_non_test"]:
        problems.append(f"Mission control totals {after['firm']} are not the non-test totals {before['firm_from_non_test']}")
    return problems


def backup(db_path: Path, dest_dir: Path) -> Path:
    if not dest_dir.exists():
        dest_dir.mkdir(parents=True, mode=0o700)
    dest = dest_dir / f"meridian-before-test-purge-{datetime.now().strftime('%Y%m%d-%H%M%S')}.db"
    src = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dst = sqlite3.connect(dest)
    try:
        src.backup(dst)
        ok = dst.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        src.close()
        dst.close()
    os.chmod(dest, 0o600)
    if ok != "ok":
        raise Refused(f"the backup failed its integrity check ({ok}); nothing was deleted")
    return dest


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=os.environ.get("MERIDIAN_DB_PATH", "/var/lib/meridian/meridian.db"))
    ap.add_argument("--backend", default=None, help="the backend folder (default /opt/meridian/backend)")
    ap.add_argument("--backup-dir", default=None, help="default: <db folder>/purge-backup (kept out of the nightly rotation)")
    ap.add_argument("--fund-id", type=int, default=DEFAULT_FUND[0])
    ap.add_argument("--fund-name", default=DEFAULT_FUND[1])
    ap.add_argument("--investor-id", type=int, default=DEFAULT_INVESTOR[0])
    ap.add_argument("--investor-name", default=DEFAULT_INVESTOR[1])
    ap.add_argument("--username", default=DEFAULT_USERNAME)
    ap.add_argument("--letter-title", default=DEFAULT_LETTER)
    ap.add_argument("--confirm", action="store_true", help="actually delete (otherwise a dry run)")
    a = ap.parse_args(argv)
    db_path = Path(a.db)
    try:
        if not db_path.exists():
            raise Refused(f"no database at {db_path}")
        backend = _backend_dir(a.backend)
        con = sqlite3.connect(db_path, timeout=30)
        todo = plan(con, a.fund_id, a.investor_id, a.fund_name, a.investor_name, a.username, a.letter_title)
        con.close()

        print(f"Database: {db_path}")
        print(f"Test fund {a.fund_id} {a.fund_name!r}, test investor {a.investor_id} {a.investor_name!r}"
              f" (portal login {a.username!r})")
        print("Rows to delete:")
        width = max(len(t) for t in todo)
        for t in sorted(todo):
            print(f"  {t:<{width}}  {len(todo[t]):>4}   {todo[t]}")
        print(f"  {'total':<{width}}  {sum(len(v) for v in todo.values()):>4}")
        print("Statements: generated on request, none stored. Audit log: kept, plus one new entry.")

        before = figures(backend, db_path, a.fund_id, a.investor_id)
        print(f"Non-test figures now: {len(before['funds'])} fund(s), {len(before['investors'])} investor(s); "
              f"Mission control after the purge should read {before['firm_from_non_test']} "
              f"(today: {before['firm']})")
        if not a.confirm:
            print("Dry run: nothing changed. Run again with --confirm to delete.")
            return 0

        dest = backup(db_path, Path(a.backup_dir) if a.backup_dir else db_path.parent / "purge-backup")
        print(f"Backup: {dest} (integrity ok)")

        # Rehearse on a scratch copy first: the live database is touched only if the copy comes out right.
        with tempfile.TemporaryDirectory() as tmp:
            trial = Path(tmp) / "trial.db"
            shutil.copy2(dest, trial)
            tc = sqlite3.connect(trial)
            apply(tc, plan(tc, a.fund_id, a.investor_id, a.fund_name, a.investor_name, a.username, a.letter_title),
                  "rehearsal", "rehearsal")
            tc.close()
            problems = compare(before, figures(backend, trial, a.fund_id, a.investor_id))
            if problems:
                raise Refused("rehearsal on a copy failed, nothing deleted: " + "; ".join(problems))
        print("Rehearsal on a copy: non-test figures unchanged.")

        actor = f"console:{os.environ.get('SUDO_USER') or getpass.getuser()}"
        detail = "removed UAT test records: " + ", ".join(f"{t} {len(v)}" for t, v in sorted(todo.items()))
        con = sqlite3.connect(db_path, timeout=30)
        apply(con, plan(con, a.fund_id, a.investor_id, a.fund_name, a.investor_name, a.username, a.letter_title),
              actor, detail)
        con.close()
        print(f"Deleted, in one transaction, with an audit entry by {actor}.")

        problems = compare(before, figures(backend, db_path, a.fund_id, a.investor_id))
        if problems:
            print("CHECK FAILED after the delete: " + "; ".join(problems))
            print(f"Restore with the API stopped: cp {dest} {db_path}")
            return 2
        print("Re-check on the live database: every non-test fund, investor and Mission control total unchanged.")
        return 0
    except Refused as e:
        print(f"Refused: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
