"""Operator accounts: the owner creates them and sets their passwords in the app.

Everything here is owner-only except changing one's own display name. A password
is accepted, hashed and forgotten: it is never written to a log, the audit log,
the journal or a response.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app import operators
from app.deps import ctx
from app.security import Principal, client_ip, require_auth, require_owner

router = APIRouter(prefix="/api/operators", tags=["operators"], dependencies=[Depends(require_auth)])


class CreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    display_name: str | None = Field(default=None, max_length=200)
    password: str = Field(min_length=1, max_length=512)


class PasswordRequest(BaseModel):
    password: str = Field(min_length=1, max_length=512)


class DisplayRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=200)


def _bad(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc).strip("'\""))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _audit(request: Request, principal: Principal, action: str, detail: str = "") -> None:
    ctx().db.audit(principal.subject, action, detail, client_ip(request))


@router.get("")
async def list_operators(_owner: Principal = Depends(require_owner)) -> dict:
    return {"operators": operators.listing(ctx().db)}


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
                          owner: Principal = Depends(require_owner)) -> dict:
    db = ctx().db
    try:
        row = await asyncio.to_thread(operators.create, db, body.name, body.password, body.display_name,
                                      owner.subject)
    except operators.OperatorError as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.created", f"{row['name']} ({row['display_name']})")
    db.add_event("warn", f"operator account created: {row['display_name']} ({row['name']}) by {owner.subject}",
                 source="api")
    return {"ok": True, "operator": row}


@router.post("/{name}/password")
async def reset_password(name: str, body: PasswordRequest, request: Request,
                         owner: Principal = Depends(require_owner)) -> dict:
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
async def enable_operator(name: str, request: Request, owner: Principal = Depends(require_owner)) -> dict:
    try:
        row = operators.set_disabled(ctx().db, name, False)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.enabled", row["name"])
    return {"ok": True, "operator": row}


@router.delete("/{name}")
async def delete_operator(name: str, request: Request, owner: Principal = Depends(require_owner)) -> dict:
    try:
        row = operators.delete(ctx().db, name)
    except (operators.OperatorError, LookupError) as exc:
        raise _bad(exc)
    _audit(request, owner, "operator.deleted", row["name"])
    return {"ok": True, "deleted": row["name"]}
