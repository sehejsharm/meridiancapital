"""Reading the audit log, and the one rule for which algorithm an entry is about.

Every action on the desk is written by ``Database.audit`` under the account that
did it (the principal's subject: the owner's name or an operator's). Entries about
one algorithm also carry its id, so a deck can show its own history.
"""

from __future__ import annotations

from app import operators

MAX_LIMIT = 500


def algo_from_detail(db, detail: str) -> str | None:
    """The algorithm an entry from the control routes is about: their details lead
    with its id ("sell-now gk-3", "gk-3 week=…"). Only a registered id counts."""
    first = (detail or "").split(" ", 1)[0].strip(",")
    if not first or len(first) > 80:
        return None
    try:
        return first if db.algo(first) else None
    except Exception:
        return None


def query(db, limit: int = 200, actor: str | None = None, action: str | None = None,
          algo_id: str | None = None, before_id: int | None = None) -> dict:
    """Newest first. ``action`` matches exactly, or as a prefix of dotted actions
    ("algo" matches "algo.start"); ``actor`` matches the account name, any case."""
    limit = max(1, min(int(limit), MAX_LIMIT))
    where, args = [], []
    if actor:
        where.append("actor = ? COLLATE NOCASE")
        args.append(actor.strip())
    if action:
        a = action.strip()
        where.append("(action = ? OR action LIKE ? ESCAPE '\\')")
        args += [a, a.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + ".%"]
    if algo_id:
        where.append("algo_id = ?")
        args.append(algo_id.strip())
    if before_id is not None:
        where.append("id < ?")
        args.append(int(before_id))
    sql = "SELECT id, ts, actor, action, detail, ip, algo_id FROM audit_log"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id DESC LIMIT ?"
    with db.conn() as c:
        rows = [dict(r) for r in c.execute(sql, (*args, limit))]
    names = operators.display_names(db)
    for r in rows:
        r["actor_display"] = names.get(str(r["actor"]).lower(), r["actor"])
    return {"rows": rows, "next_before_id": rows[-1]["id"] if len(rows) == limit else None}


# ── the chain: verify, export, retention (shared/audit_chain.py) ─────────────
K_RETENTION_DAYS = "audit:retention_days"
# Retention is the owner's (and compliance's) call (D7). Until it is made, nothing is
# removed; when it is, no setting below a year is accepted, so a slip cannot wipe the trail.
MIN_RETENTION_DAYS = 365
MAX_RETENTION_DAYS = 36500
CSV_FIELDS = ("id", "ts", "actor", "action", "detail", "ip", "algo_id", "prev_hash", "hash")


def verify(db) -> dict:
    from shared import audit_chain

    with db.conn() as c:
        return audit_chain.verify(c)


def retention_days(db) -> int | None:
    """None (the default): every entry is kept for ever."""
    try:
        v = db.kv_get(K_RETENTION_DAYS, None)
    except Exception:
        return None
    return int(v) if v else None


def set_retention_days(db, days: int | None) -> int | None:
    if days:
        days = int(days)
        if not MIN_RETENTION_DAYS <= days <= MAX_RETENTION_DAYS:
            raise ValueError(f"retention is 'keep everything' (blank) or at least {MIN_RETENTION_DAYS} days")
    db.kv_set(K_RETENTION_DAYS, days or None)
    return days or None


def apply_retention(db, today) -> int:
    """Remove entries older than the retention setting, keeping the chain verifiable.
    A no-op unless the owner set one."""
    from datetime import timedelta

    from shared import audit_chain

    days = retention_days(db)
    if not days:
        return 0
    cutoff = (today - timedelta(days=days)).isoformat()
    with db.conn() as c:
        return audit_chain.prune(c, cutoff)


def _csv_cell(value) -> str:
    """Text a spreadsheet will not run: a leading = + - @ (or tab/CR) is prefixed with '."""
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv(db, actor: str | None = None, action: str | None = None, algo_id: str | None = None):
    """Every entry, oldest first, with its chain fields, as CSV text (a generator of lines)."""
    import csv
    import io

    where, args = [], []
    if actor:
        where.append("actor = ? COLLATE NOCASE")
        args.append(actor.strip())
    if action:
        a = action.strip()
        where.append("(action = ? OR action LIKE ? ESCAPE '\\')")
        args += [a, a.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + ".%"]
    if algo_id:
        where.append("algo_id = ?")
        args.append(algo_id.strip())
    sql = f"SELECT {', '.join(CSV_FIELDS)} FROM audit_log"
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY id"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_FIELDS)
    with db.conn() as c:
        rows = c.execute(sql, args).fetchall()
    out = [buf.getvalue()]
    for r in rows:
        buf.seek(0)
        buf.truncate()
        w.writerow([_csv_cell(r[f]) for f in CSV_FIELDS])
        out.append(buf.getvalue())
    return out
