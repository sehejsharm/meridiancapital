"""Sign-in, sessions and the devices allowed to hold them.

Getting in takes two things: the operator's PIN (or a passkey) and a device an
operator has approved (app/devices.py). The dashboard's relay sends the device's
secret in ``X-Meridian-Device``; it lives in an httpOnly cookie the page's script
cannot read. A right PIN on a device that is not approved gets a code to show and
an approval request, not a session.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from typing import Any
from urllib.parse import unquote

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import devices, late, operators, passkeys, totp
from app.config import settings
from app.deps import ctx
from app.security import (
    MAX_SESSION_SEC,
    Principal,
    client_agent,
    client_geo,
    client_ip,
    guess_key,
    issue_token,
    login_throttle,
    own_guess_key,
    record_verification,
    step_up,
    require_auth,
    role_claims,
    require_owner,
    verify_password,
    ws_ticket_claims,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])
log = logging.getLogger("meridian.auth")

DEVICE_HEADER = "x-meridian-device"
LABEL_HEADER = "x-meridian-device-label"


class LoginRequest(BaseModel):
    # Who is signing in: the owner's name or an operator's. Required: a blank name is
    # refused, never read as the owner (it used to be).
    operator: str | None = Field(default=None, max_length=64)
    password: str = Field(min_length=1, max_length=512)
    # The authenticator's current code (or a recovery code), for an account that has one.
    totp: str | None = Field(default=None, max_length=20)


class VerifyRequest(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class TokenResponse(BaseModel):
    token: str
    expires_in: int
    operator: str
    # The owner requires an authenticator for this account and it has none yet: the
    # session can only set one up (app/totp.py).
    totp_setup: bool = False


def _device_secret(request: Request) -> str:
    return request.headers.get(DEVICE_HEADER, "").strip()


def _device_label(request: Request) -> str:
    # Percent-encoded by the relay: an HTTP header carries no "·" or "é" safely.
    return devices.clean_label(unquote(request.headers.get(LABEL_HEADER, "")[:300]))


def _session(device_id: str, auth_time: int | None = None, subject: str | None = None,
             claims: dict | None = None) -> TokenResponse:
    """A dashboard session. ``claims`` carries the role (and an operator's account
    session id); without it the session is the owner's."""
    ttl = min(settings.token_ttl_min * 60, MAX_SESSION_SEC)
    who = subject or settings.operator
    extra = claims or {"role": operators.OWNER}
    return TokenResponse(token=issue_token(who, ttl, auth_time=auth_time, device=device_id, extra=extra),
                         expires_in=ttl, operator=who)


def _operator_session(device_id: str, row: dict) -> TokenResponse:
    out = _session(device_id, subject=row["name"], claims={"role": operators.OPERATOR, "osid": row["session_id"]})
    out.totp_setup = totp.restricted(ctx().db, row["name"])
    return out


def _alert(title: str, text: str, level: str = "warn") -> None:
    """Telegram, webhook and phone push, off the request path. Never raises."""
    from app import notify

    def run() -> None:
        try:
            notify.send(title, text, kind="security", level=level)
        except Exception:  # an alert must never break sign-in
            log.exception("security alert failed")

    threading.Thread(target=run, name="security-alert", daemon=True).start()


def _out_of_date() -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                         detail="this sign-in page is out of date — reload it and try again")


def _pending_response(device: dict, code: str) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={
        "detail": "this device needs an operator's approval",
        "pending": True,
        "code": code,
        "device": device.get("id"),
        "expires_in": devices.CODE_TTL_MS // 1000,
    }, headers={"Cache-Control": "no-store"})


def _ask_for_approval(request: Request, secret: str, how: str, who: str | None = None) -> JSONResponse:
    """The right PIN on a device nobody approved: a pending sign-in request (a code for
    its screen, who, from where, until when) and a message to the owner. ``who`` is the
    operator who signed in (None: the owner); the session the device claims once
    approved is theirs."""
    db = ctx().db
    ip = client_ip(request)
    label = _device_label(request)
    account = who or settings.operator
    geo = client_geo(request)
    try:
        device, code = devices.request_approval(db, secret, label, ip, agent=client_agent(request), geo=geo,
                                                who=account)
    except devices.DeviceError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
    # Recorded either way: a device whose claim names nobody gets no session at all.
    operators.remember_claim(db, device["id"], who or operators.OWNER_CLAIM)
    where = f"{ip}, {geo}" if geo else ip
    minutes = devices.CODE_TTL_MS // 60000
    db.audit(account, "device.pending", f"{device['label']} from {where} ({how}) — waiting for approval", ip)
    db.add_event("warn", f"a new device asks to sign in as {account}: {device['label']} from {where} — it entered the "
                         f"right {how}; approve it in Controls with the code shown on it (within {minutes} min)",
                 source="api")
    if devices.alert_gate.allow(device["id"]):
        _alert("Device asks to sign in",
               f"{account} on {device['label']} from {where} entered the right {how}. The request expires in "
               f"{minutes} minutes. To let it in, open Controls, Devices on a signed-in device and type the code "
               f"shown on it, or deny it there. If this was not you, change the {how} now.")
    return _pending_response(device, code)


def _password_known(request: Request, account: str, how: str) -> None:
    """The right password on a device nobody approved, stopped by the authenticator: the owner is told, as it may
    have become known to somebody else."""
    ip, geo, label = client_ip(request), client_geo(request), _device_label(request)
    late.audit(ctx().db, account, "login.code_asked", f"right {how} from a device not approved ({label}); "
                                                      "no authenticator code given yet", ip)
    if devices.alert_gate.allow(f"password:{account.lower()}"):
        _alert(f"Right {how} on a new device",
               f"The right {how} for {account} was entered on {label} from {f'{ip}, {geo}' if geo else ip}, a device "
               f"that is not approved. It still needs the authenticator's code and your approval. If this was not "
               f"{account}, change that {how} now.")


def locked_out(account: str, label: str, ip: str) -> None:
    """Too many wrong passwords in a row on a device that is approved: somebody is guessing on it, or its user has
    forgotten the password. The owner is told either way."""
    tries, minutes = login_throttle.max_attempts, login_throttle.lockout_sec // 60
    late.event(ctx().db, "warn", f"{tries} wrong passwords in a row for {account} on {label}, an approved device: it is "
                                 f"locked for that account for {minutes} minutes or more", source="api")
    if devices.alert_gate.allow(f"locked:{label}:{account.lower()}"):
        _alert("Wrong passwords on an approved device",
               f"{tries} wrong passwords in a row for {account} on {label}, from {ip}. That account is locked on that "
               f"device for {minutes} minutes or more. If nobody you know did this, remove the device on Controls, Devices.")


def _totp_needed() -> JSONResponse:
    """The password was right and the account has an authenticator: ask for its code.
    Not counted as a failure; the code itself is limited per account (app/totp.py)."""
    return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={
        "detail": "enter the code from your authenticator app", "totp_required": True,
    }, headers={"Cache-Control": "no-store"})


# ── sign-in ──────────────────────────────────────────────────────────────────
@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request):
    db = ctx().db
    ip = client_ip(request)
    secret = _device_secret(request)
    if not devices.valid_secret(secret):
        raise _out_of_date()
    device = devices.find(db, secret)
    trusted = device is not None and device["status"] == devices.APPROVED
    # An approved device has a lockout of its own, so a flood of guesses from
    # elsewhere never locks the operator out. Anything else is limited per
    # address, and all of it together by the budget for unknown devices.
    if trusted:
        # Per account on it, too: one's own sign-in does not clear the guesses made at somebody else's.
        named = settings.operator if operators.is_owner_name(body.operator) else (body.operator or "")
        key = guess_key(device["id"], named)
        with login_throttle.attempt(key):
            return await _sign_in(body, request, device, True, key)
    key = f"ip:{ip}"
    login_throttle.check(key)
    paused = devices.unknown_budget.paused_for()
    if paused:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"sign-in from new devices is paused after too many wrong PINs; retry in {paused // 60 + 1} min",
        )
    with login_throttle.attempt(key), devices.unknown_budget.attempt() as allowed:
        if not allowed:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, headers={"Retry-After": "2"},
                                detail="too many sign-ins from new devices at once; wait a moment and try again")
        return await _sign_in(body, request, device, False, key)


async def _sign_in(body: LoginRequest, request: Request, device: dict | None, trusted: bool, key: str):
    """One sign-in, inside the limiter's attempt(key) (login() above)."""
    db = ctx().db
    ip = client_ip(request)
    named = (body.operator or "").strip()
    if not named:
        # A blank name used to mean the owner. It no longer means anyone.
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="enter your sign-in name")
    as_operator = not operators.is_owner_name(named)
    row = operators.get(db, named) if as_operator else None
    if as_operator:
        # An unknown or disabled name is checked against a hash nobody can match:
        # the same work and the same answer as a wrong password, so the sign-in
        # page cannot be used to find out which names exist.
        usable = row is not None and not row["disabled"]
        stored = row["password_hash"] if usable else operators.dummy_hash()
        ok = await asyncio.to_thread(verify_password, body.password, stored) and usable
    else:
        ok = await asyncio.to_thread(verify_password, body.password, operators.owner_hash(db))
    if not ok:
        if login_throttle.fail(key) and trusted:
            locked_out(settings.operator if not as_operator else row["name"] if row else "a name that does not exist",
                        device["label"], ip)
        where = "" if trusted else " from a device not approved"
        if not as_operator:
            late.audit(db, settings.operator, "login.failed", "bad PIN" + where, ip)
        elif row is None:
            # The typed name is not echoed: people type passwords into the name box.
            late.audit(db, "unknown", "login.failed", "unknown operator name" + where, ip)
        else:
            late.audit(db, row["name"], "login.failed", ("account disabled" if row["disabled"] else "bad password") + where, ip)
        if not trusted and devices.unknown_budget.fail():
            late.event(db, "critical", "too many wrong PINs from devices that are not approved: PIN sign-in from new "
                                     "devices is paused for an hour (approved devices are not affected)", source="api")
            _alert("Sign-in paused", "Too many wrong PINs from devices that are not approved. PIN sign-in from new "
                                     "devices is paused for an hour; approved devices still get in.", "critical")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid password")
    account = row["name"] if as_operator else settings.operator
    if totp.state(db, account)["enabled"]:
        code = (body.totp or "").strip()
        if not code:
            if not trusted:
                _password_known(request, account, "password" if as_operator else "PIN")
            return _totp_needed()
        used = await asyncio.to_thread(totp.check, db, account, code, device["id"] if trusted else None)
        if used is None:
            login_throttle.fail(key)
            late.audit(db, account, "login.failed",
                     "wrong authenticator code" + ("" if trusted else " from a device not approved"), ip)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid authenticator code")
        if used == "recovery":
            left = totp.recovery_left(db, account)
            late.audit(db, account, "totp.recovery_used", f"{left} recovery code(s) left", ip)
            _alert("Recovery code used", f"{account} signed in with a recovery code instead of the authenticator "
                                         f"({left} left). If this was not them, disable the account now.")
    if not trusted:
        # The address keeps its wrong guesses: this account was proven, not the others they may have been at.
        return _ask_for_approval(request, _device_secret(request), "password" if as_operator else "PIN",
                                 who=row["name"] if as_operator else None)
    login_throttle.succeed(key)
    devices.touch(db, device["id"], ip)
    if as_operator:
        operators.touch_login(db, row["name"])
        late.audit(db, row["name"], "login.success", device["label"], ip)
        return _operator_session(device["id"], row)
    late.audit(db, settings.operator, "login.success", device["label"], ip)
    return _session(device["id"])


@router.post("/device/claim", response_model=TokenResponse)
async def claim_device_session(request: Request):
    """The waiting device asks whether it was approved; if so, it gets its session
    once, without typing the PIN again (it typed it minutes ago)."""
    db = ctx().db
    ip = client_ip(request)
    secret = _device_secret(request)
    if not devices.valid_secret(secret):
        raise _out_of_date()
    login_throttle.check(f"ip:{ip}")
    state, device = devices.claim(db, secret)
    if state == "pending":
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content={
            "pending": True, "detail": "waiting for an operator's approval",
            "expires_in": max(0, (int(device["code_expires_ms"]) - devices.now_ms()) // 1000),
        }, headers={"Cache-Control": "no-store"})
    if state != "approved" or device is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="this device was not approved, or the request ran out — enter the PIN again")
    devices.touch(db, device["id"], ip)
    who = operators.take_claim(db, device["id"])
    if who is None:
        # Nobody's sign-in is on record for this device (the operator who asked was
        # deleted, or the request predates the record): never default to the owner.
        late.audit(db, "unknown", "device.claim_refused", f"{device['label']} — no sign-in on record", ip)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="this device was approved, but no sign-in is on record for it — enter the PIN again")
    if who != operators.OWNER_CLAIM:
        row = operators.get(db, who)
        if row is None or row["disabled"]:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail="this device was approved, but the account is not active — sign in again")
        operators.touch_login(db, row["name"])
        late.audit(db, row["name"], "login.success", f"{device['label']} (just approved)", ip)
        return _operator_session(device["id"], row)
    late.audit(db, settings.operator, "login.success", f"{device['label']} (just approved)", ip)
    return _session(device["id"])


@router.post("/renew", response_model=TokenResponse)
async def renew(request: Request, principal: Principal = Depends(require_auth)) -> TokenResponse:
    """A fresh token for a session that is still valid, so an open dashboard is not
    signed out mid-session. It keeps the original sign-in time, and stops renewing
    30 minutes after the PIN or passkey was last used.

    A session from before device approval was required carries its device over:
    it was signed in with the PIN already, and renewing approves the device it is
    on, so nobody already at the desk is turned out by the change."""
    at = principal.auth_time or int(time.time())
    if time.time() - at > MAX_SESSION_SEC:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="signed out after 30 minutes — sign in again")
    db = ctx().db
    device_id = principal.device
    if device_id is None:
        secret = _device_secret(request)
        if not devices.valid_secret(secret):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="sign in again")
        ip = client_ip(request)
        device = devices.approve_secret(db, secret, _device_label(request), ip, by=principal.subject,
                                        via="already signed in when device approval was switched on")
        device_id = device["id"]
        db.audit(principal.subject, "device.approved", f"{device['label']} (carried over from an earlier session)", ip)
        db.add_event("info", f"device approved: {device['label']} — it was already signed in when device approval "
                             f"was switched on", source="api")
    else:
        devices.touch(db, device_id, client_ip(request))
    return _session(device_id, auth_time=at, subject=principal.subject, claims=role_claims(principal))


@router.get("/me")
def me(principal: Principal = Depends(require_auth)) -> dict:
    # "role" is what the dashboard gates on: a Founder is shown everything the owner is.
    # "account" says which kind of account it is (the PIN account, or an operator account).
    return {"operator": principal.subject, "display_name": operators.display_name(ctx().db, principal.subject),
            "role": "owner" if principal.has_owner_powers else principal.role, "account": principal.role,
            "desk_role": principal.desk_role, "scope": principal.scope, "device": principal.device}


@router.post("/verify")
async def verify(body: VerifyRequest, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """Re-check the signed-in account's own password (leaving presentation mode).
    Wrong answers count against the same lockout as sign-in, per device."""
    db = ctx().db
    key = own_guess_key(principal, request)
    if principal.is_owner:
        stored = operators.owner_hash(db)
    else:
        row = operators.get(db, principal.subject)
        stored = row["password_hash"] if row else operators.dummy_hash()
    with login_throttle.attempt(key):
        if not await asyncio.to_thread(verify_password, body.password, stored):
            if login_throttle.fail(key):
                locked_out(principal.subject, _actor_label(principal), client_ip(request))
            db.audit(principal.subject, "verify.failed", "", client_ip(request))
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid password")
        login_throttle.succeed(key)
    # Opens the step-up routes (code, real money, risk settings) for five minutes on this device.
    record_verification(principal)
    return {"ok": True}


@router.post("/ws-ticket")
async def ws_ticket(principal: Principal = Depends(require_auth)) -> dict:
    """Short-lived, single-purpose credential for the WebSocket handshake. It names
    the session it came from, so the socket closes when that session ends."""
    return {
        "ticket": issue_token(principal.subject, settings.ws_ticket_ttl_sec, scope="ws",
                              device=principal.device, extra=ws_ticket_claims(principal)),
        "expires_in": settings.ws_ticket_ttl_sec,
    }


@router.post("/logout")
async def logout(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """Sign this device out: its session tokens stop working here, not just in the browser."""
    db = ctx().db
    if principal.device and principal.device != devices.CONSOLE_DEVICE:
        devices.end_sessions(db, principal.device)
    db.audit(principal.subject, "logout", "", client_ip(request))
    return {"ok": True}


@router.post("/sessions/revoke-all")
async def sign_out_everywhere(request: Request, principal: Principal = Depends(require_owner)) -> dict:
    """End every session on every device, this one included. Devices stay approved:
    signing in again takes the PIN, not a new approval."""
    db = ctx().db
    devices.end_all_sessions(db)
    ip = client_ip(request)
    db.audit(principal.subject, "sessions.revoke_all", "", ip)
    db.add_event("warn", f"every session was signed out by {principal.subject}", source="api")
    return {"ok": True}


# ── the devices themselves ───────────────────────────────────────────────────
class ApproveRequest(BaseModel):
    code: str = Field(min_length=4, max_length=20)


def _actor_label(principal: Principal) -> str:
    if not principal.device:
        return "a session from before device approval"
    row = devices.get(ctx().db, principal.device)
    return row["label"] if row else principal.device


@router.get("/devices")
def list_devices(principal: Principal = Depends(require_auth)) -> dict:
    return devices.listing(ctx().db, current=principal.device)


@router.post("/devices/{device_id}/approve")
async def approve_device(device_id: str, body: ApproveRequest, request: Request,
                         principal: Principal = Depends(require_owner)) -> dict:
    db = ctx().db
    ip = client_ip(request)
    via = f"approved on {_actor_label(principal)}"
    try:
        device = devices.approve(db, device_id, body.code, by=principal.subject, via=via)
    except devices.DeviceError as exc:
        db.audit(principal.subject, "device.approve_failed", f"{device_id}: {exc}", ip)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    db.audit(principal.subject, "device.approved", f"{device['label']} ({via})", ip)
    db.add_event("warn", f"device approved for sign-in: {device['label']} — by {principal.subject} ({via})", source="api")
    _alert("Device approved", f"{device['label']} can now sign in ({via}). If this was not you, revoke it in "
                              f"Controls and change the PIN.", "info")
    return devices.listing(db, current=principal.device)


@router.post("/devices/{device_id}/deny")
async def deny_device(device_id: str, request: Request, principal: Principal = Depends(require_owner)) -> dict:
    db = ctx().db
    try:
        device = devices.deny(db, device_id)
    except devices.DeviceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    db.audit(principal.subject, "device.denied", device["label"], client_ip(request))
    db.add_event("info", f"device refused: {device['label']} — by {principal.subject}", source="api")
    return devices.listing(db, current=principal.device)


@router.delete("/devices/{device_id}")
async def revoke_device(device_id: str, request: Request, principal: Principal = Depends(require_owner)) -> dict:
    db = ctx().db
    try:
        device = devices.revoke(db, device_id)
    except devices.DeviceError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    db.audit(principal.subject, "device.revoked", device["label"], client_ip(request))
    db.add_event("warn", f"device removed: {device['label']} — its sessions ended, by {principal.subject}",
                 source="api")
    return {**devices.listing(db, current=principal.device), "signed_out": device_id == principal.device}


# ── passkeys: Face ID / Touch ID ─────────────────────────────────────────────
class RegisterRequest(BaseModel):
    handle: str = Field(max_length=200)
    credential: dict[str, Any]
    label: str = Field(default="", max_length=60)


class AuthenticateRequest(BaseModel):
    handle: str = Field(max_length=200)
    credential: dict[str, Any]


@router.get("/passkeys/available")
async def passkeys_available() -> dict:
    """Whether the sign-in screen should offer Face ID at all.

    Unauthenticated on purpose: the login page has to ask before anyone is
    signed in. It says only whether any passkey is enrolled, never how many or which.
    """
    configured = bool(settings.rp_id and settings.rp_origin)
    try:
        enrolled = len(ctx().db.passkeys()) > 0
    except Exception:
        enrolled = False
    return {"configured": configured, "available": configured and enrolled}


def _owner_passkeys(principal: Principal, enrol: bool = False) -> None:
    """A passkey signs in as the owner, so only the owner enrols or removes one.
    Enrolling also asks for the password within five minutes: a passkey signs in
    afresh at any time, so one added from a session left open would be a standing
    way past the step-up."""
    if not principal.is_owner:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="owner only")
    if enrol:
        step_up(principal)


@router.post("/passkeys/register/options")
async def passkey_register_options(principal: Principal = Depends(require_auth)) -> dict:
    """Enrolling a device is gated behind an existing session — a new passkey
    is a second key to the account, not a way in for a stranger."""
    _owner_passkeys(principal, enrol=True)
    try:
        handle, options = passkeys.registration_options(settings, ctx().db)
    except passkeys.PasskeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"handle": handle, "options": json.loads(options)}


@router.post("/passkeys/register")
async def passkey_register(
    body: RegisterRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    _owner_passkeys(principal, enrol=True)
    try:
        result = passkeys.verify_registration(
            settings, ctx().db, body.credential, body.handle, body.label
        )
    except passkeys.PasskeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    ip = client_ip(request)
    ctx().db.audit(principal.subject, "passkey.register", result["label"], ip)
    ctx().db.add_event("warn", f"a device was enrolled for Face ID sign-in by {principal.subject}", source="api")
    return {"ok": True, **result}


@router.post("/passkeys/authenticate/options")
async def passkey_auth_options(request: Request) -> dict:
    ip = client_ip(request)
    login_throttle.check(f"ip:{ip}")
    try:
        handle, options = passkeys.authentication_options(settings, ctx().db)
    except passkeys.PasskeyError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"handle": handle, "options": json.loads(options)}


@router.post("/passkeys/authenticate", response_model=TokenResponse)
async def passkey_authenticate(body: AuthenticateRequest, request: Request):
    """A passkey signs in on its own: it was enrolled from a signed-in session and
    proves the device holds it, so the device it is used on is approved by it."""
    db = ctx().db
    ip = client_ip(request)
    secret = _device_secret(request)
    if not devices.valid_secret(secret):
        raise _out_of_date()
    login_throttle.check(f"ip:{ip}")
    try:
        result = passkeys.verify_authentication(settings, db, body.credential, body.handle)
    except passkeys.PasskeyError as exc:
        # A failed passkey attempt counts against the same limiter as the PIN,
        # so this route cannot be used to sidestep the lockout.
        login_throttle.fail(f"ip:{ip}")
        late.audit(db, settings.operator, "login.failed", f"passkey: {exc}", ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))

    login_throttle.succeed(f"ip:{ip}")
    device = devices.find(db, secret)
    if device is None or device["status"] != devices.APPROVED:
        device = devices.approve_secret(db, secret, _device_label(request), ip, by=settings.operator,
                                        via=f"passkey: {result['label']}")
        db.audit(settings.operator, "device.approved", f"{device['label']} (passkey {result['label']})", ip)
        db.add_event("warn", f"device approved by its passkey: {device['label']} ({result['label']})", source="api")
    devices.touch(db, device["id"], ip)
    late.audit(db, settings.operator, "login.success", f"passkey: {result['label']} on {device['label']}", ip)
    return _session(device["id"])


@router.get("/passkeys")
def list_passkeys(principal: Principal = Depends(require_auth)) -> dict:
    return {"passkeys": ctx().db.passkeys()}


@router.delete("/passkeys/{credential_id}")
async def delete_passkey(
    credential_id: str, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    _owner_passkeys(principal)
    ctx().db.delete_passkey(credential_id)
    ctx().db.audit(principal.subject, "passkey.delete", credential_id[:16], client_ip(request))
    return {"ok": True, "passkeys": ctx().db.passkeys()}


# ── authenticator (TOTP) for one's own account ───────────────────────────────
class TotpCode(BaseModel):
    code: str = Field(min_length=6, max_length=20)


class TotpRemove(BaseModel):
    password: str = Field(min_length=1, max_length=512)
    code: str = Field(min_length=6, max_length=20)


def _own_hash(principal: Principal) -> str:
    db = ctx().db
    if principal.is_owner:
        return operators.owner_hash(db)
    row = operators.get(db, principal.subject)
    return row["password_hash"] if row else operators.dummy_hash()


@router.get("/totp")
def totp_state(principal: Principal = Depends(require_auth)) -> dict:
    return {**totp.state(ctx().db, principal.subject), "restricted": principal.restricted}


@router.post("/totp/enroll")
async def totp_enroll(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """A new secret for this account's authenticator app, shown once. Asks for the password
    within five minutes (a session left open must not be able to tie the account to a
    stranger's phone); a session that just signed in has given it."""
    step_up(principal)
    try:
        out = totp.start(ctx().db, principal.subject)
    except totp.TotpError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    ctx().db.audit(principal.subject, "totp.enrol_started", "", client_ip(request))
    return out


@router.post("/totp/confirm")
async def totp_confirm(body: TotpCode, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    try:
        # On a worker thread: hashing ten recovery codes would hold up every other request.
        codes = await asyncio.to_thread(totp.confirm, db, principal.subject, body.code)
    except totp.TotpError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    db.audit(principal.subject, "totp.enabled", "authenticator set up; recovery codes issued", client_ip(request))
    _alert("Authenticator set up", f"{principal.subject} set up an authenticator app for signing in to the desk. "
                                   f"If this was not them, disable the account now.", "info")
    return {"ok": True, "recovery_codes": codes, **totp.state(db, principal.subject)}


@router.post("/totp/recovery-codes")
async def totp_new_recovery_codes(body: TotpCode, request: Request,
                                  principal: Principal = Depends(require_auth)) -> dict:
    """A fresh set of ten (the old set stops working), with a current code from the app."""
    db = ctx().db
    step_up(principal)
    if await asyncio.to_thread(totp.check, db, principal.subject, body.code, principal.device) != "totp":
        db.audit(principal.subject, "totp.check_failed", "new recovery codes refused", client_ip(request))
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="that authenticator code is not right")
    codes = await asyncio.to_thread(totp.new_recovery_codes, db, principal.subject)
    db.audit(principal.subject, "totp.recovery_codes", "a new set issued; the old set no longer works",
             client_ip(request))
    return {"ok": True, "recovery_codes": codes}


@router.delete("/totp")
async def totp_remove_own(body: TotpRemove, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """Turn one's own authenticator off: the password and a current code. Not while the
    owner requires one for this account (the owner can reset it instead)."""
    db = ctx().db
    st = totp.state(db, principal.subject)
    if st["required"]:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="the owner requires an authenticator for this account — ask the owner to reset it")
    key = own_guess_key(principal, request)
    with login_throttle.attempt(key):
        ok = await asyncio.to_thread(verify_password, body.password, _own_hash(principal))
        if not ok or await asyncio.to_thread(totp.check, db, principal.subject, body.code, principal.device) is None:
            if login_throttle.fail(key):
                locked_out(principal.subject, _actor_label(principal), client_ip(request))
            db.audit(principal.subject, "totp.check_failed", "removing the authenticator refused", client_ip(request))
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="the password or the code is not right")
        login_throttle.succeed(key)
    totp.remove(db, principal.subject)
    db.audit(principal.subject, "totp.removed", "own authenticator turned off", client_ip(request))
    _alert("Authenticator removed", f"{principal.subject} turned off the authenticator for signing in to the desk.")
    return {"ok": True, **totp.state(db, principal.subject)}
