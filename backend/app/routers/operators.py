"""Operator accounts: the owner creates them and sets their passwords in the app.

Everything here is owner-only except changing one's own display name. A password
is accepted, hashed and forgotten: it is never written to a log, the audit log,
the journal or a response.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app import operators, rbac, totp
from app.deps import ctx
from app.routers.auth import locked_out
from app.security import (
    Principal,
    client_ip,
    login_throttle,
    own_guess_key,
    require_auth,
    require_owner,
    require_owner_step_up,
    verify_password,
)

router = APIRouter(prefix="/api/operators", tags=["operators"], dependencies=[Depends(require_auth)])
# What each desk role may do, and this account's own: the dashboard hides what it cannot use.
roles_router = APIRouter(prefix="/api", tags=["operators"])


class CreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    display_name: str | None = Field(default=None, max_length=200)
    password: str = Field(min_length=1, max_length=512)
    # Omitted: Trader, which is what an operator account could always do (D6).
    role: str | None = Field(default=None, max_length=20)


class RoleRequest(BaseModel):
    role: str = Field(min_length=1, max_length=20)


class RequiredRequest(BaseModel):
    required: bool


class PasswordRequest(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class ChangeOwnRequest(BaseModel):
    current: str = Field(min_length=1, max_length=512)
    new: str = Field(min_length=1, max_length=512)


class DisplayRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)


def _bad(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc).strip("'\""))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _audit(request: Request, principal: Principal, action: str, detail: str = "") -> None:
    ctx().db.audit(principal.subject, action, detail, client_ip(request))


@router.get("")
def list_operators(_owner: Principal = Depends(require_owner)) -> dict:
    return {"operators": operators.listing_with_security(ctx().db), "roles": _role_catalogue()}


def _role_catalogue() -> list[dict]:
    return [{"role": r, "label": rbac.ROLE_LABEL[r], "summary": rbac.ROLE_SUMMARY[r], "can": rbac.perms_of(r),
             "assignable": r in rbac.ASSIGNABLE} for r in rbac.ROLES]


@roles_router.get("/rbac")
def my_permissions(principal: Principal = Depends(require_auth)) -> dict:
    """This account's desk role and permissions, and every role's, for the dashboard."""
    perms = ["enroll"] if principal.restricted else rbac.perms_of(principal.desk_role)
    return {"role": principal.desk_role, "role_label": rbac.ROLE_LABEL.get(principal.desk_role, principal.desk_role),
            "can": perms, "restricted": principal.restricted, "roles": _role_catalogue()}


@router.patch("/me")
async def set_my_display_name(body: DisplayRequest, request: Request,
                              principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    before = operators.display_name(db, principal.subject)
    try:
        shown = operators.set_display(db, principal.subject, body.display_name)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    if shown != before:
        _audit(request, principal, "operator.display_name", f"{principal.subject}: {before} → {shown}")
    return {"operator": principal.subject, "display_name": shown, "role": principal.role}


@router.post("")
async def create_operator(body: CreateRequest, request: Request,
                          owner: Principal = Depends(require_owner_step_up)) -> dict:
    """The password again first, as for a role change: what gives someone access (a new account, which can
    be a Founder's, a new password, an account switched back on) needs it, and what takes access away
    (disable, delete) never waits for it."""
    db = ctx().db
    try:
        row = await asyncio.to_thread(operators.create, db, body.name, body.password, body.display_name,
                                      owner.subject, body.role)
    except operators.OperatorError as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.created", f"{row['name']} ({row['display_name']}), role {row['role_label']}")
    db.add_event("warn", f"operator account created: {row['display_name']} ({row['name']}) by {owner.subject}",
                 source="api")
    return {"ok": True, "operator": row}


@router.post("/me/password")
async def change_my_password(body: ChangeOwnRequest, request: Request,
                             principal: Principal = Depends(require_auth)) -> dict:
    """Any account changes its own password, after proving the current one. The owner's
    new PIN replaces the environment's from then on. An operator's change ends their
    sessions (sign in again with the new one); the owner stays signed in."""
    db = ctx().db
    key = own_guess_key(principal, request)
    if principal.is_owner:
        stored = operators.owner_hash(db)
    else:
        row = operators.get(db, principal.subject)
        stored = row["password_hash"] if row else operators.dummy_hash()
    with login_throttle.attempt(key):
        if not await asyncio.to_thread(verify_password, body.current, stored):
            if login_throttle.fail(key):
                locked_out(principal.subject, "the device they are signed in on", client_ip(request))
            _audit(request, principal, "password.change_failed", "current password wrong")
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="current password is not right")
        login_throttle.succeed(key)
    try:
        if principal.is_owner:
            await asyncio.to_thread(operators.set_owner_password, db, body.new, principal.jti)
        else:
            await asyncio.to_thread(operators.set_password, db, principal.subject, body.new)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    _audit(request, principal, "password.changed",
           "own password" + (" — every other owner session ended" if principal.is_owner else ""))
    return {"ok": True, "signed_out": not principal.is_owner}


@router.post("/{name}/password")
async def reset_password(name: str, body: PasswordRequest, request: Request,
                         owner: Principal = Depends(require_owner_step_up)) -> dict:
    db = ctx().db
    try:
        row = await asyncio.to_thread(operators.set_password, db, name, body.password)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.password_reset", f"{row['name']} — their sessions ended")
    return {"ok": True, "operator": row}


@router.post("/{name}/disable")
async def disable_operator(name: str, request: Request, owner: Principal = Depends(require_owner)) -> dict:
    try:
        row = operators.set_disabled(ctx().db, name, True)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.disabled", row["name"])
    return {"ok": True, "operator": row}


@router.post("/{name}/enable")
async def enable_operator(name: str, request: Request, owner: Principal = Depends(require_owner_step_up)) -> dict:
    try:
        row = operators.set_disabled(ctx().db, name, False)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.enabled", row["name"])
    return {"ok": True, "operator": row}


@router.post("/{name}/role")
async def set_operator_role(name: str, body: RoleRequest, request: Request,
                            owner: Principal = Depends(require_owner_step_up)) -> dict:
    """Only the owner changes a role, with the password re-entered in the last five minutes.
    It applies on the account's next request; its sessions carry on."""
    db = ctx().db
    try:
        row, before = operators.set_role(db, name, body.role)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    if before != row["role"]:
        _audit(request, owner, "operator.role",
               f"{row['name']}: {rbac.ROLE_LABEL[before]} → {row['role_label']}")
        db.add_event("warn", f"desk role changed: {row['name']} {rbac.ROLE_LABEL[before]} → {row['role_label']} "
                             f"by {owner.subject}", source="api")
    return {"ok": True, "operator": row}


@router.post("/{name}/totp/required")
async def require_operator_totp(name: str, body: RequiredRequest, request: Request,
                                owner: Principal = Depends(require_owner_step_up)) -> dict:
    """Require (or stop requiring) an authenticator for an operator. One who has none yet
    still signs in with the password, and can then only set one up."""
    db = ctx().db
    try:
        row = operators.require_account(db, name)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    state = totp.set_required(db, row["name"], body.required, owner.subject)
    _audit(request, owner, "operator.totp_required" if body.required else "operator.totp_optional", row["name"])
    return {"ok": True, "operator": row["name"], "totp": state}


@router.delete("/{name}/totp")
async def reset_operator_totp(name: str, request: Request,
                              owner: Principal = Depends(require_owner_step_up)) -> dict:
    """A lost phone: the operator's authenticator and recovery codes are removed. If the
    owner requires one, their next session can only set a new one up."""
    db = ctx().db
    try:
        row = operators.require_account(db, name)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    totp.remove(db, row["name"])
    _audit(request, owner, "operator.totp_reset", f"{row['name']} — authenticator and recovery codes removed")
    return {"ok": True, "operator": row["name"], "totp": totp.state(db, row["name"])}


@router.delete("/{name}")
async def delete_operator(name: str, request: Request, owner: Principal = Depends(require_owner)) -> dict:
    try:
        row = operators.delete(ctx().db, name)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.deleted", row["name"])
    return {"ok": True, "deleted": row["name"]}
