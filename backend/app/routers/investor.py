"""The investor portal's API: activation, sign-in, and the signed-in investor's own capital accounts.

Every route but activation and sign-in takes a token with scope ``investor`` and
answers only for the investor it names: no route here takes an investor id from
the request. These routes come through the dashboard's relay like every other
(the relay lock in app/main.py applies), and the desk's tokens are not accepted.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.deps import ctx
from app.fund import investors, models, statements, views
from app.fund.investors import InvestorAuthError, InvestorPrincipal, require_investor
from app.security import client_ip

router = APIRouter(prefix="/api/investor", tags=["investor"])


def _db():
    db = ctx().db
    models.ensure(db)
    return db


class ActivateBody(BaseModel):
    code: str = Field(min_length=4, max_length=64)
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=512)


class ConfirmBody(BaseModel):
    code: str = Field(min_length=4, max_length=64)
    totp: str = Field(min_length=1, max_length=12)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=512)
    totp: str = Field(min_length=1, max_length=12)


# ── activation and sign-in ───────────────────────────────────────────────────
@router.post("/activate")
async def activate(body: ActivateBody, request: Request) -> dict:
    db = _db()
    ip = client_ip(request)
    key = f"activate:{ip}"
    investors.throttle.check(key)
    try:
        inv, uri = investors.start_activation(db, body.code, body.username, body.password)
    except InvestorAuthError as exc:
        investors.throttle.fail(key)
        db.audit("investor", "investor.activate_failed", str(exc)[:120], ip)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    db.audit("investor", "investor.activate_started", f"investor {inv['investor_id']}", ip)
    return {"otpauth_uri": uri}


@router.post("/activate/confirm")
async def activate_confirm(body: ConfirmBody, request: Request) -> dict:
    db = _db()
    ip = client_ip(request)
    key = f"activate:{ip}"
    investors.throttle.check(key)
    try:
        out = investors.confirm_activation(db, body.code, body.totp)
    except InvestorAuthError as exc:
        investors.throttle.fail(key)
        db.audit("investor", "investor.activate_failed", str(exc)[:120], ip)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
    investors.throttle.succeed(key)
    db.audit(f"investor:{out['username']}", "investor.activated", f"investor {out['investor_id']}", ip)
    return {"ok": True, "username": out["username"]}


@router.post("/login")
async def login(body: LoginBody, request: Request) -> dict:
    db = _db()
    ip = client_ip(request)
    user = body.username.strip().lower()[:64]
    keys = (f"ip:{ip}", f"user:{user}")
    for k in keys:
        investors.throttle.check(k)
    try:
        row = await investors.authenticate(db, body.username, body.password, body.totp)
    except InvestorAuthError as exc:
        for k in keys:
            investors.throttle.fail(k)
        known = investors.login_row(db, user)
        # The typed name is not echoed for an unknown account: people type passwords into it.
        db.audit(f"investor:{known['username']}" if known else "investor", "investor.login_failed",
                 "bad password or code" if known else "unknown username", ip)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))
    for k in keys:
        investors.throttle.succeed(k)
    inv = models.investor_row(db, row["investor_id"])
    db.audit(f"investor:{row['username']}", "investor.login", f"investor {row['investor_id']}", ip)
    return {"token": investors.session_token(row), "expires_in": investors.SESSION_TTL_SEC,
            "investor": {"id": row["investor_id"], "name": inv["name"] if inv else ""}}


@router.post("/logout")
async def logout(request: Request, me: InvestorPrincipal = Depends(require_investor)) -> dict:
    """Ends this investor's sessions everywhere."""
    db = _db()
    investors.end_sessions(db, me.investor_id)
    db.audit(f"investor:{me.username}", "investor.logout", f"investor {me.investor_id}", client_ip(request))
    return {"ok": True}


# ── the investor's own figures ───────────────────────────────────────────────
def _fund_names(db, ids: list[int]) -> dict[int, str]:
    out = {}
    for fid in ids:
        f = models.get_fund(db, fid)
        if f:
            out[fid] = f["name"]
    return out


@router.get("/me")
async def me(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    inv = models.investor_row(db, who.investor_id)
    ids = views.investor_fund_ids(db, who.investor_id)
    return {"investor_id": who.investor_id, "name": inv["name"], "username": who.username, "type": inv["type"],
            "status": inv["status"], "funds": [{"id": k, "name": v} for k, v in _fund_names(db, ids).items()]}


@router.get("/accounts")
async def accounts(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    return {"accounts": views.accounts(_db(), who.investor_id)}


@router.get("/nav")
async def nav(fund_id: int, who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    if fund_id not in views.investor_fund_ids(db, who.investor_id):
        raise HTTPException(status_code=404, detail="no such account")
    return {"fund_id": fund_id, "rows": views.investor_nav(db, who.investor_id, fund_id)}


@router.get("/transactions")
async def transactions(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    rows = models.transactions(db, investor_id=who.investor_id)
    names = _fund_names(db, sorted({t["fund_id"] for t in rows}))
    return {"transactions": [{"id": t["id"], "fund_id": t["fund_id"], "fund_name": names.get(t["fund_id"], ""),
                              "type": t["type"], "amount": views.f2(t["amount"]), "date": t["date"]}
                             for t in rows][::-1]}


@router.get("/statements")
async def list_statements(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    return {"statements": [{"period": p, "url": f"/api/investor/statements/{p}.pdf"}
                           for p in statements.periods(_db(), who.investor_id)]}


@router.get("/statements/{period}.pdf")
async def statement_pdf(period: str, who: InvestorPrincipal = Depends(require_investor)) -> Response:
    db = _db()
    if period not in statements.periods(db, who.investor_id):
        raise HTTPException(status_code=404, detail="no statement for that month")
    st = statements.statement(db, who.investor_id, period)
    return Response(content=statements.to_pdf(st), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="statement-{period}.pdf"'})


@router.get("/updates")
async def updates(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    ids = set(views.investor_fund_ids(db, who.investor_id))
    names = _fund_names(db, sorted(ids))
    return {"updates": [{"id": u["id"], "title": u["title"], "body": u["body"], "fund_id": u["fund_id"],
                         "fund_name": names.get(u["fund_id"]) if u["fund_id"] else None, "date": u["date"]}
                        for u in models.updates(db, ids)]}
