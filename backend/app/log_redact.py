"""Journal lines as the desk shows them: anything shaped like a credential blanked.

A program says what it is doing by printing, and the desk files what it prints in
the journal. A program that prints its own settings, or a traceback that echoes a
line of its code, could put an Angel value on every operator's screen. This is a
display layer only: the database keeps the line as it was written, and the full
log download is the owner's (app/routers/desk.py).
"""

from __future__ import annotations

import re

MASK = "•••"

_RULES = (
    # ANGEL_API_KEY=..., ANGEL_PASSWORD: ..., os.environ["ANGEL_TOTP_SECRET"] = "..."
    (re.compile(r"""(ANGEL_[A-Z_]+['"\]]*\s*[=:]\s*)(['"]?)[^\s'",;)]+\2"""), lambda m: m.group(1) + MASK),
    # password=..., pin: ..., totp_secret = ..., api_key=..., client_code=..., jwt token ...
    (re.compile(r"""(?i)\b((?:api[_-]?key|secret|token|password|passwd|pwd|m?pin|totp(?:[_-]?secret)?|"""
                r"""client[_-]?(?:code|id)|clientcode|private[_-]?key|passphrase)['"\]]*\s*[=:]\s*)"""
                r"""(['"]?)[^\s'",;)]+\2"""),
     lambda m: m.group(1) + MASK),
    # A JWT anywhere.
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}(?:\.[A-Za-z0-9_-]+){0,2}"), lambda m: MASK),
    # A base32 TOTP seed: 16+ characters of A-Z and 2-7 with at least one digit.
    # (Index option and future symbols such as BANKNIFTY27NOV25FUT are left alone.)
    (re.compile(r"\b(?!(?:BANK|FIN|MIDCP)?NIFTY|SENSEX|BANKEX)(?=[A-Z2-7]*[2-7])[A-Z2-7]{16,}={0,6}(?![A-Za-z0-9])"),
     lambda m: MASK),
    # An Angel client code named as one ("client A123456", "user: AB12345").
    (re.compile(r"(?i)\b(client|user(?:\s*id)?|login)(\W{1,3})([A-Z]{1,3}\d{4,9})\b"),
     lambda m: m.group(1) + m.group(2) + MASK),
)


def redact(text: str | None) -> str:
    out = str(text or "")
    for rx, repl in _RULES:
        out = rx.sub(repl, out)
    return out


def redact_events(events: list[dict]) -> list[dict]:
    """Copies of journal rows with each message (and any string in ``extra``) redacted."""
    out = []
    for e in events:
        row = dict(e)
        if "message" in row:
            row["message"] = redact(row.get("message"))
        if isinstance(row.get("extra"), dict):
            row["extra"] = {k: redact(v) if isinstance(v, str) else v for k, v in row["extra"].items()}
        out.append(row)
    return out
