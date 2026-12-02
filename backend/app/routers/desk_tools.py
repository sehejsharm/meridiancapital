"""The desk's own tools: saved views, trade reviews, the alert centre, the pre-market checklist
and the week-ahead planner.

Every route here reads or writes annotations only (app/saved_views.py, app/trade_reviews.py,
app/alert_centre.py, app/premarket.py). None of them starts, stops, halts or configures an
algorithm, touches a kill switch, or changes a trade's figures. Writes are audited.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app import alert_centre, premarket, saved_views, trade_reviews
from app.deps import ctx
from app.security import Principal, client_ip, require_auth

router = APIRouter(prefix="/api", tags=["desk-tools"], dependencies=[Depends(require_auth)])

_DATE = r"^\d{4}-\d{2}-\d{2}$"


# ── saved views ──────────────────────────────────────────────────────────────
class ViewRequest(BaseModel):
    page: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=80)
    filters: dict = Field(default_factory=dict)


@router.get("/views")
def list_views(page: str | None = Query(None, max_length=20), scope: str = Query("mine", pattern="^(mine|all)$"),
               principal: Principal = Depends(require_auth)) -> dict:
    """This account's saved views (the owner may ask for everyone's with ``scope=all``)."""
    everyone = scope == "all" and principal.has_owner_powers
    return {"views": saved_views.list_views(ctx().db, principal.subject, page, everyone=everyone),
            "pages": list(saved_views.PAGES)}


@router.post("/views")
def save_view(body: ViewRequest, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    try:
        view = saved_views.save(db, principal.subject, body.page, body.name, body.filters)
    except saved_views.ViewError as e:
        raise HTTPException(status_code=400, detail=str(e))
    db.audit(principal.subject, "view.save", f"{view['page']}: {view['name']}", client_ip(request))
    return {"view": view}


@router.delete("/views/{view_id}")
def delete_view(view_id: int, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    view = saved_views.get(db, view_id)
    if view is None:
        raise HTTPException(status_code=404, detail="no such view")
    if view["operator"].lower() != principal.subject.lower() and not principal.has_owner_powers:
        # Another operator's view reads as absent: no way to learn what others saved.
        raise HTTPException(status_code=404, detail="no such view")
    saved_views.delete(db, view_id)
    db.audit(principal.subject, "view.delete", f"{view['page']}: {view['name']} ({view['operator']})",
             client_ip(request))
    return {"ok": True}


# ── trade notes, tags and review ─────────────────────────────────────────────
class ReviewRequest(BaseModel):
    note: str = Field(default="", max_length=trade_reviews.MAX_NOTE + 100)
    tags: list[str] = Field(default_factory=list, max_length=40)
    followed_plan: bool | None = None
    exit_per_rules: bool | None = None
    mistakes: list[str] = Field(default_factory=list, max_length=40)
    version: int | None = Field(default=None, ge=0)


@router.get("/trade-reviews")
def list_reviews() -> dict:
    """Every review, by trade id, with the tags in use (for the Blotter's tag filter)."""
    reviews = trade_reviews.all_reviews(ctx().db)
    return {"reviews": {str(k): v for k, v in reviews.items()}, "tags": trade_reviews.tag_counts(reviews),
            "mistakes": list(trade_reviews.MISTAKES)}


@router.get("/trades/{trade_id}/review")
def get_review(trade_id: int, principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    t = trade_reviews.trade(db, trade_id)
    if t is None:
        raise HTTPException(status_code=404, detail="no such trade")
    review = trade_reviews.get(db, trade_id)
    return {"review": review, "history": trade_reviews.history(db, trade_id), "closed": bool(t.get("exit_ts")),
            "can_edit": bool(t.get("exit_ts")) and trade_reviews.can_edit(review, principal.subject,
                                                                          principal.has_owner_powers),
            "mistakes": list(trade_reviews.MISTAKES)}


@router.post("/trades/{trade_id}/review")
def put_review(trade_id: int, body: ReviewRequest, request: Request,
               principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    t = trade_reviews.trade(db, trade_id)
    if t is None:
        raise HTTPException(status_code=404, detail="no such trade")
    if not t.get("exit_ts"):
        raise HTTPException(status_code=409, detail="a trade is reviewed once it has closed")
    try:
        review = trade_reviews.save(db, trade_id, principal.subject, principal.has_owner_powers, body.model_dump())
    except trade_reviews.ReviewError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except trade_reviews.ReviewForbidden as e:
        raise HTTPException(status_code=403, detail=str(e))
    except trade_reviews.ReviewConflict as e:
        raise HTTPException(status_code=409, detail=str(e))
    db.audit(principal.subject, "trade.review",
             f"trade {trade_id} v{review['version']}: note {len(review['note'])} chars, "
             f"tags {','.join(review['tags']) or '-'}, mistakes {','.join(review['mistakes']) or '-'}",
             client_ip(request), algo_id=t.get("algo_id"))
    return {"review": review, "history": trade_reviews.history(db, trade_id)}


# ── the alert centre ─────────────────────────────────────────────────────────
class AlertAckRequest(BaseModel):
    key: str = Field(min_length=1, max_length=300)
    note: str = Field(default="", max_length=alert_centre.MAX_NOTE + 100)


@router.get("/alerts")
async def list_alerts(
    days: int = Query(alert_centre.DEFAULT_DAYS, ge=1, le=alert_centre.MAX_DAYS),
    source: str | None = Query(None, pattern="^(reliability|upkeep|journal|reconciliation|reminders)$"),
    level: str | None = Query(None, pattern="^(critical|warn)$"),
    state: str = Query("open", pattern="^(open|acked|all)$"),
) -> dict:
    items = await asyncio.to_thread(alert_centre.collect, ctx().db, days)
    return {"days": days, **alert_centre.view(items, source, level, state)}


@router.get("/alerts/count")
async def alert_count() -> dict:
    """Unacknowledged alerts over the last week: the header's badge."""
    return await asyncio.to_thread(alert_centre.open_count, ctx().db)


@router.post("/alerts/ack")
async def ack_alert(body: AlertAckRequest, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """Record that an alert was seen. A note only: nothing about trading changes."""
    db = ctx().db
    try:
        found = await asyncio.to_thread(alert_centre.acknowledge, db, body.key, principal.subject, body.note)
    except KeyError:
        raise HTTPException(status_code=404, detail="no such alert (it may have cleared)")
    db.audit(principal.subject, "alert.ack", f"{body.key}" + (f" — {body.note[:120]}" if body.note else ""),
             client_ip(request), algo_id=found.get("algo_id"))
    return {"ok": True, "count": await asyncio.to_thread(alert_centre.open_count, db)}


# ── the pre-market checklist and the week ahead ──────────────────────────────
class TickRequest(BaseModel):
    day: str | None = Field(default=None, pattern=_DATE)
    item: str = Field(min_length=1, max_length=40)
    checked: bool
    note: str = Field(default="", max_length=premarket.MAX_NOTE + 100)


class PlannerNoteRequest(BaseModel):
    day: str = Field(pattern=_DATE)
    note: str = Field(default="", max_length=premarket.MAX_NOTE + 100)


@router.get("/premarket")
def get_checklist(day: str | None = Query(None, pattern=_DATE)) -> dict:
    try:
        return premarket.checklist(ctx().db, day)
    except premarket.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/premarket/tick")
def tick(body: TickRequest, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    try:
        out = premarket.tick(db, body.day, body.item, body.checked, principal.subject, body.note)
    except premarket.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))
    db.audit(principal.subject, "premarket.tick", f"{out['day']} {body.item} {'on' if body.checked else 'off'}",
             client_ip(request))
    return out


@router.get("/planner/week")
def get_week(start: str | None = Query(None, pattern=_DATE), days: int = Query(7, ge=1, le=14)) -> dict:
    try:
        return premarket.week(ctx().db, start, days)
    except premarket.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.post("/planner/notes")
def planner_note(body: PlannerNoteRequest, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    try:
        note = premarket.set_note(db, body.day, body.note, principal.subject)
    except premarket.PlanError as e:
        raise HTTPException(status_code=400, detail=str(e))
    db.audit(principal.subject, "planner.note", f"{body.day} {'set' if note else 'cleared'}", client_ip(request))
    return {"note": note}
