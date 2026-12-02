"""Older journal lines given the structured type new lines are written with.

Lines filed before the event taxonomy (shared/event_types.py) have no ``type`` and no collapse key, so the
Journal's type filter and its "×N" groups would miss them. The desk's housekeeping (app/upkeep.py) fills them
in a batch at a time until none is left. A program's line also has its severity re-graded from its type: the
keyword grading filed startup settings such as ``failed brk : ...`` as errors. Other writers' levels stand.

Display bookkeeping only: nothing here is read by a program or the trading engine.
"""

from __future__ import annotations

from shared import event_types

BATCH = 2000
MAX_BATCHES = 10   # 20,000 lines a tick at most; the rest waits for the next


def backfill(db, batch: int = BATCH, max_batches: int = MAX_BATCHES) -> int:
    """Type the oldest untyped lines. Returns how many were done (0 once the journal is fully typed)."""
    done = 0
    for _ in range(max_batches):
        rows = db.untyped_events(limit=batch)
        if not rows:
            break
        updates = []
        for r in rows:
            msg = r.get("message") or ""
            level = r.get("level") or "info"
            t = event_types.infer_type(level, r.get("source") or "", msg)
            if r.get("source") == "program":
                level = event_types.severity(t, level)
            updates.append((t, event_types.fingerprint(t, msg), level, int(r["id"])))
        done += db.set_event_types(updates)
        if len(rows) < batch:
            break
    return done
