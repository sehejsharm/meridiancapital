"""Named operators who share the desk.

The owner is the account that has always been here: the PIN in the environment
(``settings.password_hash``) under ``settings.operator``. It is not stored in the
table below. Its PIN starts as the one in the environment; once the owner changes
it in the app, the new hash lives in the database and takes precedence. The owner
can also set a display name.

Every other operator is created by the owner from inside the app, with a password
the owner sets. Nothing is seeded: no operator and no password comes from the
environment, a script or a migration. Passwords are PBKDF2 hashes
(security.hash_password) and are never logged or returned.

A token issued to an operator carries ``role: operator`` and the account's
session id (``osid``). require_auth looks the account up on every call: disabled,
deleted, or a reset password (which draws a new session id) and the session is
refused. The owner's tokens never touch this table.
"""

from __future__ import annotations

import base64
import contextlib
import re
import secrets
import threading
import time

from app import late
from app.config import settings
from app.security import PBKDF2_ROUNDS, hash_password

OWNER = "owner"
OPERATOR = "operator"

NAME_RE = re.compile(r"^[A-Za-z0-9_-]{2,32}$")
MIN_PASSWORD = 8
MAX_PASSWORD = 256
MAX_DISPLAY = 40
# Names that would read as something else in a URL or a log.
RESERVED = frozenset({"me", "owner", "unknown", "system", "admin", "root"})

K_OWNER_DISPLAY = "operators:owner_display_name"
K_OWNER_HASH = "operators:owner_password_hash"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS operators (
    name          TEXT PRIMARY KEY COLLATE NOCASE,
    display_name  TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'operator',
    password_hash TEXT NOT NULL,
    session_id    TEXT NOT NULL,
    disabled      INTEGER NOT NULL DEFAULT 0,
    created_ts    REAL NOT NULL,
    created_by    TEXT NOT NULL,
    last_login    REAL
);
-- Which operator entered the right password on a device still waiting for
-- approval, so the session it claims once approved is that operator's.
CREATE TABLE IF NOT EXISTS operator_device_claims (
    device_id TEXT PRIMARY KEY,
    operator  TEXT NOT NULL,
    ts        REAL NOT NULL
);
"""

_ready: set[str] = set()
_ready_lock = threading.Lock()


class OperatorError(ValueError):
    """A request the owner can fix (bad name, short password, no such operator)."""


def ensure(db) -> None:
    key = str(db.path)
    if key in _ready:
        return
    with _ready_lock:
        if key in _ready:
            return
        with db.conn() as c:
            c.executescript(_SCHEMA)
        _ready.add(key)


# ── the owner ────────────────────────────────────────────────────────────────
def is_owner_name(name: str | None) -> bool:
    return bool(name) and name.strip().lower() == settings.operator.strip().lower()


def owner_hash(db) -> str:
    """The owner's password hash: the one set in the app, else the environment's."""
    try:
        v = db.kv_get(K_OWNER_HASH, None)
    except Exception:
        v = None
    return str(v) if v else settings.password_hash


# When the owner's PIN last changed, and the one session that changed it (its jti):
# every other owner session issued before then is ended.
K_OWNER_SESSIONS = "operators:owner_sessions_after"

# What a pending device's claim records when the owner asked for it. Never a valid
# operator name (NAME_RE allows no "@"), so no operator account can stand in for it.
OWNER_CLAIM = "@owner"


def set_owner_password(db, password: str, keep_session: str | None = None) -> None:
    """The owner's new PIN. Every other owner session ends; ``keep_session`` (the jti
    of the session that made the change) stays signed in."""
    check_password(password)
    db.kv_set(K_OWNER_HASH, hash_password(password))
    db.kv_set(K_OWNER_SESSIONS, {"after_ms": int(time.time() * 1000), "keep": keep_session or ""})


def owner_session_problem(db, payload: dict) -> str | None:
    """An owner token issued before the PIN last changed is dead, except the one session
    that changed it (and the WebSocket tickets minted from it)."""
    try:
        rec = db.kv_get(K_OWNER_SESSIONS, None)
    except Exception:
        return None
    if not isinstance(rec, dict):
        return None
    from app import devices

    if devices.issued_ms(payload) > int(rec.get("after_ms") or 0):
        return None
    keep = str(rec.get("keep") or "")
    mine = str(payload.get("pjti") or payload.get("jti") or "")
    if keep and secrets.compare_digest(keep, mine):
        return None
    return "the owner's PIN was changed — sign in again"


def owner_display(db) -> str:
    try:
        v = db.kv_get(K_OWNER_DISPLAY, None)
    except Exception:
        v = None
    return str(v) if v else settings.operator


# ── reading ──────────────────────────────────────────────────────────────────
def _row(db, name: str) -> dict | None:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM operators WHERE name=?", (name.strip(),)).fetchone()
    return dict(r) if r else None


def get(db, name: str) -> dict | None:
    """The stored account (hash included: internal use only), case-insensitive."""
    if not name or len(name) > 64:
        return None
    return _row(db, name)


def desk_role(row: dict | None) -> str:
    """An operator account's desk role (app/rbac.py). Accounts from before roles store
    "operator", which reads as Trader: exactly the access they had."""
    from app import rbac

    return rbac.normalize(row.get("role") if row else None)


def public(row: dict) -> dict:
    from app import rbac

    role = desk_role(row)
    return {
        "name": row["name"],
        "display_name": row["display_name"],
        "role": role,
        "role_label": rbac.ROLE_LABEL[role],
        "account": OPERATOR,
        "disabled": bool(row["disabled"]),
        "created_at": row["created_ts"],
        "last_login": row["last_login"],
    }


def listing(db) -> list[dict]:
    ensure(db)
    with db.conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM operators ORDER BY created_ts")]
    owner = {
        "name": settings.operator, "display_name": owner_display(db), "role": OWNER, "role_label": "Owner",
        "account": OWNER, "disabled": False, "created_at": None, "last_login": None,
    }
    return [owner] + [public(r) for r in rows]


def listing_with_security(db) -> list[dict]:
    """The accounts screen: each account with its authenticator state (never a secret)."""
    from app import totp

    states = totp.states(db)
    out = []
    for a in listing(db):
        st = states.get(a["name"].lower(), {})
        out.append({**a, "totp_enabled": bool(st.get("enabled")), "totp_required": bool(st.get("required"))})
    return out


def display_name(db, name: str) -> str:
    if is_owner_name(name):
        return owner_display(db)
    row = get(db, name)
    return row["display_name"] if row else name


def display_names(db) -> dict[str, str]:
    """Lower-cased account name -> display name, for labelling audit rows."""
    ensure(db)
    with db.conn() as c:
        out = {r["name"].lower(): r["display_name"]
               for r in c.execute("SELECT name, display_name FROM operators")}
    out[settings.operator.lower()] = owner_display(db)
    return out


def session_problem(db, payload: dict) -> str | None:
    """Why an operator's otherwise valid token no longer opens the desk. Owner
    tokens (no role claim, or role owner) are never looked at."""
    return session_state(db, payload)[0]


def session_state(db, payload: dict) -> tuple[str | None, str, bool]:
    """(why the token no longer opens the desk or None, the account's desk role, whether the
    session may only enrol an authenticator). One indexed lookup for an operator."""
    role = payload.get("role") or OWNER
    if role == OWNER:
        return owner_session_problem(db, payload), OWNER, False
    if role != OPERATOR:
        return "sign in again", OWNER, False
    row = get(db, str(payload.get("sub") or ""))
    if row is None:
        return "this operator account no longer exists — sign in again", OWNER, False
    if row["disabled"]:
        return "this operator account is disabled", OWNER, False
    if not secrets.compare_digest(str(payload.get("osid") or ""), row["session_id"]):
        return "this operator's password was reset — sign in again", OWNER, False
    from app import totp

    return None, desk_role(row), totp.restricted(db, row["name"])


# ── validation ───────────────────────────────────────────────────────────────
def clean_name(name: str) -> str:
    name = (name or "").strip()
    if not NAME_RE.match(name):
        raise OperatorError("a name is 2–32 letters, digits, '-' or '_'")
    if name.lower() in RESERVED or is_owner_name(name):
        raise OperatorError("that name is taken")
    return name


def clean_display(value: str | None, fallback: str) -> str:
    v = " ".join((value or "").split())
    if not v:
        return fallback
    if len(v) > MAX_DISPLAY:
        raise OperatorError(f"a display name is at most {MAX_DISPLAY} characters")
    if any(ord(ch) < 32 for ch in v):
        raise OperatorError("a display name cannot contain control characters")
    return v


def check_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise OperatorError(f"a password is at least {MIN_PASSWORD} characters")
    if len(password) > MAX_PASSWORD:
        raise OperatorError(f"a password is at most {MAX_PASSWORD} characters")
    return password


# ── writes (owner only; the router enforces that) ────────────────────────────
def _forget_fund_role(c, name: str) -> None:
    """The role a name held on the fund's books goes with its account, and a new account starts without one,
    whoever had the name before."""
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fund_roles'").fetchone():
        c.execute("DELETE FROM fund_roles WHERE subject=? COLLATE NOCASE", (name,))


def create(db, name: str, password: str, display: str | None, by: str, role: str | None = None) -> dict:
    from app import rbac

    name = clean_name(name)
    shown = clean_display(display, name)
    check_password(password)
    role = (role or rbac.DEFAULT_NEW_OPERATOR).strip().lower()
    if role not in rbac.ASSIGNABLE:
        raise OperatorError("a role is one of " + ", ".join(rbac.ROLE_LABEL[r] for r in rbac.ASSIGNABLE))
    if get(db, name):
        raise OperatorError("that name is taken")
    digest = hash_password(password)
    with db.conn() as c:
        try:
            c.execute(
                """INSERT INTO operators(name, display_name, role, password_hash, session_id, disabled,
                                         created_ts, created_by) VALUES(?,?,?,?,?,0,?,?)""",
                (name, shown, role, digest, secrets.token_hex(16), time.time(), by),
            )
        except Exception as exc:  # the UNIQUE constraint, under a race
            raise OperatorError("that name is taken") from exc
        _forget_fund_role(c, name)
    return public(_row(db, name))


def _require(db, name: str) -> dict:
    if is_owner_name(name):
        raise OperatorError("the owner account is managed by its PIN, not here")
    row = get(db, name)
    if row is None:
        raise LookupError("no such operator")
    return row


def set_password(db, name: str, password: str) -> dict:
    """A new password, and a new session id: every session the old one opened ends."""
    row = _require(db, name)
    check_password(password)
    digest = hash_password(password)
    with db.conn() as c:
        c.execute("UPDATE operators SET password_hash=?, session_id=? WHERE name=?",
                  (digest, secrets.token_hex(16), row["name"]))
    return public(_row(db, row["name"]))


def _forget_phones(db, name: str) -> None:
    """No alerts for them any more (app/webpush.py checks again before each one). Outside a save of several parts:
    the list of phones has a lock of its own."""
    from app import webpush

    webpush.forget(db, account=name)


def set_disabled(db, name: str, disabled: bool) -> dict:
    row = _require(db, name)
    if disabled:
        _forget_phones(db, row["name"])
    with db.conn() as c:
        c.execute("UPDATE operators SET disabled=? WHERE name=?", (1 if disabled else 0, row["name"]))
    return public(_row(db, row["name"]))


def delete(db, name: str) -> dict:
    from app import totp

    row = _require(db, name)
    totp.ensure(db)
    _forget_phones(db, row["name"])
    with db.tx() as c:
        c.execute("DELETE FROM operators WHERE name=?", (row["name"],))
        c.execute("DELETE FROM operator_device_claims WHERE operator=?", (row["name"],))
        _forget_fund_role(c, row["name"])
        totp.forget(c, row["name"])
    return public(row)


def set_role(db, name: str, role: str) -> tuple[dict, str]:
    """A new desk role for an operator account; returns (the account, its role before).
    Read on every request, so it applies at once; the account's sessions carry on."""
    from app import rbac

    row = _require(db, name)
    role = (role or "").strip().lower()
    if role not in rbac.ASSIGNABLE:
        raise OperatorError("a role is one of " + ", ".join(rbac.ROLE_LABEL[r] for r in rbac.ASSIGNABLE))
    before = desk_role(row)
    with db.conn() as c:
        c.execute("UPDATE operators SET role=? WHERE name=?", (role, row["name"]))
    return public(_row(db, row["name"])), before


def require_account(db, name: str) -> dict:
    """An operator account by name (case-insensitive), or LookupError/OperatorError."""
    return _require(db, name)


def set_display(db, name: str, display: str) -> str:
    if is_owner_name(name):
        shown = clean_display(display, settings.operator)
        db.kv_set(K_OWNER_DISPLAY, shown)
        return shown
    row = _require(db, name)
    shown = clean_display(display, row["name"])
    with db.conn() as c:
        c.execute("UPDATE operators SET display_name=? WHERE name=?", (shown, row["name"]))
    return shown


def touch_login(db, name: str) -> None:
    """When it last signed in. Never raises: a sign-in does not wait for it (app/late.py)."""
    if is_owner_name(name):
        return
    with contextlib.suppress(*late.FAILED), late.trying(db):
        ensure(db)
        with db.conn() as c:
            c.execute("UPDATE operators SET last_login=? WHERE name=?", (time.time(), name))


# ── sign-in ──────────────────────────────────────────────────────────────────
# Random salt and a random digest: verifying against it costs the full PBKDF2 work,
# and no password produces it. Made per process, at no cost.
_DUMMY = (f"pbkdf2_sha256${PBKDF2_ROUNDS}${base64.b64encode(secrets.token_bytes(16)).decode()}"
          f"${base64.b64encode(secrets.token_bytes(32)).decode()}")


def dummy_hash() -> str:
    """Verified when the name is unknown or disabled, so a wrong name costs the same
    as a wrong password and answers the same."""
    return _DUMMY


def remember_claim(db, device_id: str, operator: str) -> None:
    ensure(db)
    with db.conn() as c:
        c.execute(
            """INSERT INTO operator_device_claims(device_id, operator, ts) VALUES(?,?,?)
               ON CONFLICT(device_id) DO UPDATE SET operator=excluded.operator, ts=excluded.ts""",
            (device_id, operator, time.time()),
        )


def take_claim(db, device_id: str) -> str | None:
    """Who asked for this device's approval: an operator's name, ``OWNER_CLAIM``, or
    None when nothing is recorded (the claim must then be refused)."""
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT operator FROM operator_device_claims WHERE device_id=?", (device_id,)).fetchone()
        c.execute("DELETE FROM operator_device_claims WHERE device_id=?", (device_id,))
    return r["operator"] if r else None
