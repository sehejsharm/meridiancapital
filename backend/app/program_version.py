"""Which version a program says it is, read from its own file.

``algo_versions.version`` counts uploads: the third file sent is 3, whatever is in it. The
desk printed that count as "v3", so putting v24 back after v25 read "v27" (30 Dec 2026).
The count still numbers the row (its file name and its encryption are tied to it); what the
desk shows is what the file says:

* ``program_version``: the highest vN that opens a comment or a docstring ("# v24: ...").
  Every change to a program is noted that way, so the highest is the file's own.
* ``program_label``: its VERSION constant ("config5-v17-3L" -> "Config #5 v17-3L").

Read as text, never run. frontend/lib/programVersion.ts applies the same rule to a file before
it is uploaded; tests/program_versions.json holds the cases both must pass.
"""

from __future__ import annotations

import re

from app import code_redact

_TAG = re.compile(r"""(?:^|\s)(?:#+|\"\"\"|''')[ \t]*v(\d{1,3}(?:\.\d{1,2})?)(?=[\s:(),;]|\.(?!\d)|$)""", re.MULTILINE)
_VERSION = re.compile(r"""^VERSION[ \t]*=[ \t]*(["'])([A-Za-z0-9 ._:+#-]{1,40})\1""", re.MULTILINE)
_CONFIG = re.compile(r"^config(\d+)-(v.+)$")


def _key(v: str) -> tuple[int, int]:
    major, _, minor = v.partition(".")
    return int(major), int(minor or 0)


def read(source: str) -> dict:
    """{"program_version": "v24" | None, "program_label": "Config #5 v17-3L" | None}"""
    source = (source or "").replace("\r\n", "\n")
    tags = _TAG.findall(source)
    found = _VERSION.search(source)
    label = found.group(2).strip() if found else ""
    if label and code_redact.secret_value(label):
        label = ""
    return {
        "program_version": f"v{max(tags, key=_key)}" if tags else None,
        "program_label": _CONFIG.sub(r"Config #\1 \2", label) or None,
    }


NOTHING = {"program_version": None, "program_label": None}


def of(db, version: dict | None) -> dict:
    """``read`` for a stored version, worked out once. Display only: it never fails a page."""
    from app.programs import cached_fact

    try:
        return dict(cached_fact(db, version, "program_version", read) or NOTHING)
    except Exception:
        return dict(NOTHING)


def name(db, version: dict) -> str:
    """"v24 (upload 27)" for the journal and the audit log; "upload 27" when the file does not say."""
    said = of(db, version)
    shown = said["program_version"] or said["program_label"]
    return f"{shown} (upload {version['version']})" if shown else f"upload {version['version']}"
