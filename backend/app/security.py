"""Authentication: PBKDF2 password verification, JWTs, and short-lived WS tickets.

The owner's PIN hash lives in the environment; operators the owner creates live
in their own table (app/operators.py). One signing key, bearer tokens on top,
each naming its account (``sub``) and role.
WebSocket connections cannot carry an Authorization header from the browser, so
they present a ticket, good once and for a minute, minted over authenticated HTTP instead of putting
a long-lived token in a URL that lands in proxy logs.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.config import settings

PBKDF2_ROUNDS = 320_000
_bearer = HTTPBearer(auto_error=False)


# ── password hashing ─────────────────────────────────────────────────────────
def hash_password(password: str, rounds: int = PBKDF2_ROUNDS) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return f"pbkdf2_sha256${rounds}${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds_s, salt_b64, dk_b64 = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), base64.b64decode(salt_b64), int(rounds_s)
        )
        return hmac.compare_digest(dk, base64.b64decode(dk_b64))
    except (ValueError, TypeError):
        return False


# ── minimal JWT (HS256) ──────────────────────────────────────────────────────
def _b64u(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64u_dec(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


# The owner's rule: every session ends 30 minutes after the password or passkey,
# whatever the token or the server's settings say, and a session nobody has used
# for 5 minutes (laptop asleep, phone locked, app closed or killed) is over too.
MAX_SESSION_SEC = 30 * 60
IDLE_SEC = 5 * 60
_last_seen: dict[str, float] = {}
_last_seen_lock = threading.Lock()


def _away_problem(payload: dict, now: float | None = None) -> str | None:
    """Why a dashboard session must end now (too old, or idle too long), or None."""
    now = time.time() if now is None else now
    at = payload.get("at", payload.get("iat"))
    if at is not None and now - float(at) > MAX_SESSION_SEC:
        return "signed out after 30 minutes — sign in again"
    key = str(payload.get("jti") or f"{payload.get('dev')}:{at}:{payload.get('sub')}")
    with _last_seen_lock:
        last = _last_seen.get(key)
        if last is not None and now - last > IDLE_SEC:
            _last_seen.pop(key, None)
            return "signed out after 5 minutes away — sign in again"
        _last_seen[key] = now
        if len(_last_seen) > 5000:
            for k in [k for k, v in _last_seen.items() if now - v > IDLE_SEC]:
                _last_seen.pop(k, None)
    return None


def issue_token(subject: str, ttl_seconds: int, scope: str = "dashboard", auth_time: int | None = None,
                device: str | None = None, extra: dict | None = None) -> str:
    """A signed token. ``device`` ties a dashboard session to an approved device
    (app/devices.py): revoking the device, or signing it out, ends the session."""
    now_f = time.time()
    now = int(now_f)
    claims = {"sub": subject, "scope": scope, "iat": now, "iatms": int(now_f * 1000), "exp": now + ttl_seconds,
              "at": int(auth_time if auth_time is not None else now), "jti": secrets.token_hex(8)}
    if device:
        claims["dev"] = device
    if extra:
        claims.update({k: v for k, v in extra.items() if k not in claims})
    header = _b64u(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64u(json.dumps(claims, separators=(",", ":")).encode())
    signing_input = f"{header}.{payload}".encode()
    sig = hmac.new(settings.jwt_secret.encode(), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64u(sig)}"


def decode_token(token: str) -> dict:
    try:
        header_b64, payload_b64, sig_b64 = token.split(".")
    except ValueError:
        raise ValueError("malformed token")
    if len(token) > 4096:
        raise ValueError("malformed token")
    expected = hmac.new(
        settings.jwt_secret.encode(), f"{header_b64}.{payload_b64}".encode(), hashlib.sha256
    ).digest()
    try:
        presented = _b64u_dec(sig_b64)
    except (ValueError, TypeError):
        raise ValueError("malformed token")
    if not hmac.compare_digest(expected, presented):
        raise ValueError("bad signature")
    try:
        payload = json.loads(_b64u_dec(payload_b64))
    except (ValueError, TypeError):
        raise ValueError("malformed token")
    if not isinstance(payload, dict):
        raise ValueError("malformed token")
    if int(payload.get("exp", 0)) < int(time.time()):
        raise ValueError("token expired")
    return payload


@dataclass
class Principal:
    subject: str
    scope: str
    # When the operator last proved who they are (password or passkey), epoch seconds.
    auth_time: int | None = None
    # The approved device the session is tied to (app/devices.py); None for a
    # session from before approval was required.
    device: str | None = None
    # When this session's token was issued, epoch milliseconds, and when it expires.
    issued_ms: int | None = None
    expires: int | None = None
    # "owner" (the PIN account; every token from before named operators) or
    # "operator" (an account the owner created, app/operators.py).
    role: str = "owner"
    # An operator's account session id: a reset password draws a new one.
    op_session: str | None = None
    # This token's own id (for a WebSocket ticket, its session's).
    jti: str | None = None
    # The account's desk role (app/rbac.py), read from the database on every call so a
    # change takes effect at once. The owner's is always "owner".
    desk_role: str | None = None
    # The owner requires an authenticator for this account and it has none yet: the
    # session may only enrol one (and sign out) until it does.
    restricted: bool = False

    def __post_init__(self) -> None:
        # Not given (a WebSocket ticket, a test): the owner's is "owner"; any other account's
        # is what an operator could always do (Trader), never more.
        if self.desk_role is None:
            self.desk_role = "owner" if self.role == "owner" else "trader"

    @property
    def is_owner(self) -> bool:
        """The PIN account itself (its PIN, its passkeys). For what an account may DO, ask
        ``has_owner_powers``: a Founder holds every owner power too (app/rbac.py)."""
        return self.role == "owner"

    @property
    def has_owner_powers(self) -> bool:
        from app import rbac

        return self.role == "owner" or (self.desk_role in rbac.FULL_POWER and not self.restricted)


def _unauthorised(detail: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def require_auth(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> Principal:
    """A live desk session, whose desk role allows this route (app/rbac.py)."""
    if creds is None or not creds.credentials:
        raise _unauthorised("missing bearer token")
    try:
        payload = decode_token(creds.credentials)
    except ValueError as e:
        raise _unauthorised(str(e))
    if payload.get("scope") != "dashboard":
        raise _unauthorised("token is not valid for this endpoint")
    problem = _session_problem(payload)
    desk_role, restricted = "owner", False
    if not problem:
        problem, desk_role, restricted = _operator_state(payload)
    problem = problem or _away_problem(payload)
    if problem:
        raise _unauthorised(problem)
    at = payload.get("at", payload.get("iat"))
    from app import devices, rbac

    # The kind of caller (never who) for the access log (app/telemetry.py).
    request.state.principal_kind = str(payload.get("role") or "owner")[:20]
    principal = Principal(subject=str(payload.get("sub", "?")), scope=str(payload.get("scope")),
                          auth_time=int(at) if at is not None else None,
                          device=str(payload["dev"]) if payload.get("dev") else None,
                          issued_ms=devices.issued_ms(payload), expires=int(payload.get("exp", 0)),
                          jti=str(payload["jti"]) if payload.get("jti") else None,
                          desk_role=desk_role, restricted=restricted,
                          **_role_fields(payload))
    rbac.enforce(principal, request)
    csrf_check(request, payload)
    return principal


def _role_fields(payload: dict) -> dict:
    role = str(payload.get("role") or "owner")
    return {"role": role, "op_session": str(payload["osid"]) if payload.get("osid") else None}


def _operator_problem(payload: dict, db=None) -> str | None:
    """An operator's account disabled, deleted or its password reset: one indexed
    lookup. The owner's tokens are checked against the last PIN change instead."""
    return _operator_state(payload, db)[0]


def _operator_state(payload: dict, db=None) -> tuple[str | None, str, bool]:
    """(why the session is dead or None, the account's desk role, restricted to enrolling an authenticator).
    ``db`` for a process without the API's context (the live feed, app/feed_main.py)."""
    from app import operators
    from app.deps import ctx

    if db is None:
        try:
            db = ctx().db
        except RuntimeError:
            return "the control plane is starting — try again", "owner", False
    return operators.session_state(db, payload)


def role_claims(principal: Principal) -> dict:
    """The claims a renewed token or a WebSocket ticket carries over from its session."""
    out = {"role": principal.role}
    if principal.op_session:
        out["osid"] = principal.op_session
    return out


def _session_problem(payload: dict, db=None) -> str | None:
    """A signed, unexpired token can still be dead: its device revoked or signed
    out, or every session ended. The database says which."""
    from app import devices
    from app.deps import ctx

    if db is None:
        try:
            db = ctx().db
        except RuntimeError:
            return "the control plane is starting — try again"
    return devices.session_problem(db, payload)


# The tickets this process has let in and when each runs out: a ticket is a URL parameter, so one read
# from a proxy's log or a browser's history must not open a second feed in the minute it is good for.
_spent_tickets: dict[str, float] = {}
_spent_lock = threading.Lock()


def _spend_ticket(payload: dict) -> bool:
    """True for the first connection a ticket makes here. The feed process and the API's own copy of the
    feed each remember their own; the dashboard asks for a new ticket for every connection."""
    now, jti = time.time(), str(payload.get("jti") or "")
    with _spent_lock:
        for k in [k for k, exp in _spent_tickets.items() if exp < now]:
            del _spent_tickets[k]
        if not jti or jti in _spent_tickets:
            return False
        _spent_tickets[jti] = float(payload.get("exp") or now)
        return True


def authenticate_ws_ticket(ticket: str, db=None) -> Principal:
    """``db``: the live-feed process has no API context and passes its own (app/feed_main.py)."""
    payload = decode_token(ticket)
    if payload.get("scope") != "ws":
        raise ValueError("not a websocket ticket")
    problem = _session_problem(payload, db) or _operator_problem(payload, db)
    if problem:
        raise ValueError(problem)
    if not _spend_ticket(payload):
        raise ValueError("this ticket has been used")
    from app import devices

    return Principal(subject=str(payload.get("sub", "?")), scope="ws",
                     device=str(payload["dev"]) if payload.get("dev") else None,
                     issued_ms=devices.issued_ms(payload),
                     expires=int(payload.get("pexp") or payload.get("exp", 0)),
                     **_role_fields(payload))


def ws_ticket_claims(principal: Principal) -> dict:
    """What a WebSocket ticket carries from the session it was minted from, so a
    socket can be closed when that session ends (revoked, signed out, expired)."""
    out = {"piat": principal.issued_ms, "pexp": principal.expires, **role_claims(principal)}
    if principal.jti:
        out["pjti"] = principal.jti
    return out


async def require_owner(principal: Principal = Depends(require_auth)) -> Principal:
    """Owner-only routes: managing operator accounts, the algorithms' code, real money."""
    if not principal.has_owner_powers:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="owner only")
    return principal


def can_read_raw_logs(principal: Principal | None) -> bool:
    """Whether this account may read journal lines as stored, without the API's redaction pass.

    The one place the rule lives: the journal API (``raw=1``) and the full log downloads ask it. The owner
    and the Admin role (app/rbac.py, permission ``logs.raw``)."""
    from app import rbac

    return principal is not None and rbac.can(principal, "logs.raw")


async def require_raw_logs(principal: Principal = Depends(require_auth)) -> Principal:
    """Routes that serve the journal unredacted (the full log downloads)."""
    if not can_read_raw_logs(principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="owner only")
    return principal


# ── step-up: the password again, recently ────────────────────────────────────
# Viewing code, replacing it, and the real-money and risk changes ask for the
# password within this long: a session left open on a phone is not enough.
STEP_UP_SEC = 300
STEP_UP_DETAIL = "verify password"
_verified: dict[str, float] = {}


def _step_up_key(principal: Principal) -> str:
    """One record per device (or, for a session without one, per session)."""
    where = f"dev:{principal.device}" if principal.device else f"sess:{principal.jti or principal.issued_ms}"
    return f"{principal.role}:{principal.subject}:{where}"


def record_verification(principal: Principal, now: float | None = None) -> None:
    """The password was just re-entered on this device (POST /api/auth/verify)."""
    t = time.time() if now is None else now
    for k in [k for k, v in _verified.items() if t - v > STEP_UP_SEC]:
        _verified.pop(k, None)
    _verified[_step_up_key(principal)] = t


def forget_verifications() -> None:
    _verified.clear()


def recently_verified(principal: Principal, now: float | None = None) -> bool:
    t = time.time() if now is None else now
    if principal.auth_time is not None and 0 <= t - principal.auth_time <= STEP_UP_SEC:
        return True
    at = _verified.get(_step_up_key(principal))
    return at is not None and 0 <= t - at <= STEP_UP_SEC


def step_up(principal: Principal) -> None:
    """403 (never 401: the relay would end the session) until the password is re-entered."""
    if not recently_verified(principal):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=STEP_UP_DETAIL)


async def require_owner_step_up(principal: Principal = Depends(require_owner)) -> Principal:
    """The owner, who has entered the password within the last five minutes."""
    step_up(principal)
    return principal


# How long a relay token is good for, either side of now. The two clocks (Vercel's
# and this VM's) are both NTP-synced; a token copied out of a log is useless after this.
RELAY_WINDOW_SEC = 300


def relay_token(secret: str, now: float | None = None) -> str:
    """What the dashboard's relay presents: proof it holds the shared secret, good
    for a few minutes. The secret itself never travels, so nothing in a proxy log
    or a captured request can be replayed later."""
    ts = str(int(time.time() if now is None else now))
    sig = hmac.new(secret.encode(), f"meridian-relay-v1:{ts}".encode(), hashlib.sha256).digest()
    return f"v1.{ts}.{_b64u(sig)}"


def relay_ok(request: Request) -> bool:
    """The request came through the dashboard's relay: it presents a current token
    signed with the secret shared between Vercel and this VM. False when no secret
    is configured."""
    secret = settings.relay_secret
    presented = request.headers.get("x-meridian-relay", "")
    if not secret or not presented or len(presented) > 200:
        return False
    parts = presented.split(".")
    # isascii first: "²" is a digit to isdigit() and an error to int(), and a header may carry it.
    if len(parts) != 3 or parts[0] != "v1" or not (parts[1].isascii() and parts[1].isdigit()):
        return False
    ts = int(parts[1])
    if abs(time.time() - ts) > RELAY_WINDOW_SEC:
        return False
    return hmac.compare_digest(presented.encode(), relay_token(secret, ts).encode())


# ── CSRF: a request token bound to the session, beyond the same-origin check ──
# The browser's cookie reaches only the dashboard's relay (/api/proxy), never this API,
# so the relay is where a forged cross-site request has to be stopped. Both sides derive
# the same token from the secret they already share and the session's subject, device and
# sign-in time (stable across renewals): the relay hands it to the page in a readable
# cookie, the page sends it back in X-Meridian-CSRF on every change, the relay compares
# and forwards it, and this API checks it again. Nothing new is stored on either side.
CSRF_HEADER = "x-meridian-csrf"
_UNSAFE = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CSRF_DETAIL = "refused: this page's request token is missing or out of date — reload the page"


def csrf_token(secret: str, payload: dict) -> str:
    sub = str(payload.get("sub") or "")
    dev = str(payload.get("dev") or "")
    at = str(payload.get("at", payload.get("iat", "")))
    sig = hmac.new(secret.encode(), f"meridian-csrf-v1:{sub}:{dev}:{at}".encode(), hashlib.sha256).digest()
    return f"v1.{_b64u(sig)}"


def csrf_check(request: Request, payload: dict) -> None:
    """403 when a change carries a request token that is not this session's. A change
    with none passes unless MERIDIAN_CSRF_REQUIRED is set: the relay enforces presence
    (frontend/app/api/proxy), and this keeps a dashboard deployed a little behind the API
    working. Reads never need one."""
    if request.method not in _UNSAFE or not settings.relay_secret:
        return
    presented = request.headers.get(CSRF_HEADER, "")
    if not presented:
        if settings.csrf_required:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=CSRF_DETAIL)
        return
    expected = csrf_token(settings.relay_secret, payload)
    if len(presented) > 200 or not hmac.compare_digest(presented.encode(), expected.encode()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=CSRF_DETAIL)


def _relayed(request: Request, header: str, limit: int) -> str:
    value = request.headers.get(header, "").strip()
    return value[:limit] if value and relay_ok(request) else ""


def client_agent(request: Request) -> str:
    """The visitor's browser as the relay saw it (its User-Agent), believed only from the relay."""
    return _relayed(request, "x-meridian-client-ua", 300)


def client_geo(request: Request) -> str:
    """An approximate place ("Mumbai, MH, IN") from the hosting platform's own request
    headers, forwarded by the relay; empty when there is none. No third party is asked."""
    from urllib.parse import unquote

    raw = unquote(_relayed(request, "x-meridian-client-geo", 200))
    return "".join(ch for ch in raw if ch.isprintable())[:80]


def client_ip(request: Request) -> str:
    """The address a request should be throttled and audited under.

    Every dashboard sign-in arrives from Vercel's servers, and Caddy sets
    X-Forwarded-For to the peer it saw — Vercel, not the person. Keyed on that,
    the login lockout is shared by everyone, and any bot's five wrong guesses
    lock the operator out. The relay therefore forwards the real client address,
    and it is believed only alongside the shared relay secret: a script calling
    this API directly cannot mint its own address to dodge the lockout.
    """
    forwarded = request.headers.get("x-meridian-client-ip", "").strip()
    if forwarded and relay_ok(request):
        return forwarded[:64]

    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "?"


# ── brute-force throttle on the single login route ───────────────────────────
class LoginThrottle:
    """Rate limit on the single login route.

    The operator credential is a short numeric PIN, so the whole keyspace is
    small enough to walk. These numbers are what make that impractical: five
    tries, then a lockout that doubles on each repeat offence up to an hour.
    At the cap an exhaustive search of a 4-digit PIN takes over two months per
    source address.

    A guess is made inside ``attempt(key)``: checking a password takes a fifth of a second on another
    thread and other requests are served meanwhile, so a guess counts as one of the five from the moment
    its check starts, not from when it has failed.

    A right answer clears the record of its own key and no other, so a key names everything the answer
    proves: on an approved device that is the device and the account (``guess_key``).
    """

    # Past this many addresses and devices on record, those with nothing left to remember are dropped.
    MAX_KEYS = 10_000
    STRIKES_KEPT_SEC = 24 * 3600

    def __init__(self, max_attempts: int = 5, window_sec: int = 300,
                 lockout_sec: int = 900, max_lockout_sec: int = 3600):
        self.max_attempts = max_attempts
        self.window_sec = window_sec
        self.lockout_sec = lockout_sec
        self.max_lockout_sec = max_lockout_sec
        self._hits: dict[str, list[float]] = {}
        self._locked: dict[str, float] = {}
        self._strikes: dict[str, int] = {}
        self._checking: dict[str, int] = {}      # key -> guesses being checked right now
        self._prune_at = self.MAX_KEYS
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.time()
        until = self._locked.get(key, 0.0)
        if now < until:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"too many failed attempts; retry in {int(until - now)}s",
            )

    @contextlib.contextmanager
    def attempt(self, *keys: str) -> Iterator[None]:
        """Around one guess, from before its password is checked until ``fail`` or ``succeed`` has been
        called: refuses it (429) while any key is locked, or when the wrong guesses on record and the
        ones still being checked already make up the allowance. Leaving it, however that happens, frees
        the place, so a request that breaks off half way never holds anyone out."""
        now = time.time()
        with self._lock:
            for key in keys:
                self.check(key)
                recent = sum(1 for h in self._hits.get(key, ()) if now - h < self.window_sec)
                if recent + self._checking.get(key, 0) >= self.max_attempts:
                    raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, headers={"Retry-After": "2"},
                                        detail="too many attempts at once; wait a moment and try again")
            for key in keys:
                self._checking[key] = self._checking.get(key, 0) + 1
        try:
            yield
        finally:
            with self._lock:
                for key in keys:
                    left = self._checking[key] - 1
                    if left > 0:
                        self._checking[key] = left
                    else:
                        del self._checking[key]

    def _prune(self, now: float) -> None:
        """Forget what no longer limits anyone, once there is a lot of it, so that a flood from many
        addresses does not stay in memory."""
        self._hits = {k: v for k, v in self._hits.items() if v and now - v[-1] < self.window_sec}
        self._locked = {k: t for k, t in self._locked.items() if now < t + self.STRIKES_KEPT_SEC}
        self._strikes = {k: n for k, n in self._strikes.items() if k in self._locked}
        self._prune_at = max(self.MAX_KEYS, 2 * (len(self._hits) + len(self._locked)))

    def fail(self, key: str) -> bool:
        """A wrong guess. True when it is the one that locks the key."""
        now = time.time()
        with self._lock:
            if len(self._hits) + len(self._locked) > self._prune_at:
                self._prune(now)
            hits = [h for h in self._hits.get(key, []) if now - h < self.window_sec]
            hits.append(now)
            self._hits[key] = hits
            if len(hits) >= self.max_attempts:
                strikes = self._strikes.get(key, 0) + 1
                self._strikes[key] = strikes
                penalty = min(self.lockout_sec * 2 ** (strikes - 1), self.max_lockout_sec)
                self._locked[key] = now + penalty
                self._hits[key] = []
                return True
        return False

    def succeed(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)
            self._locked.pop(key, None)
            self._strikes.pop(key, None)


login_throttle = LoginThrottle()


def guess_key(device_id: str, account: str) -> str:
    """What the guesses at one account's password on one approved device are counted under. The account is part
    of it: a colleague's own sign-in says nothing about the guesses made at somebody else's."""
    return f"device:{device_id}:{account.strip().lower()[:64]}"


def own_guess_key(principal: Principal, request: Request) -> str:
    """The same, for the password of the account that is signed in (asked for again)."""
    return guess_key(principal.device, principal.subject) if principal.device else f"ip:{client_ip(request)}"
