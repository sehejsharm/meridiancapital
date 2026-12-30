from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import audit as audit_log
from app import ledger
from app.deps import ctx, system_status
from app.log_redact import redact_events
from app.program_status import live_snapshot_key
from app.params import AlgoId, Day
from app.security import Principal, can_read_raw_logs, client_ip, require_auth, require_owner_step_up
from engine.clock import now_ist
from shared import event_types
from shared.db import DEFAULT_ALGO, snapshot_key

router = APIRouter(prefix="/api", tags=["data"], dependencies=[Depends(require_auth)])

# The reads below that walk many rows (trades, the day's curve, a replay, the journal) are plain
# `def`: FastAPI runs them on its worker threads, so a slow one never holds up the live feed or
# another request. The database opens a connection per call and is safe across threads.


# /status and /snapshot build the system status (every algorithm's supervisor, the banner alerts:
# database reads). The dashboard reads /snapshot every 1.5 s while its socket is down, so these are
# plain `def` too: on the event loop they held up the live feed for every other dashboard.
@router.get("/status")
def status() -> dict:
    c = ctx()
    return system_status(c.db, c.sup, c.sched, c.fleet)


@router.get("/snapshot")
def snapshot(algo: AlgoId | None = None) -> dict:
    """The desk's snapshot, or with ``algo`` that algorithm's own (its own desk)."""
    from shared.db import snapshot_key

    c = ctx()
    key = snapshot_key(algo) if algo else live_snapshot_key(c.db, c.fleet)
    return {
        "snapshot": c.db.kv_get(key, None),
        "status": system_status(c.db, c.sup, c.sched, c.fleet),
    }


@router.get("/trades")
def trades(
    limit: int = Query(200, ge=1, le=1000),
    session_date: str | None = None,
    algo: AlgoId | None = None,
    summary: bool = Query(True, description="false: the rows only, without the headline figures and the reconciliation"),
) -> dict:
    """Every trade (or one algorithm's, for its own desk), with Angel's own charges and net beside the recorded ones;
    the headline figures are over real-money trades, from Angel's numbers.

    ``summary=false`` (the Desk's recent trades, every 30 seconds) leaves out ``stats`` and ``reconciliation``:
    they reconcile every trade ever made (5,000 at most) once there are more trades than the rows asked for.
    A year in, 80 rows took 20-29 ms with them and take 6 ms without (measured 20 Dec 2026)."""
    c = ctx()
    picked = c.db.trades(limit=limit, session_date=session_date, algo_id=algo)
    # A day's Angel charges are worked out over all of that day's trades. If the
    # limit cut through the oldest day shown, that day is reconciled whole and
    # only the trades asked for are returned; otherwise its charges were spread
    # over the trades that happened to make the cut.
    whole = list(picked)
    if session_date is None and len(picked) == limit:
        oldest = min((t.get("session_date") or "" for t in picked), default="")
        if oldest:
            have = {t.get("id") for t in picked}
            whole += [t for t in c.db.trades(limit=1000, session_date=oldest, algo_id=algo) if t.get("id") not in have]
    wanted = {t.get("id") for t in picked}
    rows = [t for t in ledger.reconcile(c.db, whole) if t.get("id") in wanted]
    every = None
    if summary:
        every = rows if session_date is None and len(rows) < limit else ledger.reconcile(c.db, c.db.trades(limit=5000, algo_id=algo))
    # Newest first by when the trade was placed: a trade imported late (a
    # program's log read after a restart) is not a newer trade.
    rows.sort(key=lambda t: (t.get("entry_ts") or t.get("exit_ts") or "").replace(" ", "T"), reverse=True)
    from app import trade_greeks

    for t in rows:                       # delta and IV at entry, delta at exit, for the blotter's columns
        t["greeks"] = trade_greeks.brief(c.db, t)
    if every is None:
        return {"trades": rows}
    # What the headline's figures were matched against (Angel's ledger per day, the
    # program's money log per trade, the after-close trade-book check) and when.
    return {"trades": rows, "stats": ledger.stats(every), "reconciliation": ledger.reconciliation_summary(c.db, every)}


# A collapsed read with no dates is over the last month: grouping walks every matching line.
GROUP_DEFAULT_DAYS = 30


@router.get("/events")
def events(
    limit: int = Query(200, ge=1, le=1000),
    after_id: int | None = None,
    before_id: int | None = Query(None, ge=1),
    level: list[str] | None = Query(None),
    severity: list[str] | None = Query(None),
    type: list[str] | None = Query(None, max_length=40),  # noqa: A002 (the query parameter's name)
    algo: AlgoId | None = None,
    day: Day | None = None,
    date_from: Day | None = None,
    date_to: Day | None = None,
    q: str | None = Query(None, max_length=200),
    fp: str | None = Query(None, pattern=r"^[0-9a-f]{16}$"),
    group: bool = False,
    raw: bool = False,
    principal: Principal = Depends(require_auth),
) -> dict:
    """The journal, filtered and paged.

    Filters: ``algo`` (or ``system`` for desk-wide events), ``day`` or ``date_from``/``date_to`` (IST, inclusive),
    ``severity`` (or ``level``), ``type`` (``order.rejected``, or a whole area: ``order``), ``q`` (text) and
    ``fp`` (one collapsed group's lines). Paging: pass the last page's ``next_cursor`` as ``before_id``.
    ``group=1`` collapses repeats (same type and message within an algorithm's day) into one row with
    ``count``, ``first_ts`` and ``last_ts``. ``raw=1`` serves lines as stored, without the redaction pass, to an
    account ``can_read_raw_logs`` allows (others get the redacted lines, ``raw: false``)."""
    db = ctx().db
    levels = [*(level or []), *(severity or [])] or None
    show_raw = raw and can_read_raw_logs(principal)
    text = (q or "").strip() or None
    if group:
        if not (day or date_from or date_to):
            date_from = (now_ist().date() - timedelta(days=GROUP_DEFAULT_DAYS)).isoformat()
        rows = db.event_groups(limit=limit, before_id=before_id, levels=levels, algo_id=algo, day=day,
                               date_from=date_from, date_to=date_to, types=type, text=text)
    else:
        rows = db.events(limit=limit, after_id=after_id, before_id=before_id, levels=levels, algo_id=algo, day=day,
                         date_from=date_from, date_to=date_to, types=type, text=text, fp=fp)
    next_cursor = min((int(r["id"]) for r in rows), default=None) if len(rows) >= limit else None
    for r in rows:
        if not r.get("type"):  # a line from before types, not yet backfilled
            r["type"] = event_types.infer_type(r.get("level") or "info", r.get("source") or "", r.get("message") or "")
    if not show_raw:
        # Shown on screen: anything shaped like a credential or an address is blanked (app/log_redact.py).
        rows = redact_events(rows)
        if text:
            # A search must not find what the screen hides (an old row's IP, say): match the redacted text.
            rows = [r for r in rows if text.lower() in str(r.get("message") or "").lower()]
    return {"events": rows, "next_cursor": next_cursor, "raw": show_raw, "grouped": group,
            "date_from": date_from if group else None}


@router.get("/events/types")
def event_type_list() -> dict:
    """The journal's event types and the severity each carries (shared/event_types.py)."""
    return {"types": [{"type": t, "severity": s} for t, s in event_types.SEVERITY.items()],
            "levels": list(event_types.LEVELS)}


@router.get("/equity")
def equity(
    session_date: str | None = None,
    limit: int = Query(1000, ge=1, le=5000),
    daily: bool = True,
    algo: AlgoId | None = None,
) -> dict:
    """One session's marks for the day's chart, and the real-money account's closing balances.

    A day with a run on paper and one on real money has two accounts: the marks are those of the account it ended on, and
    ``paper`` says which that was. They were one line through both, which jumped from one balance to the other."""
    c = ctx()
    today = now_ist().strftime("%Y-%m-%d")
    mark = c.db.last_equity_mark(algo, session_date or today)
    if mark is None and not session_date:
        # Before today's first mark (or on a day off) the chart shows the last
        # session it has, labelled as such, rather than an empty box.
        mark = c.db.last_equity_mark(algo)
    day, paper = mark or (session_date or today, False)
    curve = c.db.equity_curve(limit=limit, session_date=day, algo_id=algo, paper=paper) if mark else []
    return {
        "intraday": curve,
        "session_date": day,
        "recorded": day != today,
        "paper": paper,
        # The deck shows only the day's curve and asks for this off.
        "daily": _daily_balances(c, today) if daily else [],
    }


def _daily_balances(c, today: str) -> list[dict]:
    """Closing balance at Angel for each session of the real-money algorithm:
    the next morning's opening balance, and today's live trading balance."""
    algo = ledger.live_algo(c.db)
    if algo is None:
        return []
    snap = c.db.kv_get(snapshot_key(algo), None) or {}
    money = ((snap.get("account") or {}).get("money") or {})
    # Started on paper after a real-money run today, its balance now is the paper account's.
    real = (snap.get("engine") or {}).get("mode") != "paper"
    live_balance = (money.get("balance")
                    if real and snap.get("position") is None and str(snap.get("ts") or "")[:10] == today else None)
    return ledger.closing_balances(c.db, algo, live_balance=live_balance, today=today)


@router.get("/reports/eod")
def eod_report(date: str | None = None, algo: AlgoId | None = None) -> dict:
    db = ctx().db
    if not algo:
        key = f"report:eod:{date}" if date else "report:eod:latest"
        return {"report": db.kv_get(key, None)}
    key = f"report:eod:{date}:{algo}" if date else f"report:eod:latest:{algo}"
    report = db.kv_get(key, None)
    if report is None and algo == DEFAULT_ALGO:
        # The built-in's reports from before they were kept per algorithm.
        report = db.kv_get(f"report:eod:{date}" if date else "report:eod:latest", None)
    return {"report": report}


@router.get("/runs")
def runs(
    limit: int = Query(25, ge=1, le=200), algo: AlgoId | None = None
) -> dict:
    return {"runs": ctx().db.recent_runs(limit, algo_id=algo)}


@router.get("/commands")
def commands(
    limit: int = Query(50, ge=1, le=200), algo: AlgoId | None = None
) -> dict:
    return {"commands": ctx().db.recent_commands(limit, algo_id=algo)}


@router.get("/audit")
def audit(
    limit: int = Query(100, ge=1, le=500),
    actor: str | None = Query(None, max_length=64),
    action: str | None = Query(None, max_length=80),
    algo_id: AlgoId | None = None,
    before_id: int | None = Query(None, ge=1),
    _p: Principal = Depends(require_auth),
) -> dict:
    """Newest first, filtered and paged (``before_id`` = the last page's ``next_before_id``).
    ``entries`` is the same list under the name the dashboard read before."""
    out = audit_log.query(ctx().db, limit, actor=actor, action=action, algo_id=algo_id, before_id=before_id)
    return {**out, "entries": out["rows"]}


@router.get("/audit/verify")
def audit_verify(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """Walk the hash chain (shared/audit_chain.py): ``ok`` false names the first rows that were
    edited, removed or cut off. ``head`` is worth copying somewhere outside this machine."""
    out = audit_log.verify(ctx().db)
    if not out["ok"]:
        ctx().db.add_event("critical", f"audit log: the hash chain does not verify ({len(out['problems'])} "
                                       f"problem(s), first at entry #{out['problems'][0]['id']})", source="api")
    return {**out, "retention_days": audit_log.retention_days(ctx().db)}


@router.get("/audit.csv")
def audit_csv(
    request: Request,
    actor: str | None = Query(None, max_length=64),
    action: str | None = Query(None, max_length=80),
    algo_id: AlgoId | None = None,
    principal: Principal = Depends(require_auth),
) -> Response:
    """The whole log, oldest first, with each entry's chain fields, for an auditor or a SIEM."""
    db = ctx().db
    body = "".join(audit_log.export_csv(db, actor=actor, action=action, algo_id=algo_id))
    db.audit(principal.subject, "audit.exported",
             ", ".join(f"{k}={v}" for k, v in (("actor", actor), ("action", action), ("algo", algo_id)) if v)
             or "everything", client_ip(request))
    stamp = now_ist().strftime("%Y%m%d-%H%M")
    return Response(content=body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="meridian-audit-{stamp}.csv"'})


class RetentionRequest(BaseModel):
    # None or 0: keep everything (the default, until the owner decides: D7).
    days: int | None = Field(default=None, ge=0, le=audit_log.MAX_RETENTION_DAYS)


@router.get("/audit/retention")
def audit_retention(_p: Principal = Depends(require_auth)) -> dict:
    return {"days": audit_log.retention_days(ctx().db), "min_days": audit_log.MIN_RETENTION_DAYS}


@router.post("/audit/retention")
def set_audit_retention(body: RetentionRequest, request: Request,
                        principal: Principal = Depends(require_owner_step_up)) -> dict:
    db = ctx().db
    before = audit_log.retention_days(db)
    try:
        days = audit_log.set_retention_days(db, body.days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    db.audit(principal.subject, "audit.retention",
             f"{before or 'keep everything'} → {days or 'keep everything'}", client_ip(request))
    return {"days": days, "min_days": audit_log.MIN_RETENTION_DAYS}


class PresentationRequest(BaseModel):
    on: bool


@router.post("/audit/presentation")
async def presentation(body: PresentationRequest, request: Request,
                       principal: Principal = Depends(require_auth)) -> dict:
    """The dashboard went into, or came out of, presentation mode."""
    action = "presentation.on" if body.on else "presentation.off"
    ctx().db.audit(principal.subject, action, "", client_ip(request))
    return {"ok": True}


@router.get("/replay")
def replay(
    day: Day | None = None,
    algo: AlgoId | None = None,
) -> dict:
    """One past session for replay: the index, the P&L samples, the trades and the journal."""
    from app import replay as rp

    return rp.session(ctx().db, day, algo)
