"""The secrets this server holds, so that a line can be blanked by their exact value.

shared/redact.py knows a credential by what is written around it (``password=…``) or by its shape. A program can
say one in its own words, with neither. What is in this server's settings and in the program's source is known
exactly, so it is blanked wherever it stands.

A value is taken only when nothing else in a trading journal can be it: no date, contract, file name or address.
A PIN is a plain number and so is a price: ``redact`` blanks it only on a line that also speaks of a login.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path

from app.child_env import API_ONLY, secret_name
from app.code_redact import CREDENTIAL_NAMES, STRING, secret_value
from shared import redact

# What a program calls its credentials. A string set beside one of these names is one, whatever it looks like.
_OWN = (r"(?:pass(?:wd|word|phrase|code)|pwd|(?<![a-z])m?pin(?![a-z])|totp|secret|seed|api_?key|private_?key"
        r"|client_?(?:code|id))\w*")
_OWNED = re.compile(_OWN, re.IGNORECASE)
_SET = re.compile(_OWN + r"""['"\])]*\s*(?::\s*\w+\s*)?[=:,]\s*[bru]?(['"])(?P<value>[^'"\s]{4,})\1""", re.IGNORECASE)
_SET_TO_NUMBER = re.compile(r"(?:pass(?:wd|word|code)|pwd|(?<![a-z])m?pin(?![a-z]))\w*\s*(?::\s*\w+\s*)?=\s*(\d{4,8})\b", re.IGNORECASE)
_NAMED = re.compile(_OWN + r"|jwt|bearer|cred(?:s|ential)|user_?(?:id|name)|login|" + "|".join(CREDENTIAL_NAMES), re.IGNORECASE)
_CLIENT = re.compile(r"client|user", re.IGNORECASE)
_CLIENT_CODE = re.compile(r"[A-Z]{1,4}\d{4,9}")
_PIN = re.compile(r"\d{4,8}")
_SEED = re.compile(r"[A-Z2-7]{16,}")
_LETTERS = re.compile(r"(?=.*[a-z])(?=.*[A-Z])[A-Za-z]{8,}")     # a key that happens to hold no digit
_ORDINARY = re.compile(r"^[\d\s.,:+/T-]+$|^(?:BANK|FIN|MIDCP)?NIFTY|^SENSEX|^BANKEX|^[CP]E\d|^/|://"
                       r"|\.(?:json|csv|txt|log|py|db|out|html?)$", re.IGNORECASE)


def _worth(value: str) -> bool:
    """Six characters or more, letters and digits both, and nothing a journal says of itself."""
    return (len(value) >= 6 and not re.search(r"\s", value) and any(c.isdigit() for c in value)
            and any(c.isalpha() for c in value) and not _ORDINARY.search(value))


def _given(value: str) -> bool:
    """What a credential's own name was set to: also a PIN, a seed or a key without a digit."""
    return bool(_worth(value) or _PIN.fullmatch(value) or _SEED.fullmatch(value) or _LETTERS.fullmatch(value))


def in_settings(env: Mapping[str, str] | None = None) -> set[str]:
    """The secrets among the environment's settings. Of an address, the part that is one."""
    found: set[str] = set()
    for name, value in (os.environ if env is None else env).items():
        if name.startswith("ANGEL_") or (name.startswith("MERIDIAN_") and (name in API_ONLY or secret_name(name))):
            if "://" in value:
                found.update(p for p in re.split(r"[/?&=@:]+", value.split("://", 1)[1])[1:] if _worth(p))
            elif _worth(value.strip()) or (_OWNED.search(name) and _given(value.strip())):
                found.add(value.strip())
    return found


def in_source(source: str) -> set[str]:
    """The secrets written into a program: what a credential's name is set to, what else stands on a line
    that names one, and long keys anywhere."""
    found: set[str] = set()
    for line in source.splitlines():
        found.update(m["value"] for m in _SET.finditer(line) if _given(m["value"]))
        found.update(_SET_TO_NUMBER.findall(line))
        named = _NAMED.search(line)
        for m in STRING.finditer(line):
            value = m["body"]
            here = named or (_CLIENT.search(line) and _CLIENT_CODE.fullmatch(value))
            if _worth(value) and (here or len(value) >= 16 and secret_value(value)):
                found.add(value)
    return found


_read: dict[str, int] = {}                                 # program file -> its mtime when it was read


def of_program(path: Path) -> None:
    """Know what a program about to run, or found running, carries. Read once for each file. Never raises."""
    try:
        changed = path.stat().st_mtime_ns
        if _read.get(str(path)) != changed:
            redact.know(in_source(path.read_text(encoding="utf-8", errors="replace")))
            _read[str(path)] = changed
    except OSError:
        pass
