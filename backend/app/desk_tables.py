"""Tables the desk's own tools keep (saved views, trade reviews, alert acknowledgements, the
pre-market checklist, planner notes).

Each is additive: created with ``CREATE TABLE IF NOT EXISTS`` the first time it is used,
never altering a table that already exists, and never touching the trading record. A
database without them works exactly as before; dropping them loses only annotations.
"""

from __future__ import annotations

import threading

_ready: set[tuple[str, str]] = set()
_lock = threading.Lock()


def ensure(db, name: str, schema: str) -> None:
    """Run ``schema`` (idempotent DDL) once per database file and process."""
    key = (str(db.path), name)
    if key in _ready:
        return
    with _lock:
        if key in _ready:
            return
        with db.conn() as c:
            c.executescript(schema)
        _ready.add(key)
