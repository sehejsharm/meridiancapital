"""The audit log as a hash chain: append-only, and any edit, deletion or gap shows.

Every ``audit_log`` row carries ``prev_hash`` (the hash of the row before it) and
``hash``: SHA-256 over the row's canonical fields and ``prev_hash``. Changing one
character of an old entry, deleting one from the middle, renumbering, or cutting
the newest entries off breaks the chain at that point, and ``verify`` says where.

* **Sealing.** ``Database.audit`` inserts the row and seals it in the same
  transaction (``BEGIN IMMEDIATE``, so two writers never fork the chain). Rows
  written by anything that does not seal (rows from before this change, the
  one-off purge script) are sealed, oldest first, by the next sealed write or at
  start-up: that is the one-off backfill of the existing log.
* **Append-only.** SQLite triggers refuse an UPDATE of a sealed row and a DELETE
  of any row above the retention watermark. Retention (off by default: everything
  is kept) moves the watermark first and records the hash of the last row it
  removed, so the chain still verifies from there.
* **The head.** The id and hash of the newest sealed row are kept beside the log
  (``audit_chain_meta``) and checked by ``verify``, so cutting rows off the end is
  caught too. Copying the head somewhere else (``GET /api/audit/verify``) anchors
  the log against someone who could rewrite the whole database.

The hash is not a secret and not a signature: it makes tampering evident, it does
not make it impossible for someone holding the database file.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import time

GENESIS = "0" * 64
FIELDS = ("id", "ts", "actor", "action", "detail", "ip", "algo_id")

_META = """
CREATE TABLE IF NOT EXISTS audit_chain_meta (
    k TEXT PRIMARY KEY,
    v TEXT NOT NULL
);
"""

# Sealed rows never change. Rows at or below the retention watermark may be deleted
# (and only those): retention moves the watermark first, in the same transaction.
_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
WHEN OLD.hash IS NOT NULL
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
WHEN OLD.id > COALESCE((SELECT CAST(v AS INTEGER) FROM audit_chain_meta WHERE k = 'pruned_through'), 0)
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
"""


def ensure(conn: sqlite3.Connection) -> None:
    """The meta table and the triggers (idempotent). The columns come from shared/db.py."""
    conn.executescript(_META)
    conn.executescript(_TRIGGERS)


def row_hash(row: dict, prev_hash: str) -> str:
    """SHA-256 over the canonical fields: a JSON array, in a fixed order, UTF-8."""
    values = [row.get(f) for f in FIELDS]
    values[0] = int(values[0])
    canon = json.dumps([*values, prev_hash], ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _meta(conn: sqlite3.Connection, key: str, default: str | None = None) -> str | None:
    r = conn.execute("SELECT v FROM audit_chain_meta WHERE k = ?", (key,)).fetchone()
    return r[0] if r else default


def _set_meta(conn: sqlite3.Connection, key: str, value) -> None:
    conn.execute("INSERT INTO audit_chain_meta(k, v) VALUES(?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                 (key, str(value)))


def head(conn: sqlite3.Connection) -> tuple[int, str]:
    """(id, hash) of the newest sealed row; (watermark, its anchor hash) on an empty chain."""
    hid = _meta(conn, "head_id")
    if hid is not None:
        return int(hid), str(_meta(conn, "head_hash", GENESIS))
    return int(_meta(conn, "pruned_through", "0") or 0), str(_meta(conn, "anchor_hash", GENESIS))


def seal_pending(conn: sqlite3.Connection) -> int:
    """Seal every row newer than the head, oldest first. The caller holds the write lock."""
    hid, prev = head(conn)
    rows = conn.execute(
        "SELECT id, ts, actor, action, detail, ip, algo_id FROM audit_log WHERE id > ? AND hash IS NULL ORDER BY id",
        (hid,),
    ).fetchall()
    for r in rows:
        d = dict(r) if isinstance(r, sqlite3.Row) else dict(zip(FIELDS, r))
        h = row_hash(d, prev)
        conn.execute("UPDATE audit_log SET prev_hash = ?, hash = ? WHERE id = ?", (prev, h, d["id"]))
        prev, hid = h, int(d["id"])
    if rows:
        _set_meta(conn, "head_id", hid)
        _set_meta(conn, "head_hash", prev)
    return len(rows)


def append(conn: sqlite3.Connection, ts: str, actor: str, action: str, detail: str, ip: str,
           algo_id: str | None) -> int:
    """Insert one entry and seal it (and anything unsealed before it), atomically. Inside a block that is
    saved as one (Database.tx) it is part of that save: the change and the line about it, or neither."""
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        cur = conn.execute("INSERT INTO audit_log(ts, actor, action, detail, ip, algo_id) VALUES(?,?,?,?,?,?)",
                           (ts, actor, action, detail, ip, algo_id))
        new_id = int(cur.lastrowid)
        seal_pending(conn)
        if own:
            conn.execute("COMMIT")
    except BaseException:
        if own and conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return new_id


def backfill(conn: sqlite3.Connection) -> int:
    """Seal rows written before the chain existed (or by a writer that does not seal)."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        n = seal_pending(conn)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return n


def verify(conn: sqlite3.Connection, limit_problems: int = 50) -> dict:
    """Walk the whole chain. ``ok`` only when every row links to the one before it,
    every hash matches its row, nothing is unsealed, and the newest row is the head.

    The rows and the head are read as they were at one moment. Read one after the other, an entry written in
    between was in the head and not among the rows, and a sound log was reported as cut off at the end: a
    critical line about tampering, whenever somebody signed in during the check (long run, 28 Dec 2026)."""
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN")          # reads only: the first one fixes the moment, and writers go on meanwhile
    try:
        return _verify(conn, limit_problems)
    finally:
        if own and conn.in_transaction:
            conn.execute("ROLLBACK")


def _verify(conn: sqlite3.Connection, limit_problems: int) -> dict:
    problems: list[dict] = []

    def problem(row_id, kind: str, detail: str) -> None:
        if len(problems) < limit_problems:
            problems.append({"id": row_id, "kind": kind, "detail": detail})

    watermark = int(_meta(conn, "pruned_through", "0") or 0)
    prev = str(_meta(conn, "anchor_hash", GENESIS))
    expected_id = watermark + 1 if watermark else None
    checked = 0
    last_id = watermark
    unsealed = 0
    for r in conn.execute(
        "SELECT id, ts, actor, action, detail, ip, algo_id, prev_hash, hash FROM audit_log ORDER BY id"
    ):
        d = dict(r) if isinstance(r, sqlite3.Row) else dict(zip((*FIELDS, "prev_hash", "hash"), r))
        rid = int(d["id"])
        if rid <= watermark:
            problem(rid, "below_watermark", "a row retention should have removed is still here")
            continue
        if d["hash"] is None:
            unsealed += 1
            problem(rid, "unsealed", "written without a hash and not sealed yet")
            continue
        checked += 1
        if expected_id is not None and rid != expected_id:
            problem(rid, "gap", f"row(s) {expected_id}–{rid - 1} are missing")
        if d["prev_hash"] != prev:
            problem(rid, "broken_link", "does not link to the row before it (a row was removed or changed)")
        if row_hash(d, str(d["prev_hash"] or "")) != d["hash"]:
            problem(rid, "altered", "its contents do not match its hash (the entry was edited)")
        prev = str(d["hash"])
        expected_id = rid + 1
        last_id = rid
    hid = _meta(conn, "head_id")
    hhash = _meta(conn, "head_hash")
    if hid is not None and (int(hid) != last_id or hhash != prev):
        problem(int(hid), "truncated",
                f"the newest sealed entry should be #{hid}; the log ends at #{last_id} (entries were cut off the end)")
    return {
        "ok": not problems,
        "checked": checked,
        "unsealed": unsealed,
        "head": {"id": last_id, "hash": prev},
        "pruned_through": watermark,
        "problems": problems,
        "verified_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def prune(conn: sqlite3.Connection, before_ts: str) -> int:
    """Remove sealed rows older than ``before_ts`` (ISO text, compared as stored), keeping
    the chain verifiable: the watermark and the last removed row's hash are recorded first."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        seal_pending(conn)
        r = conn.execute("SELECT MAX(id), COUNT(*) FROM audit_log WHERE ts < ? AND hash IS NOT NULL",
                         (before_ts,)).fetchone()
        upto, n = (r[0], r[1]) if r else (None, 0)
        # Never remove the newest entry: the head must stay in the table to be checked.
        hid, _ = head(conn)
        if upto is not None and upto >= hid:
            upto = hid - 1
            n = conn.execute("SELECT COUNT(*) FROM audit_log WHERE id <= ?", (upto,)).fetchone()[0]
        if not upto or upto <= 0 or not n:
            conn.execute("COMMIT")
            return 0
        anchor = conn.execute("SELECT hash FROM audit_log WHERE id = ?", (upto,)).fetchone()
        if anchor is None:
            conn.execute("COMMIT")
            return 0
        _set_meta(conn, "pruned_through", upto)
        _set_meta(conn, "anchor_hash", anchor[0])
        cur = conn.execute("DELETE FROM audit_log WHERE id <= ?", (upto,))
        conn.execute("COMMIT")
        return int(cur.rowcount)
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
