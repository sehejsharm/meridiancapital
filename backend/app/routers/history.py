"""Recorded history: each trade's stored price path, the market-data chain, and imported backtests.

Reads are open to every signed-in account. Importing or deleting a backtest is the owner's,
with the password step-up, like every other owner write. Nothing here reaches a program.
"""

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app import backtests, trade_paths
from app.deps import ctx
from app.params import AlgoId
from app.security import Principal, client_ip, require_auth, require_owner_step_up

router = APIRouter(prefix="/api", tags=["history"], dependencies=[Depends(require_auth)])


# ── trade paths ──────────────────────────────────────────────────────────────

@router.get("/trades/paths/coverage")
def trade_path_coverage() -> dict:
    """How many closed trades have a stored path, and from which sources."""
    return trade_paths.coverage_summary(ctx().db)


@router.get("/trades/{trade_id}/path")
def trade_path(trade_id: int) -> dict:
    """One trade's stored price path: the option from entry to exit, NIFTY over the same window,
    and the contract's minutes after the exit when they were kept. Captured now if missing."""
    db = ctx().db
    trade = db.trade_by_id(trade_id)
    if trade is None:
        raise HTTPException(status_code=404, detail="no such trade")
    if not trade.get("exit_ts"):
        return {"trade_id": trade_id, "open": True, "path": None,
                "note": "The trade is still open: its path is stored when it closes."}
    path = trade_paths.path_or_capture(db, trade)
    return {"trade_id": trade_id, "open": False, "path": path,
            "trade": {k: trade.get(k) for k in ("id", "algo_id", "session_date", "entry_ts", "exit_ts", "tsym",
                                                "side", "strike", "expiry", "entry_prem", "exit_prem", "qty",
                                                "reason", "mode")}}


@router.get("/marketdata/providers")
def marketdata_providers() -> dict:
    """The market-data chain in the order it is asked."""
    from app import marketdata

    return {"chain": marketdata.describe(), "public_fallback": marketdata.public_fallback_enabled()}


# ── backtests ────────────────────────────────────────────────────────────────

class BacktestImport(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    source_note: str = Field(default="", max_length=500)
    format: Literal["auto", "csv", "json"] = "auto"
    content: str = Field(min_length=1, max_length=backtests.MAX_BYTES)
    dry_run: bool = True


@router.get("/backtests")
def backtest_list() -> dict:
    return {"backtests": backtests.listing(ctx().db)}


@router.get("/backtests/{backtest_id}")
def backtest_one(backtest_id: int) -> dict:
    bt = backtests.get(ctx().db, backtest_id)
    if bt is None:
        raise HTTPException(status_code=404, detail="no such backtest")
    return bt


@router.get("/backtests/{backtest_id}/compare")
def backtest_compare(backtest_id: int, algo: AlgoId | None = None) -> dict:
    """Real-money trades against the backtest, day by day."""
    out = backtests.compare(ctx().db, backtest_id, algo)
    if out is None:
        raise HTTPException(status_code=404, detail="no such backtest")
    return out


@router.post("/backtests")
async def backtest_import(body: BacktestImport, request: Request,
                          principal: Principal = Depends(require_owner_step_up)) -> dict:
    """Check a backtest file and, unless ``dry_run``, store it. Stored only with no errors."""
    db = ctx().db
    try:
        pv = await asyncio.to_thread(backtests.preview, body.content, body.format)
    except backtests.ImportRefused as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    trades = pv.pop("_trades")
    name, note = body.name.strip(), body.source_note.strip()
    if not name:
        raise HTTPException(status_code=400, detail="give the backtest a name")
    dup = backtests.find_sha(db, pv["sha256"])
    pv["duplicate_of"] = dup
    if body.dry_run:
        return {**pv, "stored": False}
    if not pv["ok"]:
        raise HTTPException(status_code=400, detail=f"{pv['error_count']} error(s): fix them and import again")
    if dup:
        raise HTTPException(status_code=409, detail=f"this file is already imported as \"{dup['name']}\"")
    bid = backtests.save(db, name, note, pv["format"], pv["sha256"], trades, principal.subject)
    db.audit(principal.subject, "backtest.import",
             f"#{bid} {name}: {len(trades)} trades {pv['summary']['first_day']} to {pv['summary']['last_day']}",
             client_ip(request))
    return {**pv, "stored": True, "id": bid}


@router.delete("/backtests/{backtest_id}")
async def backtest_delete(backtest_id: int, request: Request,
                          principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = ctx().db
    bt = backtests.get(db, backtest_id)
    if bt is None or not backtests.delete(db, backtest_id):
        raise HTTPException(status_code=404, detail="no such backtest")
    db.audit(principal.subject, "backtest.delete", f"#{backtest_id} {bt['name']}", client_ip(request))
    return {"ok": True}
