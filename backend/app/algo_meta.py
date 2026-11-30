"""What the desk shows about an algorithm beyond its registration, and what changed
between two of its uploads.

* ``display_name``: the name a deck shows ("Ganesh Kavach"), set by the owner.
  Without one, the registered name with any trailing version number dropped.
* ``angel_account_label``: which Angel One account it trades on, as the owner
  calls it ("Account 2"). A label only, never a client code; nothing here is
  read by the start path.
* ``changes``: bullet points comparing an upload with the version before it,
  built only from setting names and numbers, function names, CODE_REV/VERSION
  and line counts. No line of source is ever copied into it, and any name that
  looks like a credential is left out.

Kept in tables of its own: the registry's tables, and everything that starts or
stops a program, are untouched.
"""

from __future__ import annotations

import ast
import json
import re
import threading
import time

from app import code_redact
from app.program_config import parse_source_numbers

MAX_DISPLAY = 40
MAX_LABEL = 40

_SCHEMA = """
CREATE TABLE IF NOT EXISTS algo_meta (
    algo_id             TEXT PRIMARY KEY,
    display_name        TEXT,
    angel_account_label TEXT,
    updated_ts          REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS algo_version_changes (
    version_id  INTEGER PRIMARY KEY,
    algo_id     TEXT NOT NULL,
    changes     TEXT NOT NULL
);
"""

_ready: set[str] = set()
_lock = threading.Lock()


def ensure(db) -> None:
    key = str(db.path)
    if key in _ready:
        return
    with _lock:
        if key in _ready:
            return
        with db.conn() as c:
            c.executescript(_SCHEMA)
        _ready.add(key)


class MetaError(ValueError):
    pass


# ── display name and account label ───────────────────────────────────────────
_TRAILING_VERSION = re.compile(r"\s+v?\d+(?:\.\d+)*\s*$", re.IGNORECASE)


def default_display_name(name: str) -> str:
    """"Ganesh Kavach 3" -> "Ganesh Kavach"; "GANESH KAVACH 50K" is left alone."""
    name = (name or "").strip()
    stripped = _TRAILING_VERSION.sub("", name).strip()
    return stripped or name


def get(db, algo_id: str) -> dict:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT display_name, angel_account_label FROM algo_meta WHERE algo_id=?",
                      (algo_id,)).fetchone()
    return dict(r) if r else {"display_name": None, "angel_account_label": None}


def view_fields(db, algo: dict) -> dict:
    meta = get(db, algo["id"])
    return {
        "display_name": meta.get("display_name") or default_display_name(algo.get("name") or algo["id"]),
        "display_name_set": bool(meta.get("display_name")),
        "angel_account_label": meta.get("angel_account_label") or None,
    }


def _clean(value: str, limit: int, what: str) -> str:
    v = " ".join((value or "").split())
    if len(v) > limit:
        raise MetaError(f"{what} is at most {limit} characters")
    if any(ord(ch) < 32 for ch in v):
        raise MetaError(f"{what} cannot contain control characters")
    return v


# A client code (A123456), a long number, or anything shaped like a key: the label
# is shown on every deck, so it must never be the account's identifier itself.
_CODE_LIKE = re.compile(r"\b[A-Za-z]{0,4}\d{4,}\b")


def set_fields(db, algo_id: str, display_name: str | None = None,
               angel_account_label: str | None = None) -> tuple[dict, list[str]]:
    """Returns the new fields and what changed, as "field: old → new" lines."""
    cur = get(db, algo_id)
    new = dict(cur)
    if display_name is not None:
        v = _clean(display_name, MAX_DISPLAY, "a display name")
        if not v:
            raise MetaError("a display name is 1–40 characters")
        new["display_name"] = v
    if angel_account_label is not None:
        v = _clean(angel_account_label, MAX_LABEL, "an account label")
        if v and (_CODE_LIKE.search(v) or code_redact.secret_value(v) and " " not in v):
            raise MetaError("use a label such as 'Account 2' — never the client code or any credential")
        new["angel_account_label"] = v or None
    changed = [f"{k}: {cur.get(k) or '—'} → {new.get(k) or '—'}"
               for k in ("display_name", "angel_account_label") if cur.get(k) != new.get(k)]
    if changed:
        ensure(db)
        with db.conn() as c:
            c.execute(
                """INSERT INTO algo_meta(algo_id, display_name, angel_account_label, updated_ts) VALUES(?,?,?,?)
                   ON CONFLICT(algo_id) DO UPDATE SET display_name=excluded.display_name,
                     angel_account_label=excluded.angel_account_label, updated_ts=excluded.updated_ts""",
                (algo_id, new.get("display_name"), new.get("angel_account_label"), time.time()),
            )
    return new, changed


def forget(db, algo_id: str) -> None:
    ensure(db)
    with db.conn() as c:
        c.execute("DELETE FROM algo_meta WHERE algo_id=?", (algo_id,))


# ── what changed between two uploads ─────────────────────────────────────────
# Any name matching this is left out of the summary entirely (owner's rule).
CREDENTIAL_NAME = re.compile(r"ANGEL_|api_key|totp|password|client_id|secret|pin|MAC|IP", re.IGNORECASE)
MAX_NAMES = 15
_SAFE_REV = re.compile(r"^[A-Za-z0-9 ._:+-]{1,40}$")


def _hidden(name: str) -> bool:
    return bool(CREDENTIAL_NAME.search(name)) or code_redact.sensitive_line(name)


def _fmt(v) -> str:
    if isinstance(v, float):
        return repr(round(v, 10))
    return repr(v) if not isinstance(v, (int, bool)) and v is not None else str(v)


def _functions(tree: ast.AST, source: str) -> dict[str, str]:
    """Qualified name -> its source text, for module-level functions and class methods."""
    out: dict[str, str] = {}

    def walk(body, prefix: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[prefix + node.name] = ast.get_source_segment(source, node) or ast.dump(node)
            elif isinstance(node, ast.ClassDef):
                walk(node.body, f"{prefix}{node.name}.")

    walk(getattr(tree, "body", []), "")
    return out


def _revisions(tree: ast.AST) -> dict[str, str]:
    """CODE_REV and VERSION, when set to a short plain literal."""
    out = {}
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in ("CODE_REV", "VERSION") and isinstance(node.value, ast.Constant):
                v = node.value.value
                if isinstance(v, (int, float)) or (isinstance(v, str) and _SAFE_REV.match(v)
                                                  and not code_redact.secret_value(v)):
                    out[name] = str(v)
    return out


def _names(label: str, names: list[str]) -> str:
    shown = sorted(names)[:MAX_NAMES]
    more = len(names) - len(shown)
    return f"{label}: {', '.join(shown)}" + (f" (+{more} more)" if more > 0 else "")


def summarize(old_source: str, new_source: str) -> list[str]:
    """Bullet points describing new_source against old_source. Names and numbers only."""
    old_source, new_source = old_source or "", new_source or ""
    if old_source == new_source:
        return ["Same code as the previous version"]
    bullets: list[str] = []
    try:
        old_tree, new_tree = ast.parse(old_source), ast.parse(new_source)
    except SyntaxError:
        old_tree = new_tree = None
        bullets.append("One of the two versions does not parse: only the line counts are compared")

    hidden = 0
    if old_tree is not None:
        was, now = parse_source_numbers(old_source), parse_source_numbers(new_source)
        for k in sorted(set(was) | set(now)):
            if was.get(k, object()) == now.get(k, object()) and (k in was) == (k in now):
                continue
            if _hidden(k):
                hidden += 1
            elif k in was and k in now:
                bullets.append(f"{k} {_fmt(was[k])} → {_fmt(now[k])}")
            elif k in now:
                bullets.append(f"Setting added: {k} = {_fmt(now[k])}")
            else:
                bullets.append(f"Setting removed: {k} (was {_fmt(was[k])})")

        rev_was, rev_now = _revisions(old_tree), _revisions(new_tree)
        for k in ("CODE_REV", "VERSION"):
            if rev_was.get(k) != rev_now.get(k) and (k in rev_was or k in rev_now):
                bullets.append(f"{k} {rev_was.get(k, '—')} → {rev_now.get(k, '—')}")

        f_was, f_now = _functions(old_tree, old_source), _functions(new_tree, new_source)
        added = [n for n in f_now if n not in f_was]
        removed = [n for n in f_was if n not in f_now]
        changed = [n for n in f_now if n in f_was and f_now[n] != f_was[n]]
        for label, names in (("Functions added", added), ("Functions removed", removed),
                             ("Functions changed", changed)):
            shown = [n for n in names if not _hidden(n)]
            hidden += len(names) - len(shown)
            if shown:
                bullets.append(_names(label, shown))
    if hidden:
        bullets.append(f"{hidden} other change(s) to credential-like names, not listed")

    a, b = len(old_source.splitlines()), len(new_source.splitlines())
    bullets.append(f"Lines {a} → {b} ({b - a:+d})")
    return bullets


def store_changes(db, version_id: int, algo_id: str, changes: list[str]) -> None:
    ensure(db)
    with db.conn() as c:
        c.execute(
            """INSERT INTO algo_version_changes(version_id, algo_id, changes) VALUES(?,?,?)
               ON CONFLICT(version_id) DO UPDATE SET changes=excluded.changes""",
            (version_id, algo_id, json.dumps(changes)),
        )


def changes_for(db, version_ids: list[int]) -> dict[int, list[str]]:
    ids = [int(v) for v in version_ids if v is not None]
    if not ids:
        return {}
    ensure(db)
    with db.conn() as c:
        rows = c.execute(
            f"SELECT version_id, changes FROM algo_version_changes WHERE version_id IN ({','.join('?' * len(ids))})",
            ids,
        ).fetchall()
    out = {}
    for r in rows:
        try:
            out[int(r["version_id"])] = list(json.loads(r["changes"]))
        except (TypeError, ValueError):
            continue
    return out
