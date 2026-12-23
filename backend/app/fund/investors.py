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
import hashlib
import hmac
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app import crypto_store
from app.fund import models
from app.security import (
    MAX_SESSION_SEC,
    LoginThrottle,
    _away_problem,
    decode_token,
    hash_password,
    issue_token,
    verify_password,
)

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
log = logging.getLogger("meridian.investors")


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


# No 0/O, 1/I/L: nothing a partner can misread off a screen or a phone call.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _random_chars(n: int) -> str:
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(n))


def new_code() -> str:
    raw = _random_chars(16)                         # 31^16: 79 bits
    return "MC-" + "-".join(raw[i:i + 4] for i in range(0, 16, 4))


def issue_invite(db, investor_id: int, by: str) -> dict:
    models.require_investor(db, investor_id)
    code = new_code()
    now = _now_ms()
    with db.tx() as c:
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


def _spend_step(db, investor_id: int, step: int) -> bool:
    """Uses an authenticator code up: True for the one request that gets to. Decided by the database in one
    statement, not from the row read before the password was checked, as in app/totp.py."""
    with db.conn() as c:
        return c.execute("UPDATE fund_logins SET last_step = ? WHERE investor_id = ? AND last_step < ?",
                         (step, investor_id, step)).rowcount == 1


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
    with db.tx() as c:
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
    signed_in = False
    if ok:
        try:
            secret = crypto_store.open_text(row["totp_secret"], _totp_aad(row["investor_id"]))
        except crypto_store.Unreadable:
            secret = None
        step = _totp_step(secret, totp, int(row["last_step"])) if secret else None
        if step is not None:
            signed_in = _spend_step(db, row["investor_id"], step)
        elif is_recovery_code(totp) and use_recovery_code(db, row["investor_id"], totp):
            row = {**row, "via_recovery": True}
            signed_in = True
    if not signed_in:
        raise InvestorAuthError("invalid username, password or authenticator code")
    inv = models.investor_row(db, row["investor_id"])
    if inv is None or inv.get("deleted_at"):
        raise InvestorAuthError("invalid username, password or authenticator code")
    with db.conn() as c:
        c.execute("UPDATE fund_logins SET last_login_ms = ? WHERE investor_id = ?", (_now_ms(), row["investor_id"]))
    return row


async def check_credentials(db, investor_id: int, password: str, totp: str) -> None:
    """The signed-in partner proves it again (password and a fresh authenticator code)."""
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_logins WHERE investor_id = ?", (investor_id,)).fetchone()
    if r is None:
        raise InvestorAuthError("signed out — sign in again")
    row = dict(r)
    if not await asyncio.to_thread(verify_password, password or "", row["password_hash"]):
        raise InvestorAuthError("the current password or authenticator code is not right")
    secret = crypto_store.open_text(row["totp_secret"], _totp_aad(investor_id))
    step = _totp_step(secret, totp, int(row["last_step"]))
    if step is None or not _spend_step(db, investor_id, step):
        raise InvestorAuthError("the current password or authenticator code is not right")


def change_password(db, investor_id: int, new_password: str) -> None:
    """A new password; every session ends (this one too), so the partner signs in again with it."""
    check_password(new_password)
    with db.conn() as c:
        c.execute("UPDATE fund_logins SET password_hash = ?, password_changed_ms = ?, session_id = ? "
                  "WHERE investor_id = ?", (hash_password(new_password), _now_ms(), secrets.token_hex(12), investor_id))


# ── recovery codes ───────────────────────────────────────────────────────────
RECOVERY_COUNT = 10
_RECOVERY_RE = re.compile(r"^[A-Z2-9]{4}-?[A-Z2-9]{4}$")


def _recovery_hash(investor_id: int, code: str) -> str:
    norm = re.sub(r"[\s-]", "", (code or "").upper())
    return hashlib.sha256(f"meridian-recovery-v1:{int(investor_id)}:{norm}".encode()).hexdigest()


def is_recovery_code(code: str) -> bool:
    return bool(_RECOVERY_RE.match(re.sub(r"\s", "", (code or "").upper())))


def new_recovery_codes(db, investor_id: int) -> list[str]:
    """Ten one-time codes, each usable once in place of an authenticator code. Shown once; only
    their hashes are kept. A new set replaces the old one."""
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = _random_chars(8)
        codes.append(f"{raw[:4]}-{raw[4:]}")
    now = _now_ms()
    with db.tx() as c:
        c.execute("DELETE FROM fund_recovery_codes WHERE investor_id = ?", (investor_id,))
        for code in codes:
            c.execute("INSERT INTO fund_recovery_codes(investor_id, code_hash, created_ms) VALUES(?,?,?)",
                      (investor_id, _recovery_hash(investor_id, code), now))
    return codes


def use_recovery_code(db, investor_id: int, code: str) -> bool:
    with db.conn() as c:
        cur = c.execute("UPDATE fund_recovery_codes SET used_ms = ? WHERE investor_id = ? AND code_hash = ? "
                        "AND used_ms IS NULL", (_now_ms(), investor_id, _recovery_hash(investor_id, code)))
        return cur.rowcount == 1


def recovery_left(db, investor_id: int) -> int:
    with db.conn() as c:
        return c.execute("SELECT COUNT(*) n FROM fund_recovery_codes WHERE investor_id = ? AND used_ms IS NULL",
                         (investor_id,)).fetchone()["n"]


# ── sign-in history and alerts ───────────────────────────────────────────────
def agent_label(agent: str) -> str:
    """A coarse device name ("Safari on iPhone") from a User-Agent: enough to spot a stranger."""
    a = agent or ""
    browser = next((b for b in ("Edg", "OPR", "Firefox", "Chrome", "Safari") if b in a), "Browser")
    browser = {"Edg": "Edge", "OPR": "Opera"}.get(browser, browser)
    os_ = next((o for k, o in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Mac OS", "Mac"),
                                ("Windows", "Windows"), ("Linux", "Linux")) if k in a), "unknown device")
    return f"{browser} on {os_}"


def record_login_event(db, investor_id: int, kind: str, ok: bool, ip: str, agent: str) -> bool:
    """Writes the event; returns whether a successful sign-in came from a device not seen before."""
    label = agent_label(agent)
    with db.conn() as c:
        seen = c.execute("SELECT 1 FROM fund_login_events WHERE investor_id = ? AND ok = 1 AND agent = ? LIMIT 1",
                         (investor_id, label)).fetchone()
        first = c.execute("SELECT 1 FROM fund_login_events WHERE investor_id = ? AND ok = 1 LIMIT 1",
                          (investor_id,)).fetchone()
        new_device = bool(ok and not seen and first)
        c.execute("INSERT INTO fund_login_events(investor_id, ts_ms, kind, ok, ip, agent, new_device) "
                  "VALUES(?,?,?,?,?,?,?)", (investor_id, _now_ms(), kind, int(bool(ok)), (ip or "")[:64], label,
                                            int(new_device)))
        c.execute("DELETE FROM fund_login_events WHERE investor_id = ? AND id NOT IN (SELECT id FROM "
                  "fund_login_events WHERE investor_id = ? ORDER BY id DESC LIMIT 200)", (investor_id, investor_id))
    return new_device


def login_history(db, investor_id: int, limit: int = 30) -> list[dict]:
    with db.conn() as c:
        rows = c.execute("SELECT ts_ms, kind, ok, ip, agent, new_device FROM fund_login_events WHERE investor_id = ? "
                         "ORDER BY id DESC LIMIT ?", (investor_id, limit)).fetchall()
    return [{"ts_ms": r["ts_ms"], "kind": r["kind"], "ok": bool(r["ok"]), "ip": r["ip"], "device": r["agent"],
             "new_device": bool(r["new_device"])} for r in rows]


def alert_owner(title: str, text: str) -> None:
    """The owner's Telegram / push channel (app/notify.py). Never names the partner or their contact.

    On a thread of its own: a channel that is slow to answer held up every request of the desk for as long, and the
    answer to a partner's request came later when an alert went with it, which told what it must not."""
    from app import notify

    def run() -> None:
        try:
            notify.send(title, text, kind="investor_security", level="warn")
        except Exception:  # an alert that cannot go out never breaks a sign-in
            log.exception("investor alert failed")

    threading.Thread(target=run, name="investor-alert", daemon=True).start()


# ── authenticator reset: asked for by the partner, approved by the owner ─────
def request_reset(db, investor_id: int) -> tuple[dict, bool]:
    """The request that is open for this partner, and whether it is new: the owner hears of each one once."""
    with db.conn() as c:
        open_ = c.execute("SELECT * FROM fund_security_requests WHERE investor_id = ? AND kind = 'totp_reset' "
                          "AND status = 'pending'", (investor_id,)).fetchone()
        if open_:
            return dict(open_), False
        cur = c.execute("INSERT INTO fund_security_requests(investor_id, kind, created_ms) VALUES(?,?,?)",
                        (investor_id, "totp_reset", _now_ms()))
        rid = int(cur.lastrowid)
        return dict(c.execute("SELECT * FROM fund_security_requests WHERE id = ?", (rid,)).fetchone()), True


def security_requests(db, investor_id: int | None = None, pending_only: bool = False) -> list[dict]:
    models.ensure(db)
    where, args = [], []
    if investor_id is not None:
        where.append("investor_id = ?")
        args.append(investor_id)
    if pending_only:
        where.append("status = 'pending'")
    sql = "SELECT * FROM fund_security_requests" + (" WHERE " + " AND ".join(where) if where else "") + \
        " ORDER BY id DESC"
    with db.conn() as c:
        return [dict(r) for r in c.execute(sql, args)]


def decide_reset(db, request_id: int, approve: bool, by: str) -> tuple[dict, dict | None]:
    """Approving issues a one-time re-enrolment code (an invite, 72 h) the owner hands to the partner,
    who sets a new password and authenticator with it. Declining closes the request."""
    with db.conn() as c:
        r = c.execute("SELECT * FROM fund_security_requests WHERE id = ?", (request_id,)).fetchone()
    if r is None:
        raise LookupError("no such request")
    if r["status"] != "pending":
        raise models.FundError("this request is already decided")
    invite = issue_invite(db, r["investor_id"], by) if approve else None
    with db.conn() as c:
        c.execute("UPDATE fund_security_requests SET status = ?, decided_by = ?, decided_ms = ? WHERE id = ?",
                  ("approved" if approve else "declined", by, _now_ms(), request_id))
    return dict(r), invite


def session_token(row: dict, auth_time: int | None = None) -> tuple[str, int]:
    """A token and its lifetime. Every session ends 30 minutes after the password was entered
    (security.MAX_SESSION_SEC): a renewal keeps the original sign-in time, so it never extends that."""
    now = int(time.time())
    at = int(auth_time) if auth_time is not None else now
    ttl = max(1, min(SESSION_TTL_SEC, at + MAX_SESSION_SEC - now))
    return issue_token(f"investor:{row['investor_id']}", ttl, scope=SCOPE, auth_time=at,
                       extra={"inv": int(row["investor_id"]), "isid": row["session_id"]}), ttl


def end_sessions(db, investor_id: int) -> None:
    with db.conn() as c:
        c.execute("UPDATE fund_logins SET session_id = ? WHERE investor_id = ?", (secrets.token_hex(12), investor_id))


def revoke_login(db, investor_id: int) -> bool:
    models.ensure(db)
    with db.tx() as c:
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
    auth_time: int | None = None


def _unauthorised(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail,
                         headers={"WWW-Authenticate": "Bearer"})


async def require_investor(request: Request,
                           creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> InvestorPrincipal:
    if creds is None or not creds.credentials:
        raise _unauthorised("missing bearer token")
    try:
        payload = decode_token(creds.credentials)
    except ValueError as e:
        raise _unauthorised(str(e))
    if payload.get("scope") != SCOPE or not isinstance(payload.get("inv"), int):
        raise _unauthorised("token is not valid for this endpoint")
    request.state.principal_kind = "investor"     # the kind of caller for the access log, never who
    # One policy for both portals: 30 minutes from the password, 5 minutes idle.
    problem = _away_problem(payload)
    if problem:
        raise _unauthorised(problem)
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
    inv = models.investor_row(db, payload["inv"])
    if inv is None or inv.get("deleted_at"):
        raise _unauthorised("signed out — sign in again")
    at = payload.get("at", payload.get("iat"))
    return InvestorPrincipal(investor_id=int(payload["inv"]), username=r["username"],
                             jti=str(payload.get("jti")) if payload.get("jti") else None,
                             auth_time=int(at) if at is not None else None)

