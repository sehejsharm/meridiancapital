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
