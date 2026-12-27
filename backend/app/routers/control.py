"""Operator control surface.

What can lose real money when it is triggered by accident asks for more than a click:
selling and the emergency stop for an exact phrase that the UI does not prefill,
switching to LIVE for a confirmation and the password again. Everything here is
written to the audit log with the caller's IP before it takes effect.

What stops or sells is given even when nothing can be written (_told, app/late.py):
with the server's disk full its records wait, and the answer says so. Everything
that starts something or adds risk is refused then.
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field, field_validator

from app import exit_settings, late, program_config, program_control, rbac, special_sessions, trade_watch
from app.config import settings
from app.deps import ctx
from app.security import Principal, client_ip, require_auth, require_owner, require_owner_step_up, step_up
from engine.clock import now_ist
from shared.nse_holidays import YEARS_COVERED

router = APIRouter(prefix="/api/control", tags=["control"], dependencies=[Depends(require_auth)])

FLATTEN_PHRASE = "FLATTEN"
NUKE_PHRASE = "NUKE ALL"

# How long the engines get to claim and act on their exit before being killed.
NUKE_DRAIN_SEC = 3.0
# How much later than the ones on real money the programs on paper are told: enough that a busy server
# cannot swap the two, and nothing of theirs is at Angel.
NUKE_PAPER_LATER_SEC = 0.2


def _audit(request: Request, principal: Principal, action: str, detail: str = "") -> None:
    """Written under the signed-in account; an entry whose detail leads with an
    algorithm's id is filed against that algorithm too."""
    from app import audit as audit_log

    db = ctx().db
    db.audit(principal.subject, action, detail, client_ip(request), algo_id=audit_log.algo_from_detail(db, detail))


async def _told(request: Request, principal: Principal, action: str, detail: str = "") -> None:
    """_audit() for what stops or sells: it never holds that up, and never makes it fail."""
    from app import audit as audit_log

    db = ctx().db
    await asyncio.to_thread(late.audit, db, principal.subject, action, detail, client_ip(request),
                            algo_id=audit_log.algo_from_detail(db, detail))


async def _say(level: str, message: str, algo_id: str | None = None) -> None:
    """The journal line of what stops or sells, on the same terms."""
    about = {"algo_id": algo_id} if algo_id else {}
    await asyncio.to_thread(late.event, ctx().db, level, message, source="api", **about)


def _control_file(write, *args) -> None:
    """Tell a running program something through its control file. 503 when the file cannot be written, saying
    what still works: a stop needs no file."""
    try:
        write(*args)
    except OSError as e:
        raise HTTPException(status_code=503, detail=(
            f"the server could not write this for the program ({e.strerror or e}), so nothing has changed. "
            f"Flatten and Emergency stop still work: they need no file. Free some space on the server.")) from e


class StopRequest(BaseModel):
    force: bool = False
    reason: str = Field(default="operator stop", max_length=200)


class ModeRequest(BaseModel):
    mode: str
    # The dashboard asks before switching to real money; this is that answer.
    confirm: bool = False

    @field_validator("mode")
    @classmethod
    def _mode_valid(cls, v: str) -> str:
        if v not in ("paper", "live"):
            raise ValueError("mode must be 'paper' or 'live'")
        return v


class ConfirmRequest(BaseModel):
    confirm: str = ""
    # Which engine: omitted or the built-in's id acts on the built-in; an
    # uploaded program's id acts on that program (Option A, below).
    algo_id: str | None = Field(default=None, max_length=80)


class TargetRequest(BaseModel):
    algo_id: str | None = Field(default=None, max_length=80)


class ScheduleRequest(BaseModel):
    enabled: bool


class ResumeRequest(BaseModel):
    week: bool = False
    algo_id: str | None = Field(default=None, max_length=80)


class SpecialSessionRequest(BaseModel):
    day: str
    open: str
    close: str
    label: str = Field(default="Special session", max_length=80)


class HolidayRequest(BaseModel):
    day: str
    label: str = Field(default="", max_length=80)

    @field_validator("day")
    @classmethod
    def _day_valid(cls, v: str) -> str:
        return special_sessions.calendar_day(v)


# ── engine process ───────────────────────────────────────────────────────────
@router.post("/engine/start")
async def engine_start(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    c = ctx()
    _audit(request, principal, "engine.start")
    c.sup.hold_for_today(False)
    # Through the fleet, which refuses a second algorithm on real money.
    res = await asyncio.to_thread(c.fleet.start, c.sup.algo_id, trigger=f"manual:{principal.subject}")
    if not res.get("ok"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=res.get("detail"))
    # Starting arms it for the daily open, as it does from the deck.
    c.db.set_algo_fields(c.sup.algo_id, enabled=1)
    return res


@router.post("/engine/stop")
async def engine_stop(
    body: StopRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    await _told(request, principal, "engine.stop", f"force={body.force} reason={body.reason}")

    def stop() -> dict:
        # Keep the scheduler from bringing it back up mid-session, from the moment it
        # is told, and from bringing it up tomorrow: a stop disarms it.
        c.sup.hold_for_today()
        c.fleet.disarm(c.sup.algo_id)
        return c.sup.stop(reason=body.reason, force=body.force, trigger=f"manual:{principal.subject}")

    res = await asyncio.to_thread(stop)
    detail = late.answer(c.db, str(res.get("detail")))
    if not res.get("ok") or res.get("cut_off"):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
    return {**res, "detail": detail}


@router.post("/engine/restart")
async def engine_restart(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    c = ctx()
    _audit(request, principal, "engine.restart")
    trigger = f"manual:{principal.subject}"
    if c.sup.state.running:
        await asyncio.to_thread(c.sup.stop, reason="restart", force=True, trigger=trigger)
    return await asyncio.to_thread(c.fleet.start, c.sup.algo_id, trigger=trigger)


@router.post("/mode")
async def set_mode(
    body: ModeRequest, request: Request, principal: Principal = Depends(require_owner)
) -> dict:
    c = ctx()
    if body.mode == "live":
        step_up(principal)
    if body.mode == "live" and not body.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="switching to LIVE has to be confirmed",
        )
    if c.sup.state.running:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="stop the engine before changing mode — a running engine holds its mode for the session",
        )
    if body.mode == "live" and settings.staging:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="this is the staging copy of the desk: it runs on paper only and cannot trade real money",
        )
    c.sup.set_mode(body.mode)
    _audit(request, principal, "mode.set", body.mode)
    c.db.add_event(
        "warn", f"trading mode set to {body.mode.upper()} by {principal.subject}",
        source="api", algo_id=c.sup.algo_id,
    )
    return {"ok": True, "mode": body.mode}


# ── in-session risk controls ─────────────────────────────────────────────────
def _builtin_off(c) -> str:
    """Why a command cannot go anywhere: the built-in is off. A running program
    is named — it reads no commands — so "engine is not running" is never read
    as "nothing is trading" while a program holds real money."""
    progs = []
    for algo_id, sup in (c.fleet.all().items() if c.fleet is not None else []):
        if algo_id != c.sup.algo_id and sup.state.running:
            algo = c.db.algo(algo_id) or {}
            progs.append(f"{algo.get('name') or algo_id} ({'real money' if sup.state.mode == 'live' else 'paper'})")
    if not progs:
        return "the built-in engine is not running"
    return (
        "the built-in engine is not running; this command reaches it only. "
        f"Running now: {', '.join(progs)} — a standalone program reads no commands. "
        "To stop it trading, use Stop on its card (it sells any open position first) or Stop everything."
    )


# A standalone program reads no command queue. What reaches it is Ctrl-C
# (SIGINT), on which it sells any open position through its own exit path and
# exits. So for a program (the operator's choice, "Option A", 7 Nov 2026):
#   Flatten - stop it: it sells what it holds and stays off for the day.
#   Halt    - stop it, but only once it is confirmed flat; holding, a stop
#             would sell, which is Flatten's job, not Halt's.
#   Resume  - start it again through the normal start (paper or real money).
#   Clear weekly kill - not available: its weekly kill lives in its own state.
# Both stops keep it armed for the next session; the manual override keeps
# the scheduler from bringing it back today.
STATUS_FRESH_SEC = 180.0


def _program_target(c, algo_id: str | None):
    """(algo, supervisor) when the request names an uploaded program, else None."""
    if not algo_id or algo_id == c.sup.algo_id:
        if c.db.builtin_retired():
            raise HTTPException(
                status_code=409,
                detail="the built-in algorithm has been removed — choose the algorithm this applies to",
            )
        return None
    sup = c.fleet.get(algo_id) if c.fleet is not None else None
    try:
        algo = c.db.algo(algo_id)
    except late.FAILED:              # its row is damaged. It is only its name: what it is told does not need it
        algo = {"id": algo_id}
    if not algo or sup is None:
        raise HTTPException(status_code=404, detail="no such algorithm")
    sup.refresh()
    return algo, sup


def _program_position(c, algo_id: str, sup) -> tuple[str, str | None]:
    """("flat" | "holding" | "unknown", symbol) from the program's own fresh status."""
    from datetime import datetime

    from engine.clock import now_ist
    from shared.db import snapshot_key

    try:
        snap = c.db.kv_get(snapshot_key(algo_id), None) or {}
    except late.FAILED:              # damaged there: what it holds is not known, and no stop waits for it
        return "unknown", None
    if (snap.get("engine") or {}).get("pid") != sup.state.pid:
        return "unknown", None
    try:
        age = (now_ist().replace(tzinfo=None) - datetime.fromisoformat(str(snap.get("ts")))).total_seconds()
    except (TypeError, ValueError):
        return "unknown", None
    if age > STATUS_FRESH_SEC:
        return "unknown", None
    pos = snap.get("position")
    return ("holding", pos.get("tsym")) if pos else ("flat", None)


def _name(algo: dict) -> str:
    return algo.get("name") or algo["id"]


@router.post("/halt")
async def halt(
    request: Request, body: TargetRequest | None = None, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    target = _program_target(c, body.algo_id if body else None)
    if target:
        algo, sup = target
        await _told(request, principal, "risk.halt", algo["id"])
        if not sup.state.running:
            raise HTTPException(status_code=409, detail=f"{_name(algo)} is not running")
        if program_control.supported(c.db, algo):
            # v13 programs read a control file: entries stop, an open trade is still managed.
            _control_file(program_control.set_entries, algo["id"], True)
            await _say("warn", f"HALT: {_name(algo)} told by {principal.subject} to take no new entries; "
                               f"it keeps running and manages any open trade", algo["id"])
            return {"ok": True, "detail": late.answer(c.db, (
                f"{_name(algo)} will take no new entries. It keeps running and still manages any open trade. "
                f"Resume allows entries again."))}
        state, tsym = _program_position(c, algo["id"], sup)
        if state == "holding":
            raise HTTPException(status_code=409, detail=(
                f"{_name(algo)} holds {tsym}. Halting a standalone program means stopping it, and a stop "
                f"sells the position — use Flatten to sell and stop, or halt once it is flat."))
        if state == "unknown":
            raise HTTPException(status_code=409, detail=(
                f"cannot confirm {_name(algo)} is flat (no fresh status from it) — use Flatten, which "
                f"sells anything it holds and stops it, or check the Angel One app."))
        res = await asyncio.to_thread(c.fleet.stop, algo["id"], reason=f"halt from Controls by {principal.subject}")
        if not res.get("ok"):
            raise HTTPException(status_code=409, detail=res.get("detail"))
        await _say("warn", f"HALT: {_name(algo)} stopped by {principal.subject} while flat — no new entries "
                           f"today; still armed for the next session", algo["id"])
        return {"ok": True, "detail": late.answer(c.db, (
            f"{_name(algo)} stopped while flat: no new entries today. It stays armed for the next session; "
            f"Resume starts it again."))}
    _audit(request, principal, "risk.halt")
    if not c.sup.state.running:
        raise HTTPException(status_code=409, detail=_builtin_off(c))
    cmd_id = c.db.enqueue_command("halt", issued_by=principal.subject)
    return {"ok": True, "command_id": cmd_id, "detail": "no new entries will be taken today"}


@router.post("/resume")
async def resume(
    body: ResumeRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    target = _program_target(c, body.algo_id)
    if target:
        algo, sup = target
        _audit(request, principal, "risk.resume", f"{algo['id']} week={body.week}")
        if body.week:
            raise HTTPException(status_code=409, detail=(
                f"not available for {_name(algo)}: a standalone program keeps its weekly kill in its own "
                f"state file, which the desk does not edit under it."))
        if sup.state.running and program_control.supported(c.db, algo):
            _control_file(program_control.set_entries, algo["id"], False)
            c.db.add_event("warn", f"RESUME: {_name(algo)} allowed to take entries again by {principal.subject}",
                           source="api", algo_id=algo["id"])
            return {"ok": True, "detail": f"{_name(algo)} may take entries again (its own kill switches still apply)."}
        raise HTTPException(status_code=409, detail=(
            f"{_name(algo)} is resumed by starting it again — use Resume on Controls or Start on its card, "
            f"which asks paper or real money."))
    _audit(request, principal, "risk.resume", f"week={body.week}")
    if not c.sup.state.running:
        raise HTTPException(status_code=409, detail=_builtin_off(c))
    cmd_id = c.db.enqueue_command("resume", {"week": body.week}, issued_by=principal.subject)
    return {"ok": True, "command_id": cmd_id}


@router.post("/flatten")
async def flatten(
    body: ConfirmRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    if body.confirm != FLATTEN_PHRASE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"flatten requires confirm == '{FLATTEN_PHRASE}'",
        )
    target = _program_target(c, body.algo_id)
    if target:
        algo, sup = target
        await _told(request, principal, "risk.flatten", algo["id"])
        if not sup.state.running:
            raise HTTPException(status_code=409, detail=(
                f"{_name(algo)} is not running — if anything is still open, square it off in the Angel One app"))
        state, tsym = _program_position(c, algo["id"], sup)
        await _say("critical", f"FLATTEN requested for {_name(algo)} by {principal.subject} — stopping it with Ctrl-C "
                               f"so it sells {tsym or 'any open position'} on its way out", algo["id"])
        res = await asyncio.to_thread(c.fleet.stop, algo["id"], reason=f"flatten from Controls by {principal.subject}")
        if not res.get("ok"):
            raise HTTPException(status_code=409, detail=f"{res.get('detail')} — " + (
                trade_watch.ON_PAPER if sup.state.mode == "paper" else
                f"open the Angel One app now: if {tsym or 'a position'} is still there, square it off"))
        # A sale is only claimed once it is booked.
        res = await asyncio.to_thread(trade_watch.after_stop, c.db, algo["id"], res)
        if res.get("cut_off"):
            raise HTTPException(status_code=409, detail=res.get("detail"))
        if res.get("open_trade"):
            return {"ok": True, "open_trade": res["open_trade"],
                    "detail": late.answer(c.db, f"{_name(algo)}: {res['detail']}")}
        held = f"It held {tsym} and its sale is in the blotter" if state == "holding" else (
            "It was flat" if state == "flat" else "What it held is unknown: check the Angel One app")
        return {"ok": True, "open_trade": None, "detail": late.answer(c.db, (
            f"{_name(algo)} stopped. {held}. It stays off today and armed for the next session."))}
    _audit(request, principal, "risk.flatten")
    if not c.sup.state.running:
        raise HTTPException(
            status_code=409,
            detail=_builtin_off(c) + " — or square off in the Angel One app directly",
        )
    cmd_id = c.db.enqueue_command("flatten", issued_by=principal.subject)
    c.db.add_event(
        "critical", f"FLATTEN requested by {principal.subject}", source="api", algo_id=c.sup.algo_id
    )
    return {"ok": True, "command_id": cmd_id, "detail": "market exit order queued"}


@router.post("/sell-now")
async def sell_now(
    body: ConfirmRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    """Sell the open trade now and leave the program running (v13 programs)."""
    c = ctx()
    if body.confirm != FLATTEN_PHRASE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"sell-now requires confirm == '{FLATTEN_PHRASE}'")
    target = _program_target(c, body.algo_id)
    if not target:
        raise HTTPException(status_code=409, detail="choose the program this applies to")
    algo, sup = target
    await _told(request, principal, "risk.sell_now", algo["id"])
    if not sup.state.running:
        raise HTTPException(status_code=409, detail=(
            f"{_name(algo)} is not running — if anything is still open, square it off in the Angel One app"))
    if not program_control.supported(c.db, algo):
        raise HTTPException(status_code=409, detail=(
            f"{_name(algo)}'s version does not read the control file (it needs v13 or later). "
            f"Use Flatten, which sells and stops it."))
    state, tsym = _program_position(c, algo["id"], sup)
    if state == "flat":
        raise HTTPException(status_code=409, detail=f"{_name(algo)} is flat — there is nothing to sell")
    _control_file(program_control.exit_now, algo["id"])
    await _say("critical", f"SELL NOW requested for {_name(algo)} by {principal.subject} — the program sells "
                           f"{tsym or 'its open trade'} through its own exit and keeps running", algo["id"])
    return {"ok": True, "detail": late.answer(c.db, (
        f"{_name(algo)} has been told to sell {tsym or 'its open trade'} now. It acts within its next loop (a few "
        f"seconds) and keeps running; watch the journal and the Angel One app. The instruction lapses after two "
        f"minutes if it is not carried out."))}


@router.post("/reload-scrip")
async def reload_scrip(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    c = ctx()
    _audit(request, principal, "engine.reload_scrip")
    if not c.sup.state.running:
        raise HTTPException(status_code=409, detail="engine is not running")
    return {"ok": True, "command_id": c.db.enqueue_command("reload_scrip", issued_by=principal.subject)}


# ── automation ───────────────────────────────────────────────────────────────
@router.post("/schedule")
async def set_schedule(
    body: ScheduleRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    c.sched.set_enabled(body.enabled)            # arming fails when it cannot be saved; disarming holds anyway
    await _told(request, principal, "schedule.set", str(body.enabled))
    await _say("info", f"auto start/stop {'ARMED' if body.enabled else 'DISARMED'} by {principal.subject}")
    return {"ok": True, **c.sched.status()}


def _calendar(db) -> dict:
    """The calendar, and the years NSE's published list is loaded for."""
    return {"holidays": db.holidays(), "published_years": sorted(YEARS_COVERED)}


def _may_change(principal: Principal, day: str) -> None:
    """An entry for today starts or stops programs within seconds, so it takes the right to do that by hand: a role
    that keeps the calendar and may not press Stop would otherwise stop, and sell, whatever runs."""
    if day == now_ist().date().isoformat() and not (rbac.can(principal, "trade.start") and rbac.can(principal, "trade.stop")):
        raise HTTPException(status_code=403, detail="today's entry starts or stops programs at once: it takes a role that "
                                                    "may start and stop them (Owner, Founder, Admin or Trader)")


def _calendar_changed(db, day: str, what: str) -> None:
    """Who changed the trading calendar, in the journal: for today it is why programs stop or start."""
    late.event(db, "warn" if day == now_ist().date().isoformat() else "info", what, source="api")


@router.get("/holidays")
def list_holidays() -> dict:
    return _calendar(ctx().db)


@router.post("/holidays")
async def add_holiday(
    body: HolidayRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    _may_change(principal, body.day)
    c.db.add_holiday(body.day, body.label)
    _audit(request, principal, "holiday.add", f"{body.day} {body.label}")
    _calendar_changed(c.db, body.day, f"NSE holiday set by {principal.subject}: {body.day} {body.label}".rstrip()
                      + " — nothing runs that day")
    return {"ok": True, **_calendar(c.db)}


@router.delete("/holidays/{day}")
async def remove_holiday(
    day: str, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    _may_change(principal, day)
    had = any(h["day"] == day for h in c.db.holidays())
    c.db.remove_holiday(day)
    _audit(request, principal, "holiday.remove", day)
    if had:
        _calendar_changed(c.db, day, f"NSE holiday removed by {principal.subject}: {day} is a trading day unless it is "
                                     "a weekend")
    return {"ok": True, **_calendar(c.db)}


# ── special sessions (Muhurat trading) ───────────────────────────────────────
def _specials(db) -> dict:
    from shared.market_calendar import SPECIAL_LEAD_MIN, SPECIAL_STOP_BEFORE_MIN

    rows = [{"day": d, **s} for d, s in sorted(special_sessions.load(db).items())]
    return {"sessions": rows, "lead_min": SPECIAL_LEAD_MIN, "stop_before_min": SPECIAL_STOP_BEFORE_MIN}


@router.get("/special-sessions")
def list_special_sessions() -> dict:
    return _specials(ctx().db)


@router.post("/special-sessions")
async def put_special_session(
    body: SpecialSessionRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    try:
        day = special_sessions.calendar_day(body.day)
        _may_change(principal, day)
        special_sessions.put(c.db, day, body.open, body.close, body.label)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    _audit(request, principal, "special_session.put", f"{day} {body.open}-{body.close} {body.label}")
    _calendar_changed(c.db, day, f"special session set by {principal.subject}: {body.label} {day} "
                                 f"{body.open}–{body.close} IST")
    return {"ok": True, **_specials(c.db)}


@router.delete("/special-sessions/{day}")
async def remove_special_session(
    day: str, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    _may_change(principal, day)
    had = day in special_sessions.load(c.db)
    special_sessions.remove(c.db, day)
    _audit(request, principal, "special_session.remove", day)
    if had:
        _calendar_changed(c.db, day, f"special session of {day} removed by {principal.subject}")
    return {"ok": True, **_specials(c.db)}


# ── emergency stop ───────────────────────────────────────────────────────────
@router.post("/nuke")
async def nuke(
    body: ConfirmRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    """Stop everything, everywhere, now.

    Ordering is the whole design. Automation is disarmed first, so the scheduler
    cannot bring anything back up meanwhile. Flatten commands are queued to every
    running engine *before* it is stopped, because a stopped engine cannot square
    off its own position — killing first would strand live positions with
    nothing managing them. A program needs no such queue: being told to stop is
    what makes it sell, so it is told at once.

    Everything is told together, real money first. They used to be told one after
    another, each only when the one before had ended, so a paper program that was
    slow to end held back the one holding the real trade.

    What this cannot do: guarantee the exits filled. It queues market orders and
    stops the processes that would otherwise keep trading. Anything that does
    not fill has to be squared off in the Angel One app, and the response says
    which engines were holding a position when the button was pressed.
    """
    c = ctx()
    if body.confirm != NUKE_PHRASE:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"the emergency stop requires confirm == '{NUKE_PHRASE}'",
        )

    from shared.db import snapshot_key

    # Nothing here may fail for want of a record: with the disk full this used to end in its own audit entry,
    # with every program still trading.
    await _told(request, principal, "risk.nuke", "emergency stop")
    await _say("critical", f"EMERGENCY STOP pressed by {principal.subject}")
    await asyncio.to_thread(c.sched.set_enabled, False)
    flattened: list[dict] = []

    running = [
        (algo_id, sup)
        for algo_id, sup in c.fleet.all().items()
        if (sup.refresh() or True) and sup.state.running
    ]
    # Nothing of these is at Angel. A shadow holds the live program's own contract: told to square it off there,
    # the operator would sell the real trade a second time.
    paper = {algo_id for algo_id, sup in running if sup.state.mode == "paper"}

    # 1. Queue an exit everywhere something is open, while the engines still live.
    for algo_id, sup in running:
        if sup.is_program(sup.state.pid):
            # A standalone program reads no command queue: the stop below sends it SIGINT, on
            # which it sells. What it holds comes from its own status, and is unknown (never
            # "flat") when it has none from this run.
            state, _tsym = _program_position(c, algo_id, sup)
            flattened.append(
                {"algo_id": algo_id, "had_position": {"holding": True, "flat": False}.get(state),
                 "command_id": None, "program": True}
            )
            continue
        snap = c.db.kv_get(snapshot_key(algo_id), None) or {}
        had_position = bool(snap.get("position"))
        try:
            command_id = c.db.enqueue_command(
                "flatten", issued_by=f"nuke:{principal.subject}", algo_id=algo_id
            )
        except Exception as exc:
            command_id = None
            await _say("critical", f"could not queue the emergency exit for {algo_id}: {exc}", algo_id)
        flattened.append(
            {"algo_id": algo_id, "had_position": had_position, "command_id": command_id}
        )

    # 2. Bring the fleet down and keep it down. Disarmed in one go, off the event loop so the desk keeps updating
    # through an emergency: one by one, a paper program whose turn at the database came first was stopped first.
    await asyncio.to_thread(c.fleet.disarm, *(algo_id for algo_id, _ in running))
    real_money = any(sup.state.mode == "live" for _, sup in running)

    async def down(algo_id: str, sup) -> dict:
        if not sup.is_program(sup.state.pid):
            # Give an engine a moment to claim and act on its flatten command.
            await asyncio.sleep(NUKE_DRAIN_SEC)
        elif real_money and sup.state.mode != "live":
            await asyncio.sleep(NUKE_PAPER_LATER_SEC)
        try:
            result = await asyncio.to_thread(
                c.fleet.stop, algo_id, reason=f"emergency stop by {principal.subject}", force=True
            )
        except Exception as exc:                        # one that fails must not keep the others from being reported
            result = {"ok": False, "detail": f"{type(exc).__name__}: {exc}"[:200]}
        return {"algo_id": algo_id, **await asyncio.to_thread(trade_watch.after_stop, c.db, algo_id, result)}

    running.sort(key=lambda r: r[1].state.mode != "live")
    results = list(await asyncio.gather(*(down(algo_id, sup) for algo_id, sup in running)))
    stopped = [r for r in results if r.get("ok")]
    failed = [r["algo_id"] for r in results if not r.get("ok")]
    cut_off = [r["algo_id"] for r in results if r.get("cut_off")]

    held = [f["algo_id"] for f in flattened if f["had_position"]]
    real = [a for a in held if a not in paper]
    unknown = [f["algo_id"] for f in flattened if f["had_position"] is None]
    unsold = [r for r in stopped if r.get("open_trade") and r["algo_id"] not in paper]
    real_failed = [a for a in failed if a not in paper]
    await _say(
        "critical",
        f"emergency stop complete — {len(stopped)} engine(s) down, "
        f"{len(real)} had an open position"
        + (f", {len(held) - len(real)} a paper trade" if len(held) > len(real) else "")
        + (f", {len(unsold)} with NO SALE ON RECORD ({', '.join(r['open_trade'] for r in unsold)})" if unsold else "")
        + (f", {len(unknown)} program(s) with unknown position" if unknown else "")
        + (f", DID NOT STOP: {', '.join(failed)}" if failed else "")
        + (f", CUT OFF before it finished: {', '.join(cut_off)}" if cut_off else "")
        + ", automation disarmed",
    )

    return {
        "ok": not failed,
        "engines_stopped": stopped,
        "did_not_stop": failed,
        "cut_off": cut_off,
        "exits_queued": flattened,
        "had_open_positions": held,
        "paper": sorted(paper),
        "still_open": [{"algo_id": r["algo_id"], "tsym": r["open_trade"]} for r in unsold],
        "position_unknown": unknown,
        "automation_disarmed": True,
        "detail": late.answer(c.db, " ".join(
            [f"{len(stopped)} engine(s) stopped and automation disarmed."]
            + (
                [f"{', '.join(real_failed)} did NOT stop: close anything it holds in the Angel One app now."]
                if real_failed else []
            )
            + (
                [f"{', '.join(a for a in failed if a in paper)} did NOT stop. It is on paper: nothing of it is at Angel."]
                if len(failed) > len(real_failed) else []
            )
            + (
                [f"No sale is on record for {', '.join(r['open_trade'] for r in unsold)}. {trade_watch.APP} now: if the "
                 f"position is there, square it off, and cancel any stop order left for it."]
                if unsold else []
            )
            + (
                [f"{', '.join(cut_off)} did not finish in time and was cut off: a trade may still be open, "
                 f"so check the Angel One app now."]
                if cut_off else []
            )
            + (
                [f"{len(real)} had an open position — verify in the Angel One app that "
                 f"every exit filled."]
                if real else []
            )
            + (
                [f"{len(held) - len(real)} held a paper trade: nothing of it is at Angel."]
                if len(held) > len(real) else []
            )
            + (
                [f"{len(unknown)} standalone program(s) had reported no position to the desk — "
                 f"check the Angel One app that nothing is left open."]
                if unknown else []
            )
            + ([] if held or unknown else ["No engine was holding a position."])
        )),
    }


# ── exit settings as data (v14 programs) ─────────────────────────────────────
class ExitSettingsRequest(BaseModel):
    algo_id: str = Field(min_length=1, max_length=80)
    confirm: str = ""
    values: dict[str, float] = Field(default_factory=dict, max_length=7)


def _exit_target(c, algo_id: str):
    target = _program_target(c, algo_id)
    if not target:
        raise HTTPException(status_code=409, detail="choose the program this applies to")
    algo, sup = target
    code = program_config.code_config(c.db, algo)
    return algo, sup, (code or {}).get("values") or {}


@router.get("/exit-settings")
def get_exit_settings(algo_id: str) -> dict:
    """The exit figures the program will start with: built in, or replaced by its settings file."""
    c = ctx()
    algo, sup, built_in = _exit_target(c, algo_id)
    return exit_settings.view(c.db, algo, bool(sup.state.running), built_in)


@router.post("/exit-settings")
async def set_exit_settings(body: ExitSettingsRequest, request: Request,
                            principal: Principal = Depends(require_owner_step_up)) -> dict:
    """Write the settings file a v14 program reads at its next start. Refused while it runs."""
    c = ctx()
    algo, sup, built_in = _exit_target(c, body.algo_id)
    if body.confirm != exit_settings.PHRASE:
        raise HTTPException(status_code=400, detail=f"changing exit settings requires confirm == '{exit_settings.PHRASE}'")
    _audit(request, principal, "risk.exit_settings", f"{algo['id']} {sorted(body.values.items())}")
    if not exit_settings.supported(c.db, algo):
        raise HTTPException(status_code=409, detail=(
            f"{_name(algo)}'s version keeps its exit settings in its code (it needs v14 or later). "
            f"Nothing was changed."))
    if sup.state.running:
        raise HTTPException(status_code=409, detail=(
            f"{_name(algo)} is running. It reads its exit settings only when it starts, so a change now would "
            f"show here without being in force. Stop it first (after the close), then change them."))
    try:
        changed = exit_settings.write(algo["id"], body.values, built_in)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"not changed: {e}") from e
    what = ", ".join(f"{k}={v}" for k, v in sorted(changed.items())) or "all built-in"
    c.db.add_event("critical", f"EXIT SETTINGS for {_name(algo)} set by {principal.subject}: {what}. "
                               f"In force from its next start. Only the built-in values have a backtest behind them.",
                   source="api", algo_id=algo["id"])
    return exit_settings.view(c.db, algo, False, built_in)


@router.post("/exit-settings/reset")
async def reset_exit_settings(body: ExitSettingsRequest, request: Request,
                              principal: Principal = Depends(require_owner_step_up)) -> dict:
    """Remove the settings file: the program starts with its built-in, backtested values."""
    c = ctx()
    algo, sup, built_in = _exit_target(c, body.algo_id)
    _audit(request, principal, "risk.exit_settings_reset", algo["id"])
    if sup.state.running:
        raise HTTPException(status_code=409, detail=(
            f"{_name(algo)} is running and read its settings when it started. Stop it first, then reset them."))
    if exit_settings.clear(algo["id"]):
        c.db.add_event("warn", f"exit settings for {_name(algo)} reset to the built-in values by {principal.subject}",
                       source="api", algo_id=algo["id"])
    return exit_settings.view(c.db, algo, False, built_in)
