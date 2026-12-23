"""Authenticator codes (TOTP, RFC 6238) for desk accounts: optional, per account.

* **Enrolment** is the account's own choice, from a signed-in session: a new secret
  is shown once as an ``otpauth://`` link (the page draws it as a QR code) and is
  switched on only when a first code from the app is confirmed. Ten one-time
  recovery codes are shown then; only their PBKDF2 hashes are kept.
* **Required.** The owner can require it for an operator account. Nothing is
  required on upgrade, so nobody is locked out: an account that is required to
  have one and has none yet signs in with its password as before, and that session
  may only enrol an authenticator (or sign out) until it does (app/rbac.py).
* **Sign-in** then takes the code after the password (or a recovery code). Each
  code is accepted once (the last time step is kept), and wrong codes are limited
  per account as well as by the sign-in lockout, so they cannot be guessed from
  many addresses at once. Each approved device has an allowance of its own, and all
  the others share one: wrong codes from elsewhere never keep the account's own
  people out.
* **Secrets** are sealed with MERIDIAN_DATA_KEY (app/crypto_store.py), bound to the
  account they belong to. Neither the secret nor a code is ever logged or audited.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import threading
import time

from app import crypto_store, late
from app.security import LoginThrottle

ISSUER = "Meridian Capital desk"
PENDING_TTL_MS = 15 * 60 * 1000
RECOVERY_COUNT = 10
RECOVERY_ROUNDS = 60_000
# No 0/O, 1/I/L: read off a sheet of paper.
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_RECOVERY_RE = re.compile(r"^[A-Z2-9]{4}-?[A-Z2-9]{4}$")

# Wrong codes per account: one allowance for each approved device, one for all the others together (_key()).
throttle = LoginThrottle(max_attempts=5, window_sec=900, lockout_sec=900, max_lockout_sec=3600)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS account_totp (
    account      TEXT PRIMARY KEY COLLATE NOCASE,
    secret       TEXT,
    pending      TEXT,
    pending_ms   INTEGER,
    enabled      INTEGER NOT NULL DEFAULT 0,
    enabled_ms   INTEGER,
    required     INTEGER NOT NULL DEFAULT 0,
    required_by  TEXT,
    required_ms  INTEGER,
    last_step    INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS account_recovery_codes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    account    TEXT NOT NULL COLLATE NOCASE,
    code_hash  TEXT NOT NULL,
    created_ms INTEGER NOT NULL,
    used_ms    INTEGER
);
CREATE INDEX IF NOT EXISTS idx_account_recovery ON account_recovery_codes(account);
"""

_ready: set[str] = set()
_lock = threading.Lock()


class TotpError(ValueError):
    """A request the account can fix; the message is shown."""


def _now_ms() -> int:
    return int(time.time() * 1000)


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


def _aad(account: str, kind: str) -> str:
    return f"account_totp:{account.strip().lower()}:{kind}"


def _row(db, account: str) -> dict | None:
    ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM account_totp WHERE account = ?", (account.strip(),)).fetchone()
    return dict(r) if r else None


def state(db, account: str) -> dict:
    """What the account and its page need to know. Never the secret."""
    row = _row(db, account) or {}
    enabled = bool(row.get("enabled"))
    return {
        "enabled": enabled,
        "required": bool(row.get("required")),
        "required_by": row.get("required_by"),
        "enabled_ms": row.get("enabled_ms"),
        "recovery_left": recovery_left(db, account) if enabled else 0,
    }


def restricted(db, account: str) -> bool:
    """Required by the owner and not enrolled yet: the session may only enrol."""
    row = _row(db, account)
    return bool(row and row["required"] and not row["enabled"])


def states(db) -> dict[str, dict]:
    """Lower-cased account -> {enabled, required}, for the accounts screen."""
    ensure(db)
    with db.conn() as c:
        return {r["account"].lower(): {"enabled": bool(r["enabled"]), "required": bool(r["required"])}
                for r in c.execute("SELECT account, enabled, required FROM account_totp")}


# ── codes ────────────────────────────────────────────────────────────────────
def _hotp(secret_b32: str, counter: int) -> str:
    key = base64.b32decode(secret_b32.upper() + "=" * (-len(secret_b32) % 8))
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    value = int.from_bytes(digest[off:off + 4], "big") & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def code_at(secret_b32: str, at: float | None = None) -> str:
    """The code an authenticator shows at ``at`` (tests; never sent anywhere)."""
    return _hotp(secret_b32, int((time.time() if at is None else at) // 30))


def _match_step(secret_b32: str, code: str, last_step: int, at: float | None = None) -> int | None:
    """The 30-second step a code matches (this one or either neighbour), if newer than ``last_step``."""
    code = re.sub(r"\s", "", code or "")
    if not re.fullmatch(r"\d{6}", code):
        return None
    step = int((time.time() if at is None else at) // 30)
    for s in (step - 1, step, step + 1):
        if s > last_step and hmac.compare_digest(_hotp(secret_b32, s), code):
            return s
    return None


def _uri(account: str, secret_b32: str) -> str:
    from urllib.parse import quote

    label = quote(f"{ISSUER}:{account}", safe="")
    return f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote(ISSUER, safe='')}&algorithm=SHA1&digits=6&period=30"


# ── enrolment ────────────────────────────────────────────────────────────────
def start(db, account: str) -> dict:
    """A new secret, kept as pending until a code from it is confirmed. Returns the
    ``otpauth://`` link and the secret in text form (for typing in by hand), once."""
    row = _row(db, account)
    if row and row["enabled"]:
        raise TotpError("an authenticator is already set up for this account — remove it first")
    secret_b32 = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    sealed = crypto_store.seal_text(secret_b32, _aad(account, "pending"))
    now = _now_ms()
    with db.conn() as c:
        c.execute("INSERT INTO account_totp(account, pending, pending_ms) VALUES(?,?,?) "
                  "ON CONFLICT(account) DO UPDATE SET pending = excluded.pending, pending_ms = excluded.pending_ms",
                  (account.strip(), sealed, now))
    return {"otpauth": _uri(account, secret_b32), "secret": secret_b32,
            "expires_in": PENDING_TTL_MS // 1000}


def confirm(db, account: str, code: str) -> list[str]:
    """The first code from the app: the authenticator is on. Returns the recovery codes (shown once)."""
    row = _row(db, account)
    if not row or not row["pending"] or _now_ms() - int(row["pending_ms"] or 0) > PENDING_TTL_MS:
        raise TotpError("start again: the set-up ran out or was never started")
    throttle.check(f"totp:{account.lower()}")
    secret_b32 = crypto_store.open_text(row["pending"], _aad(account, "pending"))
    step = _match_step(secret_b32, code, 0)
    if step is None:
        throttle.fail(f"totp:{account.lower()}")
        raise TotpError("that code is not right — check the time on your phone and try again")
    throttle.succeed(f"totp:{account.lower()}")
    with db.conn() as c:
        c.execute("UPDATE account_totp SET secret = ?, pending = NULL, pending_ms = NULL, enabled = 1, enabled_ms = ?, "
                  "last_step = ? WHERE account = ?",
                  (crypto_store.seal_text(secret_b32, _aad(account, "secret")), _now_ms(), step, account.strip()))
    return new_recovery_codes(db, account)


def remove(db, account: str) -> None:
    """The authenticator and its recovery codes go. ``required`` stays as the owner set it."""
    ensure(db)
    with db.tx() as c:
        c.execute("UPDATE account_totp SET secret = NULL, pending = NULL, pending_ms = NULL, enabled = 0, "
                  "enabled_ms = NULL, last_step = 0 WHERE account = ?", (account.strip(),))
        c.execute("DELETE FROM account_recovery_codes WHERE account = ?", (account.strip(),))


def set_required(db, account: str, required: bool, by: str) -> dict:
    ensure(db)
    with db.conn() as c:
        c.execute("INSERT INTO account_totp(account, required, required_by, required_ms) VALUES(?,?,?,?) "
                  "ON CONFLICT(account) DO UPDATE SET required = excluded.required, required_by = excluded.required_by, "
                  "required_ms = excluded.required_ms",
                  (account.strip(), 1 if required else 0, by if required else None, _now_ms() if required else None))
    return state(db, account)


def forget(c, account: str) -> None:
    """An account deleted: nothing of its authenticator is kept. Part of the caller's save (Database.tx)."""
    c.execute("DELETE FROM account_totp WHERE account = ?", (account.strip(),))
    c.execute("DELETE FROM account_recovery_codes WHERE account = ?", (account.strip(),))


# ── checking a code at sign-in ───────────────────────────────────────────────
def _key(account: str, device: str | None) -> str:
    return f"totp:{account.strip().lower()}:{device or 'elsewhere'}"


def check(db, account: str, code: str, device: str | None = None) -> str | None:
    """"totp" or "recovery" when the code is good (and spends it), None when it is not. ``device`` is the approved
    device it is typed on, None for any other. Raises the throttle's 429 while that is locked after wrong codes.
    Slow with a recovery code (up to ten hashes): not on the event loop."""
    key = _key(account, device)
    with throttle.attempt(key):
        return _check(db, account, code, key)


def _check(db, account: str, code: str, key: str) -> str | None:
    row = _row(db, account)
    if not row or not row["enabled"] or not row["secret"]:
        return None
    try:
        secret_b32 = crypto_store.open_text(row["secret"], _aad(account, "secret"))
    except crypto_store.Unreadable:
        secret_b32 = None
    step = _match_step(secret_b32, code, int(row["last_step"])) if secret_b32 else None
    if step is not None:
        if _spend(db, account, step):
            throttle.succeed(key)
            return "totp"
    elif is_recovery_code(code) and use_recovery_code(db, account, code):
        throttle.succeed(key)
        return "recovery"
    throttle.fail(key)
    return None


# The newest step each account has used, for while the database cannot take it (_spend()).
_spent: dict[tuple[str, str], int] = {}
_spent_lock = threading.Lock()


def _spend(db, account: str, step: int) -> bool:
    """Whether this code had not been used yet; it now has. Kept in memory as well: with the disk full the
    owner could not sign in to press Stop, and a code taken then must still open the desk only once."""
    key = (str(db.path), account.strip().lower())
    with _spent_lock:
        if _spent.get(key, -1) >= step:
            return False
        _spent[key] = step
    try:
        with late.trying(db), db.conn() as c:
            cur = c.execute("UPDATE account_totp SET last_step = ? WHERE account = ? AND last_step < ?",
                            (step, account.strip(), step))
        return cur.rowcount == 1
    except late.FAILED:
        return True


# ── recovery codes ───────────────────────────────────────────────────────────
def is_recovery_code(code: str) -> bool:
    return bool(_RECOVERY_RE.match(re.sub(r"\s", "", (code or "").upper())))


def _norm(code: str) -> str:
    return re.sub(r"[\s-]", "", (code or "").upper())


def _recovery_hash(account: str, code: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", f"{account.lower()}:{_norm(code)}".encode(), salt, RECOVERY_ROUNDS)
    return f"{base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def _recovery_ok(account: str, code: str, stored: str) -> bool:
    try:
        salt_b64, dk_b64 = stored.split("$")
        expected = _recovery_hash(account, code, base64.b64decode(salt_b64)).split("$")[1]
        return hmac.compare_digest(expected, dk_b64)
    except (ValueError, TypeError):
        return False


def new_recovery_codes(db, account: str) -> list[str]:
    """Ten one-time codes, each usable once in place of an authenticator code. A new set
    replaces the old one. Shown once; only salted PBKDF2 hashes are kept."""
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        codes.append(f"{raw[:4]}-{raw[4:]}")
    now = _now_ms()
    ensure(db)
    # Hashed first (a quarter of a second for the ten), so the old set is not gone before the new one is ready.
    rows = [(account.strip(), _recovery_hash(account, code), now) for code in codes]
    with db.tx() as c:
        c.execute("DELETE FROM account_recovery_codes WHERE account = ?", (account.strip(),))
        c.executemany("INSERT INTO account_recovery_codes(account, code_hash, created_ms) VALUES(?,?,?)", rows)
    return codes


def use_recovery_code(db, account: str, code: str) -> bool:
    ensure(db)
    with db.conn() as c:
        rows = c.execute("SELECT id, code_hash FROM account_recovery_codes WHERE account = ? AND used_ms IS NULL",
                         (account.strip(),)).fetchall()
    for r in rows:
        if _recovery_ok(account, code, r["code_hash"]):
            with db.conn() as c:
                cur = c.execute("UPDATE account_recovery_codes SET used_ms = ? WHERE id = ? AND used_ms IS NULL",
                                (_now_ms(), r["id"]))
            return cur.rowcount == 1
    return False


def recovery_left(db, account: str) -> int:
    ensure(db)
    with db.conn() as c:
        return c.execute("SELECT COUNT(*) FROM account_recovery_codes WHERE account = ? AND used_ms IS NULL",
                         (account.strip(),)).fetchone()[0]
