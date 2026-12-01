"""The management control center's API: funds, investors, capital flows, fees, statements, analytics.

Reads are open to the owner and operators; every write is the owner's, with the
password entered in the last five minutes (the step-up the code and real-money
routes use), and is written to the audit log under the owner's name. An
investor's contact details are returned to the owner only and never logged.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.deps import ctx
from app.fund import accounting, analytics, investors, models, statements, views
from app.fund.models import CASH_SIGN, ZERO, FundError
from app.security import Principal, client_ip, require_auth, require_owner_step_up

router = APIRouter(prefix="/api/fund", tags=["fund"])


def _db():
    db = ctx().db
    models.ensure(db)
    return db


def _audit(principal: Principal, request: Request, action: str, detail: str) -> None:
    ctx().db.audit(principal.subject, f"fund.{action}", detail, client_ip(request))


def _bad(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc).strip("'\""))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


# ── bodies ───────────────────────────────────────────────────────────────────
class FundBody(BaseModel):
    name: str = Field(max_length=80)
    inception: str | None = Field(default=None, max_length=10)
    status: str = Field(default="active", max_length=10)
    notes: str = Field(default="", max_length=4000)
    terms: dict[str, Any] | None = None


class FundPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    inception: str | None = Field(default=None, max_length=10)
    status: str | None = Field(default=None, max_length=10)
    notes: str | None = Field(default=None, max_length=4000)
    terms: dict[str, Any] | None = None
    terms_effective: str | None = Field(default=None, max_length=10)


class AlgoBody(BaseModel):
    algo_id: str = Field(max_length=80)
    since: str | None = Field(default=None, max_length=10)


class InvestorBody(BaseModel):
    name: str = Field(max_length=120)
    type: str = Field(default="individual", max_length=20)
    contact: dict[str, Any] | None = None
    status: str = Field(default="prospect", max_length=20)
    fee_exempt: bool = False
    onboarding: dict[str, Any] | None = None
    notes: str = Field(default="", max_length=4000)


class InvestorPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    type: str | None = Field(default=None, max_length=20)
    contact: dict[str, Any] | None = None
    status: str | None = Field(default=None, max_length=20)
    fee_exempt: bool | None = None
    onboarding: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=4000)


class CommitmentBody(BaseModel):
    fund_id: int
    amount: float | str
    date: str | None = Field(default=None, max_length=10)


class TransactionBody(BaseModel):
    investor_id: int | None = None
    fund_id: int
    type: str = Field(max_length=20)
    amount: float | str
    date: str | None = Field(default=None, max_length=10)
    note: str = Field(default="", max_length=500)
    algo_id: str | None = Field(default=None, max_length=80)


class CrystallizeBody(BaseModel):
    period_end: str = Field(max_length=10)


class UpdateBody(BaseModel):
    title: str = Field(max_length=200)
    body: str = Field(max_length=20000)
    fund_id: int | None = None
    date: str | None = Field(default=None, max_length=10)


# ── overview ─────────────────────────────────────────────────────────────────
@router.get("/overview")
async def overview(_p: Principal = Depends(require_auth)) -> dict:
    return views.overview(_db())


# ── funds ────────────────────────────────────────────────────────────────────
@router.get("/funds")
async def list_funds(_p: Principal = Depends(require_auth)) -> dict:
    db = _db()
    return {"funds": [views.fund_summary(db, f) for f in models.list_funds(db)],
            "defaults": models.DEFAULT_TERMS}


@router.post("/funds")
async def create_fund(body: FundBody, request: Request, principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        f = models.create_fund(db, body.name, body.inception or models.today(), body.terms, principal.subject,
                               body.notes, body.status)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "fund.create", f"fund {f['id']} inception {f['inception']}")
    return {"fund": f}


@router.get("/funds/{fund_id}")
async def get_fund(fund_id: int, _p: Principal = Depends(require_auth)) -> dict:
    db = _db()
    f = models.get_fund(db, fund_id)
    if f is None:
        raise HTTPException(status_code=404, detail="no such fund")
    return {"fund": f, "summary": views.fund_summary(db, f)}


@router.patch("/funds/{fund_id}")
async def patch_fund(fund_id: int, body: FundPatch, request: Request,
                     principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        f, changed = models.update_fund(db, fund_id, principal.subject, name=body.name, status=body.status,
                                        inception=body.inception, notes=body.notes, terms=body.terms,
                                        terms_effective=body.terms_effective)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "fund.update", f"fund {fund_id}: {', '.join(changed) or 'no change'}")
    return {"fund": f}


@router.post("/funds/{fund_id}/algos")
async def add_algo(fund_id: int, body: AlgoBody, request: Request,
                   principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        f = models.add_algo(db, fund_id, body.algo_id, principal.subject, body.since)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "algo.add", f"fund {fund_id} algorithm {body.algo_id} since "
                                           f"{next(a['since'] for a in f['algos'] if a['algo_id'] == body.algo_id)}")
    return {"fund": f}


@router.delete("/funds/{fund_id}/algos/{algo_id}")
async def remove_algo(fund_id: int, algo_id: str, request: Request,
                      principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        f = models.remove_algo(db, fund_id, algo_id)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "algo.remove", f"fund {fund_id} algorithm {algo_id}")
    return {"fund": f}


@router.get("/funds/{fund_id}/nav")
async def fund_nav(fund_id: int, start: str | None = Query(None, alias="from", max_length=10),
                   end: str | None = Query(None, alias="to", max_length=10),
                   _p: Principal = Depends(require_auth)) -> dict:
    db = _db()
    try:
        models.require_fund(db, fund_id)
        start = models.parse_date(start) if start else None
        end = models.parse_date(end) if end else None
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    b = accounting.build(db, fund_id)
    return {"fund_id": fund_id, "rows": views.nav_rows(b, start, end), "problems": b.problems}


@router.post("/funds/{fund_id}/crystallize")
async def crystallize(fund_id: int, body: CrystallizeBody, request: Request,
                      principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        f = models.require_fund(db, fund_id)
        day = models.parse_date(body.period_end)
        if day < f["inception"] or day > models.today():
            raise FundError("period_end must be between the fund's inception and today")
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    models.add_crystallization(db, fund_id, day, principal.subject)
    b = accounting.build(db, fund_id)
    done = [e for e in b.events if e["date"] == day]
    total = sum((e["amount"] for e in done), ZERO)
    _audit(principal, request, "fees.crystallize", f"fund {fund_id} at {day}: {len(done)} account(s), {total}")
    return {"fund_id": fund_id, "period_end": day,
            "crystallized": [{"investor_id": e["investor_id"], "amount": views.f2(e["amount"])} for e in done],
            "total": views.f2(total)}


@router.get("/fees")
async def fees(fund_id: int | None = None, _p: Principal = Depends(require_auth)) -> dict:
    db = _db()
    funds = models.list_funds(db) if fund_id is None else [models.get_fund(db, fund_id)]
    if None in funds:
        raise HTTPException(status_code=404, detail="no such fund")
    return {"funds": [{"fund_id": f["id"], "name": f["name"], "terms": f["terms"],
                       **views.fee_summary(db, accounting.build(db, f["id"]))} for f in funds]}


# ── investors ────────────────────────────────────────────────────────────────
@router.get("/investors")
async def list_investors(principal: Principal = Depends(require_auth)) -> dict:
    db = _db()
    rows = models.list_investors(db, with_contact=principal.is_owner)
    for r in rows:
        r["accounts"] = views.accounts(db, r["id"])
        r["portal"] = investors.login_status(db, r["id"])
    return {"investors": rows, "onboarding_items": [{"key": k, "label": v} for k, v in models.ONBOARDING_ITEMS]}


@router.post("/investors")
async def create_investor(body: InvestorBody, request: Request,
                          principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        inv = models.create_investor(db, principal.subject, body.name, body.type, body.contact, body.status,
                                     body.fee_exempt, body.onboarding, body.notes)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "investor.create",
           f"investor {inv['id']} ({inv['type']}{', fee exempt' if inv['fee_exempt'] else ''})")
    return {"investor": inv}


@router.get("/investors/{investor_id}")
async def get_investor(investor_id: int, principal: Principal = Depends(require_auth)) -> dict:
    db = _db()
    inv = models.get_investor(db, investor_id, with_contact=principal.is_owner)
    if inv is None:
        raise HTTPException(status_code=404, detail="no such investor")
    return {"investor": inv, "accounts": views.accounts(db, investor_id),
            "commitments": [{"id": c["id"], "fund_id": c["fund_id"], "amount": views.f2(c["amount"]), "date": c["date"]}
                            for c in models.commitments(db, investor_id=investor_id)],
            "transactions": [models.tx_view(t) for t in models.transactions(db, investor_id=investor_id,
                                                                             include_voided=True)],
            "statements": statements.periods(db, investor_id),
            "portal": investors.login_status(db, investor_id)}


@router.patch("/investors/{investor_id}")
async def patch_investor(investor_id: int, body: InvestorPatch, request: Request,
                         principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        inv, changed = models.update_investor(db, investor_id, principal.subject, body.model_dump(exclude_unset=True))
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "investor.update", f"investor {investor_id}: {', '.join(changed) or 'no change'}")
    return {"investor": inv}


@router.post("/investors/{investor_id}/commitments")
async def add_commitment(investor_id: int, body: CommitmentBody, request: Request,
                         principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        c = models.add_commitment(db, investor_id, body.fund_id, body.amount, body.date, principal.subject)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "commitment.add",
           f"investor {investor_id} fund {body.fund_id}: {c['amount']:.2f} on {c['date']}")
    return {"commitment": c}


@router.post("/investors/{investor_id}/invite")
async def invite(investor_id: int, request: Request, principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        out = investors.issue_invite(db, investor_id, principal.subject)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "investor.invite", f"investor {investor_id}: invite code issued, expires {out['expires']}")
    return out


@router.delete("/investors/{investor_id}/login")
async def revoke_login(investor_id: int, request: Request,
                       principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    if models.investor_row(db, investor_id) is None:
        raise HTTPException(status_code=404, detail="no such investor")
    removed = investors.revoke_login(db, investor_id)
    _audit(principal, request, "investor.revoke", f"investor {investor_id}: portal access removed")
    return {"ok": True, "removed": removed}


@router.get("/investors/{investor_id}/statement")
async def statement_pdf(investor_id: int, period: str = Query(max_length=7),
                        _p: Principal = Depends(require_auth)) -> Response:
    db = _db()
    try:
        st = statements.statement(db, investor_id, period)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    return Response(content=statements.to_pdf(st), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="statement-{investor_id}-{period}.pdf"'})


# ── capital flows ────────────────────────────────────────────────────────────
@router.get("/transactions")
async def list_transactions(fund_id: int | None = None, investor_id: int | None = None,
                            include_voided: bool = False, _p: Principal = Depends(require_auth)) -> dict:
    db = _db()
    rows = models.transactions(db, fund_id=fund_id, investor_id=investor_id, include_voided=include_voided)
    return {"transactions": [models.tx_view(t) for t in rows][::-1]}


def _check_transaction(db, body: TransactionBody) -> tuple[Decimal, str]:
    if body.type not in models.TX_TYPES:
        raise FundError("type must be one of " + ", ".join(models.TX_TYPES))
    fund = models.require_fund(db, body.fund_id)
    amount = models.parse_amount(body.amount)
    if body.type == "fee_payment":
        if body.investor_id is not None:
            raise FundError("a fee payment is the manager's: no investor")
    else:
        if body.investor_id is None:
            raise FundError("investor_id is required")
        models.require_investor(db, body.investor_id)
    day = models.parse_date(body.date, models.today())
    algo_ids = [a["algo_id"] for a in fund["algos"]]
    if body.type in CASH_SIGN:
        if day < fund["inception"]:
            raise FundError("a cash flow cannot be dated before the fund's inception")
        if day > models.today():
            raise FundError("a cash flow cannot be dated in the future")
        if body.algo_id and body.algo_id not in algo_ids:
            raise FundError("that algorithm is not in this fund")
        if not body.algo_id and len(algo_ids) > 1:
            raise FundError("this fund has several algorithm accounts: name the one the money moved in (algo_id)")
        before = accounting.state_before(db, body.fund_id, day)
        if body.type in ("redemption", "distribution"):
            a = before.totals.get(body.investor_id)
            available = (a.capital - a.accrued) if a else ZERO
            if amount > available:
                raise FundError(f"more than the account's value after the accrued performance fee "
                                f"({views.f2(available):,.2f}) at the close before {day}")
        if body.type == "fee_payment":
            bal = before.manager[-1] if before.manager else ZERO
            if amount > bal:
                raise FundError(f"more than the manager's balance ({views.f2(bal):,.2f}) at the close before {day}")
    elif body.algo_id:
        raise FundError("only a cash flow names an algorithm account")
    return amount, day


@router.post("/transactions")
async def add_transaction(body: TransactionBody, request: Request,
                          principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        amount, day = _check_transaction(db, body)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    tid = models.insert_transaction(db, body.fund_id, body.investor_id, body.type, amount, day, body.note,
                                    body.algo_id, principal.subject)
    who = f"investor {body.investor_id}" if body.investor_id is not None else "manager"
    _audit(principal, request, f"tx.{body.type}", f"#{tid} fund {body.fund_id} {who}: {amount} on {day}"
                                                  + (f" ({body.algo_id})" if body.algo_id else ""))
    rows = models.transactions(db, fund_id=body.fund_id)
    return {"transaction": models.tx_view(next(t for t in rows if t["id"] == tid))}


@router.delete("/transactions/{tx_id}")
async def void_transaction(tx_id: int, request: Request, principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        r = models.void_transaction(db, tx_id, principal.subject)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "tx.void", f"#{tx_id} fund {r['fund_id']} {r['type']} {r['amount']} on {r['date']}")
    return {"ok": True}


# ── letters ──────────────────────────────────────────────────────────────────
@router.get("/updates")
async def list_updates(_p: Principal = Depends(require_auth)) -> dict:
    return {"updates": models.updates(_db())}


@router.post("/updates")
async def add_update(body: UpdateBody, request: Request, principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = _db()
    try:
        u = models.add_update(db, body.title, body.body, body.fund_id, body.date, principal.subject)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    _audit(principal, request, "update.add", f"letter {u['id']} to {'fund ' + str(u['fund_id']) if u['fund_id'] else 'all'}"
                                             f" dated {u['date']}")
    return {"update": u}


# ── analytics ────────────────────────────────────────────────────────────────
@router.get("/analytics")
async def get_analytics(scope: str = Query("firm", max_length=100),
                        start: str | None = Query(None, alias="from", max_length=10),
                        end: str | None = Query(None, alias="to", max_length=10),
                        rf: float = Query(0.0, ge=0.0, le=1.0), basis: str = Query("gross", pattern="^(gross|net)$"),
                        _p: Principal = Depends(require_auth)) -> dict:
    db = _db()
    try:
        start = models.parse_date(start) if start else None
        end = models.parse_date(end) if end else None
        return analytics.analyse(db, scope, start, end, rf=rf, basis=basis)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
