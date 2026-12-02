"""Trade notes, tags and the post-trade review: annotations on a closed trade.

One review per trade: a note, tags, and a short checklist (did the trade follow the plan,
was the exit per the rules, which mistakes). The account that writes it first is its
author; afterwards only the author or the owner may change it. Every version is kept in
``trade_review_history`` (who, when, what) and each save is written to the audit log.

Annotations only. Nothing here reads into or writes to the ``trades`` table, the ledger,
reconciliation or any program: a trade's figures are exactly what they were before it was
reviewed (``tests/test_trade_reviews.py`` checks the row byte for byte).
"""

from __future__ import annotations

import json
import re
import time

from app import desk_tables

MAX_NOTE = 2000
MAX_TAGS = 10
MAX_TAG = 24
_TAG_OK = re.compile(r"^[a-z0-9][a-z0-9_-]*$")

# The mistakes the checklist offers; an operator may add their own (same rules as tags).
MISTAKES = (
    "late-entry", "early-entry", "early-exit", "late-exit", "oversized", "chased",
    "ignored-signal", "overrode-program", "fat-finger", "other",
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS trade_reviews (
    trade_id        INTEGER PRIMARY KEY,
    note            TEXT NOT NULL DEFAULT '',
    tags            TEXT NOT NULL DEFAULT '[]',
    followed_plan   INTEGER,
    exit_per_rules  INTEGER,
    mistakes        TEXT NOT NULL DEFAULT '[]',
    author          TEXT NOT NULL,
    created_ts      REAL NOT NULL,
    updated_by      TEXT NOT NULL,
    updated_ts      REAL NOT NULL,
    version         INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS trade_review_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    trade_id        INTEGER NOT NULL,
    version         INTEGER NOT NULL,
    actor           TEXT NOT NULL,
    ts              REAL NOT NULL,
    note            TEXT NOT NULL,
    tags            TEXT NOT NULL,
    followed_plan   INTEGER,
    exit_per_rules  INTEGER,
    mistakes        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_trade_review_history ON trade_review_history(trade_id, version);
"""


class ReviewError(ValueError):
    """Bad input the caller can fix."""


class ReviewForbidden(PermissionError):
    """Someone else's review, and the caller is not the owner."""


class ReviewConflict(RuntimeError):
    """The review changed since the caller read it."""


def _ensure(db) -> None:
    desk_tables.ensure(db, "trade_reviews", _SCHEMA)


def clean_tags(raw: object, what: str = "tag") -> list[str]:
    """Lowercase, spaces to hyphens, letters/digits/-/_ only, no repeats, at most ten."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ReviewError(f"{what}s must be a list")
    out: list[str] = []
    for t in raw:
        if not isinstance(t, str):
            raise ReviewError(f"each {what} must be text")
        tag = "-".join(t.strip().lower().split())
        if not tag:
            continue
        if len(tag) > MAX_TAG or not _TAG_OK.match(tag):
            raise ReviewError(f"{what} {t[:30]!r}: up to {MAX_TAG} letters, digits, - or _")
        if tag not in out:
            out.append(tag)
    if len(out) > MAX_TAGS:
        raise ReviewError(f"at most {MAX_TAGS} {what}s")
    return out


def _tri(v: object, what: str) -> int | None:
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    raise ReviewError(f"{what} must be true, false or not answered")


def _row(r) -> dict:
    def b(v):
        return None if v is None else bool(v)

    return {"trade_id": r["trade_id"], "note": r["note"], "tags": json.loads(r["tags"]),
            "followed_plan": b(r["followed_plan"]), "exit_per_rules": b(r["exit_per_rules"]),
            "mistakes": json.loads(r["mistakes"]), "author": r["author"], "created_ts": r["created_ts"],
            "updated_by": r["updated_by"], "updated_ts": r["updated_ts"], "version": r["version"]}


def trade(db, trade_id: int) -> dict | None:
    """The trade's identity, read-only (to check it exists and is closed)."""
    with db.conn() as c:
        r = c.execute("SELECT id, exit_ts, algo_id, mode, session_date FROM trades WHERE id = ?",
                      (trade_id,)).fetchone()
    return dict(r) if r else None


def get(db, trade_id: int) -> dict | None:
    _ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM trade_reviews WHERE trade_id = ?", (trade_id,)).fetchone()
    return _row(r) if r else None


def history(db, trade_id: int) -> list[dict]:
    _ensure(db)
    with db.conn() as c:
        rows = c.execute("SELECT * FROM trade_review_history WHERE trade_id = ? ORDER BY version DESC",
                         (trade_id,)).fetchall()
    out = []
    for r in rows:
        out.append({"version": r["version"], "actor": r["actor"], "ts": r["ts"], "note": r["note"],
                    "tags": json.loads(r["tags"]), "mistakes": json.loads(r["mistakes"]),
                    "followed_plan": None if r["followed_plan"] is None else bool(r["followed_plan"]),
                    "exit_per_rules": None if r["exit_per_rules"] is None else bool(r["exit_per_rules"])})
    return out


def all_reviews(db) -> dict[int, dict]:
    _ensure(db)
    with db.conn() as c:
        return {r["trade_id"]: _row(r) for r in c.execute("SELECT * FROM trade_reviews")}


def tag_counts(reviews: dict[int, dict]) -> list[dict]:
    counts: dict[str, int] = {}
    for rv in reviews.values():
        for t in rv["tags"]:
            counts[t] = counts.get(t, 0) + 1
    return [{"tag": t, "n": n} for t, n in sorted(counts.items(), key=lambda x: (-x[1], x[0]))]


def can_edit(review: dict | None, actor: str, is_owner: bool) -> bool:
    if review is None or is_owner:
        return True
    return review["author"].strip().lower() == actor.strip().lower()


def save(db, trade_id: int, actor: str, is_owner: bool, body: dict) -> dict:
    """Write the review (creating it with ``actor`` as author). ``body['version']``, when given,
    must be the version the caller read, so two people editing at once do not overwrite each other."""
    _ensure(db)
    note = str(body.get("note") or "").strip()
    if len(note) > MAX_NOTE:
        raise ReviewError(f"a note is at most {MAX_NOTE} characters")
    tags = clean_tags(body.get("tags"))
    mistakes = clean_tags(body.get("mistakes"), "mistake")
    followed = _tri(body.get("followed_plan"), "followed the plan")
    per_rules = _tri(body.get("exit_per_rules"), "exit per the rules")
    expected = body.get("version")
    now = time.time()
    with db.conn() as c:
        c.execute("BEGIN IMMEDIATE")
        try:
            r = c.execute("SELECT * FROM trade_reviews WHERE trade_id = ?", (trade_id,)).fetchone()
            current = _row(r) if r else None
            if not can_edit(current, actor, is_owner):
                raise ReviewForbidden(f"written by {current['author']}; only they or the owner can change it")
            have = current["version"] if current else 0
            if expected is not None and int(expected) != have:
                raise ReviewConflict("this review changed since it was opened; reload to see the latest")
            version = have + 1
            if current:
                c.execute("UPDATE trade_reviews SET note=?, tags=?, followed_plan=?, exit_per_rules=?, mistakes=?, "
                          "updated_by=?, updated_ts=?, version=? WHERE trade_id=?",
                          (note, json.dumps(tags), followed, per_rules, json.dumps(mistakes), actor, now, version,
                           trade_id))
            else:
                c.execute("INSERT INTO trade_reviews(trade_id, note, tags, followed_plan, exit_per_rules, mistakes, "
                          "author, created_ts, updated_by, updated_ts, version) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (trade_id, note, json.dumps(tags), followed, per_rules, json.dumps(mistakes), actor, now,
                           actor, now, version))
            c.execute("INSERT INTO trade_review_history(trade_id, version, actor, ts, note, tags, followed_plan, "
                      "exit_per_rules, mistakes) VALUES(?,?,?,?,?,?,?,?,?)",
                      (trade_id, version, actor, now, note, json.dumps(tags), followed, per_rules,
                       json.dumps(mistakes)))
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise
    return get(db, trade_id)  # type: ignore[return-value]
