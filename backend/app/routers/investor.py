"""The investor portal's API: activation, sign-in, and the signed-in investor's own capital accounts.

Every route but activation and sign-in takes a token with scope ``investor`` and
answers only for the investor it names: no route here takes an investor id from
the request. These routes come through the dashboard's relay like every other
(the relay lock in app/main.py applies), and the desk's tokens are not accepted.
"""

from __future__ import annotations

import asyncio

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
    # A 6-digit authenticator code, or a one-time recovery code (XXXX-XXXX).
    totp: str = Field(min_length=1, max_length=12)


class PasswordBody(BaseModel):
    current: str = Field(min_length=1, max_length=512)
    new: str = Field(min_length=1, max_length=512)
    totp: str = Field(min_length=1, max_length=12)


class ProveBody(BaseModel):
    password: str = Field(min_length=1, max_length=512)
    totp: str = Field(min_length=1, max_length=12)


class ResetBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=512)


# What each onboarding item asks of the partner, in plain words (docs/FUND_ACCOUNTING.md).
PLAIN = {
    "eligibility": "We confirm you are eligible to invest and that your amount meets the minimum",
    "pan": "A copy of your PAN card",
    "identity": "Proof of identity (Aadhaar, passport or similar)",
    "address": "Proof of address",
    "bank": "Proof of the bank account money will come from and go back to (a cancelled cheque or statement)",
    "photo": "A recent photograph",
    "fatca_crs": "The FATCA/CRS tax-residency form, signed",
    "pep_sanctions": "Our routine screening check (nothing for you to send)",
    "risk_profile": "Your risk-profile questionnaire",
    "nominee": "Your nominee details",
    "fee_schedule": "Your signed acknowledgement of the fee schedule",
    "offering_document": "Your signed acknowledgement of the offering document",
    "subscription_agreement": "The signed subscription / contribution agreement",
    "side_letter": "A side letter, if one was agreed",
}


def _agent(request: Request) -> str:
    return (request.headers.get("x-meridian-agent") or request.headers.get("user-agent") or "")[:300]


# ── activation and sign-in ───────────────────────────────────────────────────
@router.post("/activate")
async def activate(body: ActivateBody, request: Request) -> dict:
    db = _db()
    ip = client_ip(request)
    key = f"activate:{ip}"
    with investors.throttle.attempt(key):
        try:
            # On a worker thread: hashing the chosen password would hold up every other request.
            inv, uri = await asyncio.to_thread(investors.start_activation, db, body.code, body.username, body.password)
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
    with investors.throttle.attempt(*keys):
        try:
            row = await investors.authenticate(db, body.username, body.password, body.totp)
        except InvestorAuthError as exc:
            for k in keys:
                investors.throttle.fail(k)
            known = investors.login_row(db, user)
            if known:
                investors.record_login_event(db, known["investor_id"], "login", False, ip, _agent(request))
            # The typed name is not echoed for an unknown account: people type passwords into it.
            db.audit(f"investor:{known['username']}" if known else "investor", "investor.login_failed",
                     "bad password or code" if known else "unknown username", ip)
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc))
        for k in keys:
            investors.throttle.succeed(k)
    inv = models.investor_row(db, row["investor_id"])
    via = "recovery_code" if row.get("via_recovery") else "login"
    new_device = investors.record_login_event(db, row["investor_id"], via, True, ip, _agent(request))
    db.audit(f"investor:{row['username']}", "investor.login", f"investor {row['investor_id']}"
             + (" with a recovery code" if via == "recovery_code" else "") + (" from a new device" if new_device else ""),
             ip)
    if new_device or via == "recovery_code":
        investors.alert_owner("Partner sign-in" + (" with a recovery code" if via == "recovery_code" else
                                                   " from a new device"),
                              f"Investor #{row['investor_id']} signed in to the partner portal "
                              f"({investors.agent_label(_agent(request))}).")
    token, ttl = investors.session_token(row)
    return {"token": token, "expires_in": ttl,
            "investor": {"id": row["investor_id"], "name": inv["name"] if inv else ""}}


@router.post("/renew")
async def renew(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    """"Stay signed in": a fresh token that keeps the original sign-in time, so it never runs
    past 30 minutes from the password (and resets the 5-minute idle clock, as any call does)."""
    db = _db()
    with db.conn() as c:
        r = c.execute("SELECT investor_id, session_id FROM fund_logins WHERE investor_id = ?",
                      (who.investor_id,)).fetchone()
    token, ttl = investors.session_token(dict(r), auth_time=who.auth_time)
    return {"token": token, "expires_in": ttl}


@router.post("/reset-request")
async def reset_request(body: ResetBody, request: Request) -> dict:
    """A partner who lost the authenticator asks for a reset with username and password. The
    answer is the same whether or not they were right; the owner approves it in the control center."""
    db = _db()
    ip = client_ip(request)
    # Per address and per username, as at sign-in. A right password counts like a wrong one, so the limiter
    # does not tell them apart either.
    keys = (f"reset:{ip}", f"reset-user:{body.username.strip().lower()[:64]}")
    row = investors.login_row(db, body.username)
    from app import operators
    from app.security import verify_password

    stored = row["password_hash"] if row and not row["disabled"] else operators.dummy_hash()
    with investors.throttle.attempt(*keys):
        ok = await asyncio.to_thread(verify_password, body.password, stored) and row is not None and not row["disabled"]
        for k in keys:
            investors.throttle.fail(k)
    if not ok:
        return {"ok": True}
    r, new = investors.request_reset(db, row["investor_id"])
    db.audit(f"investor:{row['username']}", "investor.totp_reset_requested", f"investor {row['investor_id']} "
                                                                             f"request #{r['id']}", ip)
    if new:
        investors.alert_owner("Partner asks for an authenticator reset",
                              f"Investor #{row['investor_id']} asked to reset their authenticator. Approve or decline "
                              "it in the control center.")
    return {"ok": True}


# ── the partner's own security ───────────────────────────────────────────────
@router.get("/security")
def security(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    with db.conn() as c:
        r = c.execute("SELECT created_ms, password_changed_ms FROM fund_logins WHERE investor_id = ?",
                      (who.investor_id,)).fetchone()
    history = investors.login_history(db, who.investor_id)
    reqs = investors.security_requests(db, who.investor_id)
    return {"username": who.username, "since_ms": r["created_ms"], "password_changed_ms": r["password_changed_ms"],
            "recovery_codes_left": investors.recovery_left(db, who.investor_id), "history": history,
            "alerts": [h for h in history if h["new_device"] or h["kind"] == "recovery_code" or not h["ok"]][:10],
            "reset_request": reqs[0] if reqs else None}


@router.post("/password")
async def change_password(body: PasswordBody, request: Request, who: InvestorPrincipal = Depends(require_investor)) -> dict:
    """Needs the current password and a fresh authenticator code; every session ends afterwards."""
    db = _db()
    key = f"partner-step:{who.investor_id}"
    with investors.throttle.attempt(key):
        try:
            await investors.check_credentials(db, who.investor_id, body.current, body.totp)
            await asyncio.to_thread(investors.change_password, db, who.investor_id, body.new)
        except InvestorAuthError as exc:
            investors.throttle.fail(key)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        investors.throttle.succeed(key)
    db.audit(f"investor:{who.username}", "investor.password_changed", f"investor {who.investor_id}", client_ip(request))
    investors.alert_owner("Partner changed their password", f"Investor #{who.investor_id} changed their portal password.")
    return {"ok": True, "signed_out": True}


@router.post("/recovery-codes")
async def recovery_codes(body: ProveBody, request: Request, who: InvestorPrincipal = Depends(require_investor)) -> dict:
    """Ten new one-time codes (the old ones stop working). Shown once: only hashes are kept."""
    db = _db()
    key = f"partner-step:{who.investor_id}"
    with investors.throttle.attempt(key):
        try:
            await investors.check_credentials(db, who.investor_id, body.password, body.totp)
        except InvestorAuthError as exc:
            investors.throttle.fail(key)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))
        investors.throttle.succeed(key)
    codes = investors.new_recovery_codes(db, who.investor_id)
    db.audit(f"investor:{who.username}", "investor.recovery_codes", f"investor {who.investor_id}: new set issued",
             client_ip(request))
    return {"codes": codes}


@router.post("/security/reset-request")
async def reset_request_signed_in(request: Request, who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    r, new = investors.request_reset(db, who.investor_id)
    if new:
        db.audit(f"investor:{who.username}", "investor.totp_reset_requested", f"investor {who.investor_id} request "
                                                                              f"#{r['id']}", client_ip(request))
        investors.alert_owner("Partner asks for an authenticator reset",
                              f"Investor #{who.investor_id} asked to reset their authenticator. Approve or decline it "
                              "in the control center.")
    return {"request": r}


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
def me(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    inv = models.investor_row(db, who.investor_id)
    ids = views.investor_fund_ids(db, who.investor_id)
    view = models.get_investor(db, who.investor_id)
    checklist = [{"key": i["key"], "label": i["label"], "plain": PLAIN.get(i["key"], i["label"]),
                  "status": i["status"], "date": i["date"]} for i in view["onboarding"]]
    done = sum(1 for i in checklist if i["status"] in ("done", "na"))
    return {"investor_id": who.investor_id, "name": inv["name"], "username": who.username, "type": inv["type"],
            "status": inv["status"], "funds": [{"id": k, "name": v} for k, v in _fund_names(db, ids).items()],
            # The real checklist: "complete" only when every item is done or not applicable.
            "onboarding": checklist, "onboarding_done": done, "onboarding_total": len(checklist),
            "onboarding_complete": done == len(checklist)}


@router.get("/accounts")
def accounts(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    return {"accounts": views.accounts(_db(), who.investor_id)}


@router.get("/nav")
def nav(fund_id: int, who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    if fund_id not in views.investor_fund_ids(db, who.investor_id):
        raise HTTPException(status_code=404, detail="no such account")
    return {"fund_id": fund_id, "rows": views.investor_nav(db, who.investor_id, fund_id)}


@router.get("/transactions")
def transactions(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    rows = models.transactions(db, investor_id=who.investor_id)
    names = _fund_names(db, sorted({t["fund_id"] for t in rows}))
    return {"transactions": [{"fund_name": names.get(t["fund_id"], ""),
                              **{k: t[k] for k in ("id", "fund_id", "type", "amount", "date", "from_profit", "from_capital")
                                 if k in t}}
                             for t in views.tx_rows(db, rows)][::-1]}


@router.get("/statements")
def list_statements(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    return {"statements": [{"period": p, "url": f"/api/investor/statements/{p}.pdf"}
                           for p in statements.periods(_db(), who.investor_id)]}


@router.get("/statements/{period}.pdf")
def statement_pdf(period: str, who: InvestorPrincipal = Depends(require_investor)) -> Response:
    db = _db()
    if period not in statements.periods(db, who.investor_id):
        raise HTTPException(status_code=404, detail="no statement for that month")
    st = statements.statement(db, who.investor_id, period)
    return Response(content=statements.to_pdf(st), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="statement-{period}.pdf"'})


@router.get("/updates")
def updates(who: InvestorPrincipal = Depends(require_investor)) -> dict:
    db = _db()
    ids = set(views.investor_fund_ids(db, who.investor_id))
    names = _fund_names(db, sorted(ids))
    return {"updates": [{"id": u["id"], "title": u["title"], "body": u["body"], "fund_id": u["fund_id"],
                         "fund_name": names.get(u["fund_id"]) if u["fund_id"] else None, "date": u["date"],
                         "personal": u["investor_id"] is not None}
                        for u in models.updates(db, ids, investor_id=who.investor_id)]}
