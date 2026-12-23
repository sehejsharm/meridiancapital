"""The management control center's API: funds, investors, capital flows, fees, statements, analytics.

Every route checks the signed-in desk account's management role (app/fund/governance.py:
Owner, Fund admin, Compliance, Read-only, Auditor; an operator with no grant reads). Every
write also needs the password entered in the last five minutes (the step-up the code and
real-money routes use) and is written to the audit log under the account that made it.
Partner (investor) tokens never reach these routes: require_auth accepts only desk tokens.
An investor's contact details go only to roles that keep KYC and are never logged.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.deps import ctx
from app.fund import accounting, analytics, governance, investors, models, statements, views
from app.fund.governance import need
from app.fund.models import CASH_SIGN, ZERO, FundError
from app.security import Principal, client_ip

router = APIRouter(prefix="/api/fund", tags=["fund"])

READ = need("read")
BOOKS = need("books", verified=True)
KYC = need("kyc", verified=True)
KYC_APPROVE = need("kyc_approve", verified=True)
LETTERS = need("letters", verified=True)
LETTERS_APPROVE = need("letters_approve", verified=True)
PARTNER_SECURITY = need("partner_security", verified=True)
AUDIT = need("audit")
ROLES_READ = need("roles")
ROLES_WRITE = need("roles", verified=True)


def _db():
    db = ctx().db
    models.ensure(db)
    return db


def _audit(principal: Principal, request: Request, action: str, detail: str) -> None:
    ctx().db.audit(principal.subject, f"fund.{action}", detail, client_ip(request))


@contextmanager
def _books(db) -> Iterator[None]:
    """One change to the books, its line in the audit log and the partner's new status: saved together, or not at all.

    They were saved one after the other. When a later one failed, the answer said the change was not done while the
    money was on the books, and entering it again counted it twice."""
    try:
        with db.tx():
            yield
    except (FundError, LookupError) as exc:
        raise _bad(exc)


def _bad(exc: Exception) -> HTTPException:
    if isinstance(exc, LookupError):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc).strip("'\""))
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))


def _advance(db, investor_id: int | None, trigger: str, principal: Principal, request: Request) -> None:
    if investor_id is not None:
        governance.advance(db, investor_id, trigger, principal.subject, request)


# ── bodies ───────────────────────────────────────────────────────────────────
class FundBody(BaseModel):
    name: str = Field(max_length=80)
    inception: str | None = Field(default=None, max_length=10)
    status: str = Field(default="active", max_length=10)
    notes: str = Field(default="", max_length=4000)
    terms: dict[str, Any] | None = None
    is_test: bool = False


class FundPatch(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    inception: str | None = Field(default=None, max_length=10)
    status: str | None = Field(default=None, max_length=10)
    notes: str | None = Field(default=None, max_length=4000)
    terms: dict[str, Any] | None = None
    terms_effective: str | None = Field(default=None, max_length=10)
    is_test: bool | None = None
    # Closing a fund that still has uncalled commitments needs a reason (audited).
    close_override_reason: str | None = Field(default=None, max_length=500)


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
    is_test: bool = False


class InvestorPatch(BaseModel):
    name: str | None = Field(default=None, max_length=120)
    type: str | None = Field(default=None, max_length=20)
    contact: dict[str, Any] | None = None
    status: str | None = Field(default=None, max_length=20)
    fee_exempt: bool | None = None
    onboarding: dict[str, Any] | None = None
    notes: str | None = Field(default=None, max_length=4000)
    is_test: bool | None = None


class CommitmentBody(BaseModel):
    fund_id: int
    amount: float | str
    date: str | None = Field(default=None, max_length=10)


class CommitmentPatch(BaseModel):
    amount: float | str
    date: str | None = Field(default=None, max_length=10)


class ReasonBody(BaseModel):
    reason: str = Field(default="", max_length=1000)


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
    investor_id: int | None = None
    date: str | None = Field(default=None, max_length=10)


class UpdatePatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=20000)
    fund_id: int | None = None
    investor_id: int | None = None
    date: str | None = Field(default=None, max_length=10)


class RoleBody(BaseModel):
    role: str = Field(max_length=20)


class DecideBody(BaseModel):
    approve: bool


# ── who am I (the control center shows what this role may do) ────────────────
@router.get("/me")
def me(principal: Principal = Depends(READ)) -> dict:
    db = _db()
    role = governance.role_of(db, principal)
    return {"subject": principal.subject, "role": role, "role_label": governance.ROLE_LABEL[role],
            "can": sorted(p for p, roles in governance.PERMS.items() if role in roles)}


# ── overview ─────────────────────────────────────────────────────────────────
@router.get("/overview")
def overview(_p: Principal = Depends(READ)) -> dict:
    return views.overview(_db())


# ── funds ────────────────────────────────────────────────────────────────────
@router.get("/funds")
def list_funds(include_deleted: bool = False, include_test: bool = True,
                     _p: Principal = Depends(READ)) -> dict:
    db = _db()
    return {"funds": [views.fund_summary(db, f) | {"deleted": _deleted(f)}
                      for f in models.list_funds(db, include_deleted=include_deleted, include_test=include_test)],
            "defaults": models.DEFAULT_TERMS}


def _deleted(row: dict) -> dict | None:
    return {"at": row["deleted_at"], "by": row.get("deleted_by"), "reason": row.get("delete_reason")} \
        if row.get("deleted_at") else None


@router.post("/funds")
async def create_fund(body: FundBody, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        f = models.create_fund(db, body.name, body.inception or models.today(), body.terms, principal.subject,
                               body.notes, body.status, is_test=body.is_test)
        _audit(principal, request, "fund.create", f"fund {f['id']} inception {f['inception']}"
                                                  + (" (test)" if f["is_test"] else ""))
    return {"fund": f}


@router.get("/funds/{fund_id}")
def get_fund(fund_id: int, _p: Principal = Depends(READ)) -> dict:
    db = _db()
    f = models.get_fund(db, fund_id)
    if f is None or f.get("deleted_at"):
        raise HTTPException(status_code=404, detail="no such fund")
    return {"fund": f, "summary": views.fund_summary(db, f)}


def _open_commitments(db, fund_id: int) -> Decimal:
    b = accounting.build(db, fund_id)
    return Decimal(str(views.capital_summary(db, fund_id, b)["uncalled"]))


@router.patch("/funds/{fund_id}")
async def patch_fund(fund_id: int, body: FundPatch, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        cur = models.require_fund(db, fund_id)
        if cur.get("deleted_at"):
            raise LookupError("no such fund")
        reason = (body.close_override_reason or "").strip()
        if body.status == "closed" and cur["status"] != "closed":
            open_ = _open_commitments(db, fund_id)
            if open_ > 0 and len(reason) < 10:
                raise FundError(f"this fund still has {views.f2(open_):,.2f} of uncalled commitments: call or void "
                                "them, or close it with an override reason (10 characters at least)")
        f, changed = models.update_fund(db, fund_id, principal.subject, name=body.name, status=body.status,
                                        inception=body.inception, notes=body.notes, terms=body.terms,
                                        terms_effective=body.terms_effective, is_test=body.is_test,
                                        close_reason=reason if body.status == "closed" and cur["status"] != "closed" else None)
        _audit(principal, request, "fund.update", f"fund {fund_id}: {', '.join(changed) or 'no change'}")
    return {"fund": models.require_fund(db, fund_id) if changed else f}


@router.delete("/funds/{fund_id}")
async def delete_fund(fund_id: int, body: ReasonBody, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        models.soft_delete(db, "fund", fund_id, principal.subject, body.reason)
        _audit(principal, request, "fund.delete", f"fund {fund_id}: {body.reason.strip()[:200]}")
    return {"ok": True}


@router.post("/funds/{fund_id}/restore")
async def restore_fund(fund_id: int, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        models.restore(db, "fund", fund_id)
        _audit(principal, request, "fund.restore", f"fund {fund_id}")
    return {"ok": True}


@router.delete("/funds/{fund_id}/purge")
async def purge_fund(fund_id: int, request: Request, principal: Principal = Depends(ROLES_WRITE)) -> dict:
    """Owner only: removes a test fund (or one no money moved through) and every row naming it."""
    db = _db()
    with _books(db):
        out = models.purge(db, "fund", fund_id)
        _audit(principal, request, "fund.purge", f"fund {fund_id} ({'test' if out['row']['is_test'] else 'no money'}): "
                                                 + ", ".join(f"{k} {v}" for k, v in out["removed"].items()))
    return {"ok": True, "removed": out["removed"]}


@router.post("/funds/{fund_id}/algos")
async def add_algo(fund_id: int, body: AlgoBody, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        if models.require_fund(db, fund_id).get("deleted_at"):
            raise LookupError("no such fund")
        f = models.add_algo(db, fund_id, body.algo_id, principal.subject, body.since)
        _audit(principal, request, "algo.add", f"fund {fund_id} algorithm {body.algo_id} since "
                                               f"{next(a['since'] for a in f['algos'] if a['algo_id'] == body.algo_id)}")
    return {"fund": f}


@router.delete("/funds/{fund_id}/algos/{algo_id}")
async def remove_algo(fund_id: int, algo_id: str, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        f = models.remove_algo(db, fund_id, algo_id)
        _audit(principal, request, "algo.remove", f"fund {fund_id} algorithm {algo_id}")
    return {"fund": f}


@router.get("/funds/{fund_id}/nav")
def fund_nav(fund_id: int, start: str | None = Query(None, alias="from", max_length=10),
                   end: str | None = Query(None, alias="to", max_length=10),
                   _p: Principal = Depends(READ)) -> dict:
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
                      principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    try:
        f = models.require_fund(db, fund_id)
        day = models.parse_date(body.period_end)
        if day < f["inception"] or day > models.today():
            raise FundError("period_end must be between the fund's inception and today")
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    with _books(db):
        models.add_crystallization(db, fund_id, day, principal.subject)
        b = accounting.build(db, fund_id)
        done = [e for e in b.events if e["date"] == day]
        total = sum((e["amount"] for e in done), ZERO)
        _audit(principal, request, "fees.crystallize", f"fund {fund_id} at {day}: {len(done)} account(s), {total}")
    return {"fund_id": fund_id, "period_end": day,
            "crystallized": [{"investor_id": e["investor_id"], "amount": views.f2(e["amount"])} for e in done],
            "total": views.f2(total)}


@router.get("/fees")
def fees(fund_id: int | None = None, _p: Principal = Depends(READ)) -> dict:
    db = _db()
    funds = models.list_funds(db) if fund_id is None else [models.get_fund(db, fund_id)]
    if None in funds:
        raise HTTPException(status_code=404, detail="no such fund")
    return {"funds": [{"fund_id": f["id"], "name": f["name"], "terms": f["terms"], "is_test": f["is_test"],
                       **views.fee_summary(db, accounting.build(db, f["id"]))} for f in funds]}


# ── investors ────────────────────────────────────────────────────────────────
def _with_kyc(db, inv: dict) -> dict:
    row = models.investor_row(db, inv["id"])
    st = governance.kyc_state(db, row)
    inv["kyc"] = {k: st[k] for k in ("complete", "clear", "pending_items", "override", "override_requested")}
    return inv


@router.get("/investors")
def list_investors(include_deleted: bool = False, include_test: bool = True,
                         principal: Principal = Depends(READ)) -> dict:
    db = _db()
    rows = models.list_investors(db, with_contact=governance.can(db, principal, "contact"),
                                 include_deleted=include_deleted, include_test=include_test)
    for r in rows:
        r["accounts"] = views.accounts(db, r["id"])
        r["portal"] = investors.login_status(db, r["id"])
        _with_kyc(db, r)
    return {"investors": rows, "onboarding_items": [{"key": k, "label": v} for k, v in models.ONBOARDING_ITEMS]}


@router.post("/investors")
async def create_investor(body: InvestorBody, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        if body.status == "active" and not body.is_test:
            raise FundError("a new investor starts as a prospect or onboarding: it becomes active once every KYC "
                            "item is complete (or an override is approved) and the first contribution is booked")
        inv = models.create_investor(db, principal.subject, body.name, body.type, body.contact, body.status,
                                     body.fee_exempt, body.onboarding, body.notes, is_test=body.is_test)
        _audit(principal, request, "investor.create",
               f"investor {inv['id']} ({inv['type']}{', fee exempt' if inv['fee_exempt'] else ''}"
               f"{', test' if inv['is_test'] else ''})")
        _advance(db, inv["id"], "checklist", principal, request)
    return {"investor": _with_kyc(db, models.get_investor(db, inv["id"], with_contact=True))}


@router.get("/investors/{investor_id}")
def get_investor(investor_id: int, principal: Principal = Depends(READ)) -> dict:
    db = _db()
    inv = models.get_investor(db, investor_id, with_contact=governance.can(db, principal, "contact"))
    if inv is None or inv["deleted"]:
        raise HTTPException(status_code=404, detail="no such investor")
    return {"investor": _with_kyc(db, inv), "accounts": views.accounts(db, investor_id),
            "commitments": [models.commitment_view(c)
                            for c in models.commitments(db, investor_id=investor_id, include_voided=True)],
            "transactions": [models.tx_view(t) for t in models.transactions(db, investor_id=investor_id,
                                                                             include_voided=True)],
            "statements": statements.periods(db, investor_id),
            "portal": investors.login_status(db, investor_id),
            "kyc_overrides": governance.overrides(db, investor_id),
            "security_requests": investors.security_requests(db, investor_id)}


@router.patch("/investors/{investor_id}")
async def patch_investor(investor_id: int, body: InvestorPatch, request: Request,
                         principal: Principal = Depends(KYC)) -> dict:
    """Compliance may record the checklist and notes; everything else is the books (Owner, Fund admin)."""
    db = _db()
    fields = body.model_dump(exclude_unset=True)
    if set(fields) - {"onboarding", "notes"} and not governance.can(db, principal, "books"):
        raise HTTPException(status_code=403, detail="your management role can record the KYC checklist and "
                                                    "notes only")
    with _books(db):
        row = models.require_investor(db, investor_id)
        if row.get("deleted_at"):
            raise LookupError("no such investor")
        is_test = fields.pop("is_test", None)
        # Judged as it will be: active test data that becomes a real investor is a new active investor.
        test_after = bool(row["is_test"]) if is_test is None else bool(is_test)
        real_now = bool(row["is_test"]) and not test_after
        if (fields.get("status") or row["status"]) == "active" and (row["status"] != "active" or real_now):
            new_row = {**models.investor_row(db, investor_id), "is_test": test_after}
            if fields.get("onboarding"):
                new_row = {**new_row, "onboarding": json.dumps(
                    models.clean_onboarding(fields["onboarding"], json.loads(new_row["onboarding"]),
                                            principal.subject))}
            governance.require_kyc(db, new_row, "a real investor who is active" if real_now
                                   else "making this investor active")
        inv, changed = models.update_investor(db, investor_id, principal.subject, fields, is_test=is_test)
        _audit(principal, request, "investor.update", f"investor {investor_id}: {', '.join(changed) or 'no change'}")
        if fields.get("onboarding"):
            _advance(db, investor_id, "checklist " + ",".join(sorted(fields["onboarding"])), principal, request)
    return {"investor": _with_kyc(db, models.get_investor(db, investor_id,
                                                          with_contact=governance.can(db, principal, "contact")))}


@router.delete("/investors/{investor_id}")
async def delete_investor(investor_id: int, body: ReasonBody, request: Request,
                          principal: Principal = Depends(BOOKS)) -> dict:
    """Soft delete: hidden from every list, portal access ended at once (401), the row kept."""
    db = _db()
    with _books(db):
        models.soft_delete(db, "investor", investor_id, principal.subject, body.reason)
        investors.end_sessions(db, investor_id)
        _audit(principal, request, "investor.delete", f"investor {investor_id}: {body.reason.strip()[:200]}")
    return {"ok": True}


@router.post("/investors/{investor_id}/restore")
async def restore_investor(investor_id: int, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        models.restore(db, "investor", investor_id)
        _audit(principal, request, "investor.restore", f"investor {investor_id}")
    return {"ok": True}


@router.delete("/investors/{investor_id}/purge")
async def purge_investor(investor_id: int, request: Request, principal: Principal = Depends(ROLES_WRITE)) -> dict:
    """Owner only: removes a test investor (or one no money moved for) with its login and every row."""
    db = _db()
    with _books(db):
        out = models.purge(db, "investor", investor_id)
        _audit(principal, request, "investor.purge",
               f"investor {investor_id} ({'test' if out['row']['is_test'] else 'no money'}): "
               + ", ".join(f"{k} {v}" for k, v in out["removed"].items()))
    return {"ok": True, "removed": out["removed"]}


@router.post("/investors/{investor_id}/kyc-override")
async def request_override(investor_id: int, body: ReasonBody, request: Request,
                           principal: Principal = Depends(KYC)) -> dict:
    db = _db()
    with _books(db):
        o = governance.request_override(db, investor_id, body.reason, principal.subject)
        _audit(principal, request, "kyc.override_requested", f"investor {investor_id} request #{o['id']}: "
                                                             f"{o['reason'][:200]}")
    return {"override": o}


@router.post("/investors/{investor_id}/kyc-override/{override_id}/approve")
async def approve_override(investor_id: int, override_id: int, request: Request,
                           principal: Principal = Depends(KYC_APPROVE)) -> dict:
    db = _db()
    with _books(db):
        o = governance.approve_override(db, investor_id, override_id, principal.subject)
        _audit(principal, request, "kyc.override_approved",
               f"investor {investor_id} request #{override_id} asked by {o['requested_by']}, approved by {o['approved_by']}")
        _advance(db, investor_id, "kyc override", principal, request)
    return {"override": o}


@router.delete("/investors/{investor_id}/kyc-override/{override_id}")
async def revoke_override(investor_id: int, override_id: int, request: Request,
                          principal: Principal = Depends(KYC)) -> dict:
    db = _db()
    with _books(db):
        o = governance.revoke_override(db, investor_id, override_id, principal.subject)
        _audit(principal, request, "kyc.override_withdrawn", f"investor {investor_id} request #{override_id}")
    return {"override": o}


@router.post("/investors/{investor_id}/commitments")
async def add_commitment(investor_id: int, body: CommitmentBody, request: Request,
                         principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        c = models.add_commitment(db, investor_id, body.fund_id, body.amount, body.date, principal.subject)
        _audit(principal, request, "commitment.add",
               f"investor {investor_id} fund {body.fund_id}: {c['amount']:.2f} on {c['date']}")
    return {"commitment": c}


@router.patch("/commitments/{commitment_id}")
async def amend_commitment(commitment_id: int, body: CommitmentPatch, request: Request,
                           principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        before, after = models.amend_commitment(db, commitment_id, body.amount, body.date, principal.subject)
        _audit(principal, request, "commitment.amend",
               f"#{commitment_id} investor {after['investor_id']} fund {after['fund_id']}: {before['amount']} on "
               f"{before['date']} -> {after['amount']} on {after['date']}")
    return {"commitment": models.commitment_view(after)}


@router.delete("/commitments/{commitment_id}")
async def void_commitment(commitment_id: int, body: ReasonBody, request: Request,
                          principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        r = models.void_commitment(db, commitment_id, principal.subject, body.reason)
        _audit(principal, request, "commitment.void", f"#{commitment_id} investor {r['investor_id']} fund {r['fund_id']}: "
                                                      f"{r['amount']} ({body.reason.strip()[:200]})")
    return {"ok": True}


@router.post("/investors/{investor_id}/invite")
async def invite(investor_id: int, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    with _books(db):
        if models.require_investor(db, investor_id).get("deleted_at"):
            raise LookupError("no such investor")
        out = investors.issue_invite(db, investor_id, principal.subject)
        _audit(principal, request, "investor.invite", f"investor {investor_id}: invite code issued, expires {out['expires']}")
        _advance(db, investor_id, "invite", principal, request)
    return out


@router.delete("/investors/{investor_id}/login")
async def revoke_login(investor_id: int, request: Request, principal: Principal = Depends(PARTNER_SECURITY)) -> dict:
    db = _db()
    if models.investor_row(db, investor_id) is None:
        raise HTTPException(status_code=404, detail="no such investor")
    with _books(db):
        removed = investors.revoke_login(db, investor_id)
        _audit(principal, request, "investor.revoke", f"investor {investor_id}: portal access removed")
    return {"ok": True, "removed": removed}


@router.get("/investors/{investor_id}/statement")
def statement_pdf(investor_id: int, period: str = Query(max_length=7),
                        _p: Principal = Depends(READ)) -> Response:
    db = _db()
    try:
        st = statements.statement(db, investor_id, period)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    return Response(content=statements.to_pdf(st), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="statement-{investor_id}-{period}.pdf"'})


@router.get("/statements")
def statements_list(period: str = Query(max_length=7), _p: Principal = Depends(READ)) -> dict:
    """Every investor with a capital account in a real fund gets a statement for the month,
    whatever their status; the others are listed with the reason they have none."""
    db = _db()
    try:
        return statements.roster(db, period)
    except (FundError, LookupError) as exc:
        raise _bad(exc)


# ── partner security requests ────────────────────────────────────────────────
@router.get("/security-requests")
def security_requests(_p: Principal = Depends(READ)) -> dict:
    db = _db()
    names = {i["id"]: i["name"] for i in models.list_investors(db, include_deleted=True)}
    return {"requests": [r | {"investor_name": names.get(r["investor_id"], "")}
                         for r in investors.security_requests(db)]}


@router.post("/security-requests/{request_id}")
async def decide_security_request(request_id: int, body: DecideBody, request: Request,
                                  principal: Principal = Depends(PARTNER_SECURITY)) -> dict:
    db = _db()
    with _books(db):
        r, inv = investors.decide_reset(db, request_id, body.approve, principal.subject)
        _audit(principal, request, "investor.totp_reset_" + ("approved" if body.approve else "declined"),
               f"investor {r['investor_id']} request #{request_id}"
               + (f": re-enrolment code issued, expires {inv['expires']}" if inv else ""))
    return {"ok": True, **({"code": inv["code"], "expires": inv["expires"]} if inv else {})}


# ── capital flows ────────────────────────────────────────────────────────────
@router.get("/transactions")
def list_transactions(fund_id: int | None = None, investor_id: int | None = None,
                            include_voided: bool = False, _p: Principal = Depends(READ)) -> dict:
    db = _db()
    rows = models.transactions(db, fund_id=fund_id, investor_id=investor_id, include_voided=include_voided)
    return {"transactions": [models.tx_view(t) for t in rows][::-1]}


def _check_transaction(db, body: TransactionBody) -> tuple[Decimal, str]:
    if body.type not in models.TX_TYPES:
        raise FundError("type must be one of " + ", ".join(models.TX_TYPES))
    fund = models.require_fund(db, body.fund_id)
    if fund.get("deleted_at"):
        raise FundError("this fund is deleted: restore it first")
    amount = models.parse_amount(body.amount)
    if body.type == "fee_payment":
        if body.investor_id is not None:
            raise FundError("a fee payment is the manager's: no investor")
    else:
        if body.investor_id is None:
            raise FundError("investor_id is required")
        inv = models.require_investor(db, body.investor_id)
        models.check_pairing(inv, fund)
        if body.type == "contribution" and not any(t["type"] == "contribution"
                                                   for t in models.transactions(db, investor_id=body.investor_id)):
            governance.require_kyc(db, inv, "the first contribution")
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
        if body.type in ("redemption", "distribution", "fee_payment"):
            twice = accounting.uncovered_by(db, body.fund_id, body.investor_id, add={
                "type": body.type, "investor_id": body.investor_id, "amount": amount, "date": day, "algo_id": body.algo_id})
            if twice:
                raise FundError(f"not saved: with the payouts booked already this pays out more than there is ({twice[0]})")
    elif body.algo_id:
        raise FundError("only a cash flow names an algorithm account")
    return amount, day


@router.post("/transactions")
async def add_transaction(body: TransactionBody, request: Request, principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    try:
        amount, day = _check_transaction(db, body)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
    who = f"investor {body.investor_id}" if body.investor_id is not None else "manager"
    with _books(db):
        tid = models.insert_transaction(db, body.fund_id, body.investor_id, body.type, amount, day, body.note,
                                        body.algo_id, principal.subject)
        _audit(principal, request, f"tx.{body.type}", f"#{tid} fund {body.fund_id} {who}: {amount} on {day}"
                                                      + (f" ({body.algo_id})" if body.algo_id else ""))
        _advance(db, body.investor_id, body.type, principal, request)
    rows = models.transactions(db, fund_id=body.fund_id)
    return {"transaction": models.tx_view(next(t for t in rows if t["id"] == tid))}


def _money_still_needed(db, tx_id: int) -> None:
    """A contribution is not taken out of the books from under what was paid out of it."""
    t = next((t for t in models.transactions(db) if t["id"] == tx_id), None)
    if t is None or t["type"] != "contribution":
        return
    left = accounting.uncovered_by(db, t["fund_id"], t["investor_id"], void=tx_id)
    if left:
        raise _bad(FundError(f"not voided: money was paid out of this contribution ({left[0]}). Void that payout first"))


@router.delete("/transactions/{tx_id}")
async def void_transaction(tx_id: int, request: Request, body: ReasonBody | None = None,
                           principal: Principal = Depends(BOOKS)) -> dict:
    db = _db()
    reason = (body.reason if body else "").strip()
    _money_still_needed(db, tx_id)
    with _books(db):
        r = models.void_transaction(db, tx_id, principal.subject, reason)
        _audit(principal, request, "tx.void", f"#{tx_id} fund {r['fund_id']} {r['type']} {r['amount']} on {r['date']}"
                                              + (f" ({reason[:200]})" if reason else ""))
    return {"ok": True}


@router.delete("/transactions/{tx_id}/record")
async def delete_transaction(tx_id: int, body: ReasonBody, request: Request,
                             principal: Principal = Depends(BOOKS)) -> dict:
    """Soft-deletes a voided transaction (or one in a test fund): hidden from every list, row kept."""
    db = _db()
    with _books(db):
        r = models.delete_transaction(db, tx_id, principal.subject, body.reason)
        _audit(principal, request, "tx.delete", f"#{tx_id} fund {r['fund_id']} {r['type']} {r['amount']} on {r['date']} "
                                                f"({body.reason.strip()[:200]})")
    return {"ok": True}


# ── letters ──────────────────────────────────────────────────────────────────
@router.get("/updates")
def list_updates(_p: Principal = Depends(READ)) -> dict:
    return {"updates": models.updates(_db())}


def _letter_to(u: dict) -> str:
    return (f"investor {u['investor_id']}" if u.get("investor_id") else
            f"fund {u['fund_id']}" if u.get("fund_id") else "all")


@router.post("/updates")
async def add_update(body: UpdateBody, request: Request, principal: Principal = Depends(LETTERS)) -> dict:
    """A draft: nothing reaches a partner until compliance approves it."""
    db = _db()
    with _books(db):
        u = models.add_update(db, body.title, body.body, body.fund_id, body.date, principal.subject,
                              investor_id=body.investor_id)
        _audit(principal, request, "update.add", f"letter {u['id']} draft to {_letter_to(u)} dated {u['date']}")
    return {"update": u}


@router.patch("/updates/{letter_id}")
async def edit_update(letter_id: int, body: UpdatePatch, request: Request,
                      principal: Principal = Depends(LETTERS)) -> dict:
    db = _db()
    with _books(db):
        u, changed = models.edit_update(db, letter_id, principal.subject, body.model_dump(exclude_unset=True))
        _audit(principal, request, "update.edit", f"letter {letter_id}: {', '.join(changed) or 'no change'} (back to draft)")
    return {"update": u}


@router.post("/updates/{letter_id}/submit")
async def submit_update(letter_id: int, request: Request, principal: Principal = Depends(LETTERS)) -> dict:
    db = _db()
    with _books(db):
        u = models.submit_update(db, letter_id, principal.subject)
        _audit(principal, request, "update.submit", f"letter {letter_id} sent for compliance approval")
    return {"update": u}


@router.post("/updates/{letter_id}/approve")
async def approve_update(letter_id: int, request: Request, principal: Principal = Depends(LETTERS_APPROVE)) -> dict:
    db = _db()
    with _books(db):
        u = models.approve_update(db, letter_id, principal.subject)
        _audit(principal, request, "update.approve", f"letter {letter_id} by {u['created_by']} approved and published to "
                                                     f"{_letter_to(u)}")
    return {"update": u}


@router.post("/updates/{letter_id}/unpublish")
async def unpublish_update(letter_id: int, request: Request, principal: Principal = Depends(LETTERS)) -> dict:
    db = _db()
    with _books(db):
        u = models.unpublish_update(db, letter_id, principal.subject)
        _audit(principal, request, "update.unpublish", f"letter {letter_id} withdrawn from the portal")
    return {"update": u}


@router.delete("/updates/{letter_id}")
async def delete_update(letter_id: int, body: ReasonBody, request: Request,
                        principal: Principal = Depends(LETTERS)) -> dict:
    db = _db()
    with _books(db):
        models.delete_update(db, letter_id, principal.subject, body.reason)
        _audit(principal, request, "update.delete", f"letter {letter_id}: {body.reason.strip()[:200]}")
    return {"ok": True}


# ── roles and the audit trail ────────────────────────────────────────────────
@router.get("/roles")
def list_roles(_p: Principal = Depends(ROLES_READ)) -> dict:
    return {"roles": governance.list_roles(_db()),
            "available": [{"role": r, "label": governance.ROLE_LABEL[r]} for r in governance.ROLES]}


@router.post("/roles/{subject}")
async def set_role(subject: str, body: RoleBody, request: Request, principal: Principal = Depends(ROLES_WRITE)) -> dict:
    db = _db()
    with _books(db):
        governance.grant(db, subject, body.role, principal.subject)
        _audit(principal, request, "role.grant", f"{subject}: {body.role}")
    return {"roles": governance.list_roles(db)}


@router.get("/audit")
def audit_trail(limit: int = Query(200, ge=1, le=1000), _p: Principal = Depends(AUDIT)) -> dict:
    """The control center's own entries in the audit log (fund.* and partner sign-in events)."""
    db = _db()
    with db.conn() as c:
        rows = c.execute("SELECT ts, actor, action, detail FROM audit_log WHERE action LIKE 'fund.%' "
                         "OR action LIKE 'investor.%' ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return {"entries": [dict(r) for r in rows]}


# ── analytics ────────────────────────────────────────────────────────────────
@router.get("/analytics")
def get_analytics(scope: str = Query("firm", max_length=100),
                        start: str | None = Query(None, alias="from", max_length=10),
                        end: str | None = Query(None, alias="to", max_length=10),
                        rf: float = Query(0.0, ge=0.0, le=1.0), basis: str = Query("gross", pattern="^(gross|net)$"),
                        _p: Principal = Depends(READ)) -> dict:
    db = _db()
    try:
        start = models.parse_date(start) if start else None
        end = models.parse_date(end) if end else None
        return analytics.analyse(db, scope, start, end, rf=rf, basis=basis)
    except (FundError, LookupError) as exc:
        raise _bad(exc)
