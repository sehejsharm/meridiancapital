"""Saved views: a named set of filters on the Blotter, the Journal or Reports, kept per operator.

A view belongs to the account that saved it (the principal's subject: the owner's name or an
operator's). Each account lists and changes only its own; the owner may also list everyone's
and remove any (an operator who left). Filters are display state only: page, dates, tags,
severity. Nothing here is read by a program or the scheduler.
"""

from __future__ import annotations

import json
import re
import time

from app import desk_tables

PAGES = ("blotter", "journal", "reports")
MAX_PER_PAGE = 30
MAX_NAME = 40
MAX_KEYS = 12
MAX_VALUE = 200
MAX_LIST = 20
_KEY = re.compile(r"^[a-z][a-z_]{0,23}$")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS saved_views (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    operator    TEXT NOT NULL COLLATE NOCASE,
    page        TEXT NOT NULL,
    name        TEXT NOT NULL,
    filters     TEXT NOT NULL,
    created_ts  REAL NOT NULL,
    updated_ts  REAL NOT NULL,
    UNIQUE(operator, page, name)
);
"""


class ViewError(ValueError):
    """A view the caller can fix (unknown page, bad filters, too many)."""


def _ensure(db) -> None:
    desk_tables.ensure(db, "saved_views", _SCHEMA)


def clean_filters(filters: object) -> dict:
    """Filters as stored: short lowercase keys, each a string, a boolean or a short list of strings."""
    if not isinstance(filters, dict):
        raise ViewError("filters must be an object")
    if len(filters) > MAX_KEYS:
        raise ViewError(f"at most {MAX_KEYS} filters in a view")
    out: dict = {}
    for k, v in filters.items():
        if not isinstance(k, str) or not _KEY.match(k):
            raise ViewError(f"filter name not allowed: {str(k)[:30]!r}")
        if v is None or v == "" or v == []:
            continue
        if isinstance(v, bool):
            out[k] = v
        elif isinstance(v, str):
            if len(v) > MAX_VALUE:
                raise ViewError(f"filter {k} is longer than {MAX_VALUE} characters")
            out[k] = v
        elif isinstance(v, list):
            if len(v) > MAX_LIST or not all(isinstance(x, str) and 0 < len(x) <= 80 for x in v):
                raise ViewError(f"filter {k} must be a list of at most {MAX_LIST} short strings")
            out[k] = list(v)
        else:
            raise ViewError(f"filter {k} must be text, true/false or a list of text")
    return out


def _row(r) -> dict:
    return {"id": r["id"], "operator": r["operator"], "page": r["page"], "name": r["name"],
            "filters": json.loads(r["filters"]), "created_ts": r["created_ts"], "updated_ts": r["updated_ts"]}


def list_views(db, operator: str, page: str | None = None, everyone: bool = False) -> list[dict]:
    _ensure(db)
    where, args = [], []
    if not everyone:
        where.append("operator = ?")
        args.append(operator)
    if page:
        where.append("page = ?")
        args.append(page)
    sql = "SELECT * FROM saved_views" + (" WHERE " + " AND ".join(where) if where else "")
    sql += " ORDER BY page, name COLLATE NOCASE"
    with db.conn() as c:
        return [_row(r) for r in c.execute(sql, args)]


def save(db, operator: str, page: str, name: str, filters: object) -> dict:
    """Create the view, or replace the filters of this operator's view of the same name."""
    _ensure(db)
    if page not in PAGES:
        raise ViewError(f"views are kept for {', '.join(PAGES)}")
    name = " ".join(str(name or "").split())
    if not name or len(name) > MAX_NAME:
        raise ViewError(f"a view needs a name of 1 to {MAX_NAME} characters")
    clean = clean_filters(filters)
    now = time.time()
    with db.conn() as c:
        have = c.execute("SELECT id FROM saved_views WHERE operator = ? AND page = ? AND name = ?",
                         (operator, page, name)).fetchone()
        if have:
            c.execute("UPDATE saved_views SET filters = ?, updated_ts = ? WHERE id = ?",
                      (json.dumps(clean), now, have["id"]))
            vid = have["id"]
        else:
            n = c.execute("SELECT COUNT(*) FROM saved_views WHERE operator = ? AND page = ?",
                          (operator, page)).fetchone()[0]
            if n >= MAX_PER_PAGE:
                raise ViewError(f"at most {MAX_PER_PAGE} saved views a page; remove one first")
            vid = c.execute("INSERT INTO saved_views(operator, page, name, filters, created_ts, updated_ts) "
                            "VALUES(?,?,?,?,?,?)", (operator, page, name, json.dumps(clean), now, now)).lastrowid
        r = c.execute("SELECT * FROM saved_views WHERE id = ?", (vid,)).fetchone()
    return _row(r)


def get(db, view_id: int) -> dict | None:
    _ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM saved_views WHERE id = ?", (view_id,)).fetchone()
    return _row(r) if r else None


def delete(db, view_id: int) -> None:
    _ensure(db)
    with db.conn() as c:
        c.execute("DELETE FROM saved_views WHERE id = ?", (view_id,))
