"""Journal lines as the desk shows them: anything shaped like a credential or an address blanked.

A program says what it is doing by printing, and the desk files what it prints in
the journal. A program that prints its own settings, a traceback that echoes a
line of its code, or Angel's library logging a failed request's headers could put
an Angel value, the server's IP or its MAC address on every operator's screen.

Two layers (defence in depth): the writer redacts before a line is stored
(``Database.add_event``, shared/redact.py), and every read through the API
redacts again here — for rows written before the writer did, and for any shape
the writer missed. The unredacted rows (as stored) are only for an account that
``app.security.can_read_raw_logs`` allows: today the owner.
"""

from __future__ import annotations

from shared.redact import MASK, redact, redact_extra

__all__ = ["MASK", "redact", "redact_events"]


def redact_events(events: list[dict]) -> list[dict]:
    """Copies of journal rows with each message (and every string in ``extra``) redacted."""
    out = []
    for e in events:
        row = dict(e)
        if "message" in row:
            row["message"] = redact(row.get("message"))
        if isinstance(row.get("extra"), (dict, list)):
            row["extra"] = redact_extra(row["extra"])
        out.append(row)
    return out
