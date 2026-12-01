"""Investor sign-in: one-time invite codes, activation with a password and an authenticator, sessions.

* The owner issues an invite code for an investor (valid 72 hours, single use; a
  new code cancels the old). Only its SHA-256 is stored: the code is shown once.
* The investor activates with it: a username, a password of 12+ characters
  (PBKDF2, security.hash_password) and a TOTP authenticator, which is mandatory:
  the account exists only once a first code from the authenticator is confirmed.
* Sign-in is username + password + current TOTP code, with the operators' lockout
  (security.LoginThrottle) per address and per username. A TOTP code is accepted once.
* A session is a token with scope ``investor``. ``require_auth`` (the desk's
  dependency) accepts only scope ``dashboard``, so these tokens are refused on
  every route but /api/investor/*, and every investor route answers only for the
  investor the token names.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import re
import secrets
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import crypto_store
from app.fund import models
from app.security import LoginThrottle, decode_token, hash_password, issue_token, verify_password

INVITE_TTL_MS = 72 * 3600 * 1000
SESSION_TTL_SEC = 30 * 60
MIN_PASSWORD = 12
MAX_PASSWORD = 256
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
TOTP_ISSUER = "Meridian Capital"
SCOPE = "investor"

# Separate from the desk's limiter, with the same numbers: an investor's mistakes
# never lock the operators out, nor the reverse.
throttle = LoginThrottle()
_bearer = HTTPBearer(auto_error=False)


class InvestorAuthError(ValueError):
    pass


def _now_ms() -> int:
    return int(time.time() * 1000)


def _code_hash(code: str) -> str:
    norm = re.sub(r"[\s-]", "", (code or "").upper())
    return hashlib.sha256(f"meridian-invite-v1:{norm}".encode()).hexdigest()


def _totp_aad(investor_id: int) -> str:
    return f"fund_logins:{int(investor_id)}:totp"


def _invite_totp_aad(invite_id: int) -> str:
    return f"fund_invites:{int(invite_id)}:totp"


def new_code() -> str:
    raw = base64.b32encode(secrets.token_bytes(10)).decode().rstrip("=")   # 80 bits
    return "MC-" + "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def issue_invite(db, investor_id: int, by: str) -> dict:
    models.require_investor(db, investor_id)
    code = new_code()
    now = _now_ms()
    with db.conn() as c:
        c.execute("UPDATE fund_invites SET revoked = 1 WHERE investor_id = ? AND used_ms IS NULL", (investor_id,))
        c.execute("INSERT INTO fund_invites(investor_id, code_hash, created_ms, expires_ms, created_by) "
                  "VALUES(?,?,?,?,?)", (investor_id, _code_hash(code), now, now + INVITE_TTL_MS, by))
    return {"code": code, "expires": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime((now + INVITE_TTL_MS) / 1000))}


def _usable_invite(db, code: str) -> dict:
    models.ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_invites WHERE code_hash = ?", (_code_hash(code),)).fetchone()
    if r is None or r["revoked"] or r["used_ms"] is not None or r["expires_ms"] < _now_ms():
        # One answer for unknown, used, cancelled and expired: nothing to probe.
        raise InvestorAuthError("this invite code is not valid — ask for a new one")
    return dict(r)


def check_password(password: str) -> None:
    if len(password or "") < MIN_PASSWORD:
        raise InvestorAuthError(f"the password must be at least {MIN_PASSWORD} characters")
    if len(password) > MAX_PASSWORD:
        raise InvestorAuthError("the password is too long")


def clean_username(username: str) -> str:
    u = (username or "").strip().lower()
    if not USERNAME_RE.match(u):
        raise InvestorAuthError("the username is 3-32 letters, digits, '.', '_' or '-'")
    return u


def start_activation(db, code: str, username: str, password: str) -> tuple[dict, str]:
    """Checks the code, keeps the chosen username and password hash on the invite, and
    returns (invite, otpauth URI) for the authenticator. Nothing is active yet."""
    inv = _usable_invite(db, code)
    user = clean_username(username)
    check_password(password)
    with db.conn() as c:
        taken = c.execute("SELECT investor_id FROM fund_logins WHERE username = ?", (user,)).fetchone()
    if taken and taken["investor_id"] != inv["investor_id"]:
        raise InvestorAuthError("this username is taken — choose another")
    import pyotp

    secret = pyotp.random_base32()
    with db.conn() as c:
        c.execute("UPDATE fund_invites SET pending_username = ?, pending_hash = ?, pending_totp = ? WHERE id = ?",
                  (user, hash_password(password), crypto_store.seal_text(secret, _invite_totp_aad(inv["id"])),
                   inv["id"]))
    uri = pyotp.TOTP(secret).provisioning_uri(name=user, issuer_name=TOTP_ISSUER)
    return inv, uri


def _totp_step(secret: str, code: str, last_step: int, at: float | None = None) -> int | None:
    """The time step a code matches (this one or either neighbour), if it is newer than ``last_step``."""
    import pyotp

    code = re.sub(r"\s", "", code or "")
    if not re.fullmatch(r"\d{6}", code):
        return None
    t = pyotp.TOTP(secret)
    now = time.time() if at is None else at
    step = int(now // t.interval)
    for s in (step - 1, step, step + 1):
        if s > last_step and hmac.compare_digest(t.generate_otp(s), code):
            return s
    return None


def confirm_activation(db, code: str, totp: str) -> dict:
    """The first authenticator code: the account is created (or replaced) and the invite used."""
    inv = _usable_invite(db, code)
    if not inv.get("pending_totp") or not inv.get("pending_username"):
        raise InvestorAuthError("choose a username and password first")
    secret = crypto_store.open_text(inv["pending_totp"], _invite_totp_aad(inv["id"]))
    step = _totp_step(secret, totp, 0)
    if step is None:
        raise InvestorAuthError("that authenticator code is not right — check the time on your phone and try again")
    iid = inv["investor_id"]
    now = _now_ms()
    with db.conn() as c:
        taken = c.execute("SELECT investor_id FROM fund_logins WHERE username = ?",
                          (inv["pending_username"],)).fetchone()
        if taken and taken["investor_id"] != iid:
            raise InvestorAuthError("this username is taken — start again with another")
        c.execute("DELETE FROM fund_logins WHERE investor_id = ?", (iid,))
        c.execute("INSERT INTO fund_logins(investor_id, username, password_hash, totp_secret, session_id, last_step, "
                  "created_ms) VALUES(?,?,?,?,?,?,?)",
                  (iid, inv["pending_username"], inv["pending_hash"],
                   crypto_store.seal_text(secret, _totp_aad(iid)), secrets.token_hex(12), step, now))
        cur = c.execute("UPDATE fund_invites SET used_ms = ?, pending_hash = NULL, pending_totp = NULL "
                        "WHERE id = ? AND used_ms IS NULL", (now, inv["id"]))
        if cur.rowcount != 1:
            raise InvestorAuthError("this invite code is not valid — ask for a new one")
    return {"investor_id": iid, "username": inv["pending_username"]}


def login_row(db, username: str) -> dict | None:
    models.ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_logins WHERE username = ?", ((username or "").strip().lower(),)).fetchone()
    return dict(r) if r else None


async def authenticate(db, username: str, password: str, totp: str) -> dict:
    """The login row for a right username + password + fresh TOTP code, else InvestorAuthError.
    An unknown or disabled name costs the same work and gets the same answer."""
    from app import operators

    row = login_row(db, username)
    usable = row is not None and not row["disabled"]
    stored = row["password_hash"] if usable else operators.dummy_hash()
    ok = await asyncio.to_thread(verify_password, password or "", stored) and usable
    step = None
    if ok:
        try:
            secret = crypto_store.open_text(row["totp_secret"], _totp_aad(row["investor_id"]))
        except crypto_store.Unreadable:
            secret = None
        step = _totp_step(secret, totp, int(row["last_step"])) if secret else None
    if not ok or step is None:
        raise InvestorAuthError("invalid username, password or authenticator code")
    with db.conn() as c:
        c.execute("UPDATE fund_logins SET last_step = ?, last_login_ms = ? WHERE investor_id = ?",
                  (step, _now_ms(), row["investor_id"]))
    return row


def session_token(row: dict) -> str:
    return issue_token(f"investor:{row['investor_id']}", SESSION_TTL_SEC, scope=SCOPE,
                       extra={"inv": int(row["investor_id"]), "isid": row["session_id"]})


def end_sessions(db, investor_id: int) -> None:
    with db.conn() as c:
        c.execute("UPDATE fund_logins SET session_id = ? WHERE investor_id = ?", (secrets.token_hex(12), investor_id))


def revoke_login(db, investor_id: int) -> bool:
    models.ensure(db)
    with db.conn() as c:
        c.execute("UPDATE fund_invites SET revoked = 1 WHERE investor_id = ? AND used_ms IS NULL", (investor_id,))
        return c.execute("DELETE FROM fund_logins WHERE investor_id = ?", (investor_id,)).rowcount > 0


def login_status(db, investor_id: int) -> dict:
    models.ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT username, created_ms, last_login_ms, disabled FROM fund_logins WHERE investor_id = ?",
                      (investor_id,)).fetchone()
        inv = c.execute("SELECT expires_ms FROM fund_invites WHERE investor_id = ? AND used_ms IS NULL AND revoked = 0 "
                        "AND expires_ms > ? ORDER BY id DESC LIMIT 1", (investor_id, _now_ms())).fetchone()
    return {"active": bool(r and not r["disabled"]), "username": r["username"] if r else None,
            "last_login_ms": r["last_login_ms"] if r else None,
            "invite_pending_until_ms": inv["expires_ms"] if inv else None}


# ── the dependency every investor route uses ─────────────────────────────────
@dataclass
class InvestorPrincipal:
    investor_id: int
    username: str
    jti: str | None


def _unauthorised(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail,
                         headers={"WWW-Authenticate": "Bearer"})


async def require_investor(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> InvestorPrincipal:
    if creds is None or not creds.credentials:
        raise _unauthorised("missing bearer token")
    try:
        payload = decode_token(creds.credentials)
    except ValueError as e:
        raise _unauthorised(str(e))
    if payload.get("scope") != SCOPE or not isinstance(payload.get("inv"), int):
        raise _unauthorised("token is not valid for this endpoint")
    from app.deps import ctx

    try:
        db = ctx().db
    except RuntimeError:
        raise _unauthorised("the control plane is starting — try again")
    models.ensure(db)
    with db.conn() as c:
        r = c.execute("SELECT username, session_id, disabled FROM fund_logins WHERE investor_id = ?",
                      (payload["inv"],)).fetchone()
    if r is None or r["disabled"] or not hmac.compare_digest(str(r["session_id"]), str(payload.get("isid") or "")):
        raise _unauthorised("signed out — sign in again")
    if models.investor_row(db, payload["inv"]) is None:
        raise _unauthorised("signed out — sign in again")
    return InvestorPrincipal(investor_id=int(payload["inv"]), username=r["username"],
                             jti=str(payload.get("jti")) if payload.get("jti") else None)

