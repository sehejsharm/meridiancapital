"""Algorithm registry: upload, screen, and per-algorithm control.

Uploaded source is put through the acceptance gate and the verdict is recorded
against the version, but the operator decides what runs and whether it runs on
paper or real money. The choice is made when an algorithm is started.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from app.algo_store import MAX_SOURCE_BYTES, run_gate, sha256, slugify
from app.params import NEW_ALGO_ID
from app.program_status import compact_snapshot
from app.programs import mode_arguments, runtime_of, runtime_of_version
from app.deps import ctx
from app.fund import accounting, models as fund_models
from app import (
    algo_meta, child_env, code_redact, late, log_redact, paper_first, program_control, program_version, shadow, trade_watch,
)
from app.config import settings
from app.security import Principal, client_ip, require_auth, require_owner, require_owner_step_up, step_up
from engine import versions
from engine.clock import now_ist
from engine.gate import check_catalogue
from shared.db import DEFAULT_ALGO, SYSTEM_ALGO, snapshot_key

def _not_retired(request: Request) -> None:
    """The retired built-in answers like an algorithm that does not exist, on every route."""
    if request.path_params.get("algo_id") == DEFAULT_ALGO and ctx().db.builtin_retired():
        raise HTTPException(status_code=404, detail="no such algorithm — the built-in has been removed")


router = APIRouter(prefix="/api/algos", tags=["algos"], dependencies=[Depends(require_auth), Depends(_not_retired)])

SHADOW_SUFFIX = "-shadow"
# The lines a card shows while a run has not reported yet, or after it stopped.
RECENT_LINES = 6
RECENT_SCAN = 40


class UploadRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    source: str = Field(min_length=1)
    notes: str = Field(default="", max_length=500)
    algo_id: str | None = None
    mode: str = "paper"


class ModeRequest(BaseModel):
    mode: str


class StartRequest(BaseModel):
    """The mode the operator picked in the run dialog.

    Omitted means "whatever it was set to last", which is what the scheduler
    sends when it starts an algorithm at the open.
    """

    mode: str | None = None


class ActivateRequest(BaseModel):
    version_id: int


class ShadowRequest(BaseModel):
    enabled: bool = True


class MetaRequest(BaseModel):
    """What a deck shows: the algorithm's name there, and which Angel account it is on."""

    display_name: str | None = Field(default=None, max_length=200)
    angel_account_label: str | None = Field(default=None, max_length=200)


def _audit(request: Request, principal: Principal, action: str, detail: str = "",
           algo_id: str | None = None) -> None:
    """Written under the signed-in account, with the algorithm the route is about."""
    ctx().db.audit(principal.subject, action, detail, client_ip(request),
                   algo_id=algo_id or request.path_params.get("algo_id"))


def _refuse_real_money_on_staging() -> None:
    """Before anything is stopped or changed: a staging copy never trades real money."""
    if settings.staging:
        raise HTTPException(
            status_code=409,
            detail="this is the staging copy of the desk: it runs on paper only and cannot trade real money",
        )


def _arm(db, algo: dict) -> dict:
    """It has started, so it is to come up at the next open too. From here on nothing that cannot be saved may end
    in an error: that read as "not done" with the program running."""
    try:
        db.set_algo_fields(algo["id"], enabled=1)
        return {}
    except late.FAILED as e:
        detail = (f"'{algo['name']}' is running. The server could not save that it is to start by itself at the next "
                  f"open ({e}): start it by hand that day.")
        late.event(db, "warn", detail, source="api", algo_id=algo["id"])
        return {"detail": detail}


def _note_paper_first(db, algo: dict, who: str) -> dict | None:
    """Going to real money: write it in the journal when the version is short of paper sessions."""
    try:
        st = paper_first.status(db, algo)
    except late.FAILED:
        return None
    if st and not st["ok"]:
        late.event(
            db, "warn",
            f"'{algo['name']}' is going on real money for {who} after {st['paper_sessions']} of "
            f"{st['required']} full paper sessions for this version",
            source="api", algo_id=algo["id"],
        )
    return st


def _recent(db, algo_id: str, sup: dict) -> list[dict]:
    """Today's last few lines from this algorithm and its supervisor, oldest first.

    A program says what it is doing only by printing: logging in, reading the
    balance, loading contracts — or why it gave up. Until its first status the
    card had nothing to show but the last run's figures, so a start that
    failed looked like a start that never happened. While it runs, only this
    run's lines count.
    """
    now = now_ist()
    since = now.date().isoformat()
    if sup.get("running") and sup.get("uptime_sec") is not None:
        started = now - timedelta(seconds=float(sup["uptime_sec"]) + 2.0)
        since = max(since, started.isoformat(timespec="seconds"))
    rows = [r for r in db.events(limit=RECENT_SCAN, algo_id=algo_id) if str(r.get("ts") or "") >= since]
    return [
        {"ts": r["ts"], "level": r.get("level") or "info", "source": r.get("source") or "",
         "message": log_redact.redact(str(r.get("message") or ""))[:300]}
        for r in reversed(rows[:RECENT_LINES])
    ]


def _algo_view(db, algo: dict) -> dict:
    history = db.versions(algo["id"], limit=20)
    # Full paper sessions and real-money days per version, from the run history.
    counts = paper_first.by_version(db, algo["id"]) if algo.get("kind") != "builtin" else {}
    for v in history:
        rec = counts.get(v["id"]) or {}
        v["paper_sessions"] = rec.get("paper_sessions", 0)
        v["live_days"] = rec.get("live_days", 0)
    # Metadata only: the source is never shown here, and what is derived from it
    # (which runtime it needs) is remembered by its hash.
    active = db.version_meta(algo["active_version"]) if algo.get("active_version") else None
    sup = ctx().fleet.snapshot(algo["id"]) if hasattr(ctx(), "fleet") else {}
    # The card keeps showing the algorithm's last recorded figures once it stops.
    last = compact_snapshot(db.kv_get(snapshot_key(algo["id"]), None))
    changes = algo_meta.changes_for(db, [v["id"] for v in history])
    return {
        **algo,
        **algo_meta.view_fields(db, algo),
        "enabled": bool(algo.get("enabled")),
        "versions": [{**_safe_version(v), **program_version.of(db, v), "changes": changes.get(v["id"])} for v in history],
        "active": {**{k: v for k, v in active.items() if k != "source"}, **program_version.of(db, active)} if active else None,
        "gate": versions.summary(active),
        "runtime_kind": (
            "builtin" if algo.get("kind") == "builtin"
            else runtime_of_version(db, active) if active else "none"
        ),
        "runtime": sup,
        "last": last,
        "recent": _recent(db, algo["id"], sup),
        "shadow_of": algo.get("shadow_of"),
        # Whether the active version reads the desk's control file (halt while holding, sell now).
        "control_file": program_control.supported(db, algo) if algo.get("kind") != "builtin" else False,
        # Three full paper sessions before real money: the count for the active version.
        "paper_first": paper_first.status(db, algo, counts) if algo.get("kind") != "builtin" else None,
        # Which Angel login the server gives it: its own, or the one it shares. Never the login itself.
        "angel_login": child_env.login_of(algo["id"]),
    }


def _for(principal: Principal, view: dict) -> dict:
    """What an account may see of an algorithm. The owner sees everything; an operator
    sees names, status, version numbers, change summaries and the gate's verdict, but
    not the gate's per-check detail (it is drawn from the code)."""
    if principal.has_owner_powers:
        return view
    out = {k: v for k, v in view.items() if k != "angel_login"}
    out["versions"] = [{k: v for k, v in ver.items() if k != "gate_report"} for ver in view.get("versions") or []]
    if isinstance(out.get("active"), dict):
        out["active"] = {k: v for k, v in out["active"].items() if k != "gate_report"}
    return out


def _require_owner_for_live(principal: Principal, step: bool) -> None:
    """Real money is the owner's (or a Founder's) call; ``step`` asks for the password within five minutes too."""
    if not principal.has_owner_powers:
        raise HTTPException(status_code=403, detail="owner only")
    if step:
        step_up(principal)


@router.get("")
def list_algos(principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    return {"algos": [_for(principal, _algo_view(db, a)) for a in db.algos()]}


@router.get("/gate-catalogue")
async def gate_catalogue() -> dict:
    """What the gate looks at. Advisory — a failure does not block an upload."""
    return {"checks": check_catalogue(), "advisory": True}


@router.post("")
async def upload_algo(
    body: UploadRequest, request: Request, principal: Principal = Depends(require_owner_step_up)
) -> dict:
    """Accept source, run the acceptance gate, and record what it found.

    The gate runs synchronously because the operator is waiting to see the
    report, but it is advisory: a failing check is shown, not enforced. What
    runs, and on paper or real money, is the operator's call.
    """
    db = ctx().db
    if len(body.source.encode("utf-8")) > MAX_SOURCE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"source exceeds {MAX_SOURCE_BYTES // 1024} KiB",
        )

    algo_id = (body.algo_id or slugify(body.name)).strip()
    if not algo_id:
        raise HTTPException(status_code=400, detail="could not derive an id from that name")
    if not db.algo(algo_id) and (not NEW_ALGO_ID.match(algo_id) or algo_id.endswith(SHADOW_SUFFIX)):
        # The id becomes a folder, file names and a process argument: one too long for a file name stops the
        # desk's status, and one with slashes cannot be removed from the desk. "-shadow" is the desk's own
        # name for a paper copy.
        raise HTTPException(status_code=400, detail="a new algorithm's id is up to 40 small letters, digits and "
                                                    "hyphens, and does not end in -shadow")
    if algo_id == SYSTEM_ALGO:
        # The journal files desk-wide events under this id.
        raise HTTPException(status_code=400, detail="'system' is reserved; pick another name")

    existing = db.algo(algo_id)
    if existing and existing.get("kind") == "builtin":
        raise HTTPException(
            status_code=409,
            detail="the built-in build cannot be overwritten; upload under a different name",
        )

    # The version this one follows, for the change summary.
    before = db.versions(algo_id, limit=1) if existing else []
    previous = db.version(before[0]["id"]) if before else None

    db.upsert_algo(algo_id, body.name.strip(), kind="uploaded", notes=body.notes)
    version_id = db.add_version(algo_id, body.source, sha256(body.source), principal.subject)
    version = db.version(version_id)
    changes: list[str] = []
    if previous:
        try:
            changes = await asyncio.to_thread(algo_meta.summarize, previous.get("source") or "", body.source)
        except Exception:  # a summary must never fail an upload
            changes = ["The change summary could not be worked out for this upload"]
        algo_meta.store_changes(db, version_id, algo_id, changes)

    named = program_version.name(db, version)
    kind = runtime_of(body.source)
    if kind == "program":
        # The gate tests strategy modules; a complete program is run as it is,
        # so there is nothing for it to check. Say what it is instead.
        switch = mode_arguments(body.source)
        if switch is None:
            note = ("standalone program with no paper/live switch — it will not be started until "
                    "it accepts --paper/--live or reads MERIDIAN_TRADING_MODE")
        else:
            how = "--paper / --live" if switch["paper"] else "MERIDIAN_TRADING_MODE"
            note = f"standalone program — runs as its own process, told its mode with {how}"
        report = {
            "passed": True, "program": True, "total": 0, "failed": 0, "checks": [],
            "error": None, "note": note,
        }
        passed = True
        db.set_version_status(version_id, versions.STATUS_PROGRAM, report)
    else:
        report = await asyncio.to_thread(run_gate, body.source)
        passed = bool(report.get("passed"))
        db.set_version_status(
            version_id, versions.STATUS_PASSED if passed else versions.STATUS_FAILED, report
        )

    _audit(
        request, principal, "algo.upload",
        f"{algo_id} {named} sha={version['sha256'][:12]} gate={'pass' if passed else 'fail'}",
        algo_id=algo_id,
    )
    if previous:
        _audit(request, principal, "algo.updated",
               f"{algo_id} {program_version.name(db, previous)} → {named}: " + " • ".join(changes), algo_id=algo_id)
    else:
        _audit(request, principal, "algo.added", f"{algo_id} {named} '{body.name.strip()}'",
               algo_id=algo_id)
    db.add_event(
        "warn" if not passed else "info",
        f"algorithm '{body.name}' {named} uploaded by {principal.subject} — "
        + ("standalone program, runs as written (no gate)" if kind == "program"
           else f"acceptance gate {'PASSED' if passed else 'FAILED'}"),
        source="api", algo_id=algo_id,
    )

    # Every upload becomes the active version, whatever the gate thought of it.
    # Nothing starts running on its own: the operator picks a mode and starts it.
    mode = "live" if body.mode == "live" else "paper"
    db.set_algo_fields(algo_id, active_version=version_id, mode=mode, enabled=0)

    return {
        "ok": True,
        "algo_id": algo_id,
        "version_id": version_id,
        "version": version["version"],
        **program_version.of(db, version),
        "passed": passed,
        "report": code_redact.scrub_strings(report),
        "mode": mode,
        "kind": kind,
        "changes": changes,
        "next": (
            "standalone program — it runs exactly as written, as its own process"
            if kind == "program"
            else "ready to run — start it when you want it trading"
            if passed
            else "ready to run, but the gate flagged the checks below — worth a look first"
        ),
    }


@router.get("/{algo_id}")
def get_algo(algo_id: str, principal: Principal = Depends(require_auth)) -> dict:
    db = ctx().db
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    return _for(principal, _algo_view(db, algo))


def _safe_version(v: dict) -> dict:
    """A version row fit for the browser: never its source (it carries the operator's Angel
    credentials), and its gate report with anything shaped like a secret blanked."""
    out = {k: val for k, val in v.items() if k not in ("source", "source_unreadable")}
    if out.get("gate_report"):
        try:
            out["gate_report"] = json.dumps(code_redact.scrub_strings(json.loads(out["gate_report"])))
        except (TypeError, ValueError):
            out["gate_report"] = None
    return out


@router.get("/{algo_id}/versions/{version_id}")
def get_version(algo_id: str, version_id: int, _owner: Principal = Depends(require_owner)) -> dict:
    """One version's record and full gate report: the owner's. Never its code."""
    db = ctx().db
    v = db.version_meta(version_id)
    if not v or v["algo_id"] != algo_id:
        raise HTTPException(status_code=404, detail="no such version")
    return {**_safe_version(v), **program_version.of(db, v), "changes": algo_meta.changes_for(db, [version_id]).get(version_id)}


@router.patch("/{algo_id}")
async def update_meta(
    algo_id: str, body: MetaRequest, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    """The deck's name for this algorithm and its Angel account label. Display only:
    nothing that starts, stops or sizes a program reads either."""
    db = ctx().db
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    if body.display_name is None and body.angel_account_label is None:
        raise HTTPException(status_code=400, detail="nothing to change")
    try:
        _, changed = algo_meta.set_fields(db, algo_id, body.display_name, body.angel_account_label)
    except algo_meta.MetaError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if changed:
        _audit(request, principal, "algo.meta", f"{algo_id} " + "; ".join(changed))
    return _for(principal, _algo_view(db, db.algo(algo_id)))


# A diff shows what changed, never a whole file: at most this much unchanged context
# around a change, and at most this many lines in all.
MAX_DIFF_CONTEXT = 50
MAX_DIFF_LINES = 800


@router.get("/{algo_id}/diff")
async def diff_versions(algo_id: str, request: Request, a: int, b: int,
                        context: int = Query(3, ge=0, le=100_000),
                        principal: Principal = Depends(require_owner_step_up)) -> dict:
    """What changed between two uploaded versions, with every credential line blanked on
    the server before the diff is taken: no line of either file leaves unredacted.
    The owner's only, with the password entered in the last five minutes."""
    db = ctx().db
    va, vb = db.version(a), db.version(b)
    if not va or not vb or va["algo_id"] != algo_id or vb["algo_id"] != algo_id:
        raise HTTPException(status_code=404, detail="no such version")
    bad = [v["version"] for v in (va, vb) if v.get("source_unreadable")]
    if bad:
        raise HTTPException(status_code=409, detail=(
            f"the stored code of upload {', '.join(str(x) for x in bad)} cannot be decrypted on this server — "
            f"MERIDIAN_DATA_KEY does not match the key it was encrypted with"))
    out = await asyncio.to_thread(code_redact.diff, va.get("source") or "", vb.get("source") or "",
                                  min(context, MAX_DIFF_CONTEXT))
    out["truncated"] = False
    kept, budget = [], MAX_DIFF_LINES
    for h in out["hunks"]:
        if budget <= 0:
            out["truncated"] = True
            break
        if len(h["lines"]) > budget:
            h = {**h, "lines": h["lines"][:budget]}
            out["truncated"] = True
        budget -= len(h["lines"])
        kept.append(h)
    out["hunks"] = kept
    _audit(request, principal, "algo.diff", f"{algo_id} {program_version.name(db, va)} -> {program_version.name(db, vb)}")
    meta = ("id", "version", "created_ts", "uploaded_by", "sha256", "status")
    return {"algo_id": algo_id, "a": {**{k: va.get(k) for k in meta}, **program_version.of(db, va)},
            "b": {**{k: vb.get(k) for k in meta}, **program_version.of(db, vb)}, **out}


@router.post("/{algo_id}/activate")
async def activate_version(
    algo_id: str, body: ActivateRequest, request: Request,
    principal: Principal = Depends(require_owner_step_up),
) -> dict:
    db = ctx().db
    v = db.version_meta(body.version_id)
    if not v or v["algo_id"] != algo_id:
        raise HTTPException(status_code=404, detail="no such version")

    if ctx().fleet.is_running(algo_id):
        raise HTTPException(
            status_code=409, detail="stop this algorithm before changing its active version"
        )

    db.set_algo_fields(algo_id, active_version=body.version_id)
    _audit(request, principal, "algo.activate", f"{algo_id} -> {program_version.name(db, v)}")
    return _algo_view(db, db.algo(algo_id))


@router.post("/{algo_id}/mode")
async def set_mode(
    algo_id: str, body: ModeRequest, request: Request,
    principal: Principal = Depends(require_owner),
) -> dict:
    if body.mode not in ("paper", "live"):
        raise HTTPException(status_code=400, detail="mode must be 'paper' or 'live'")
    if body.mode == "live":
        step_up(principal)
    db = ctx().db
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    if ctx().fleet.is_running(algo_id):
        raise HTTPException(status_code=409, detail="stop this algorithm before changing its mode")
    if body.mode == "live":
        _refuse_real_money_on_staging()

    if body.mode == "live" and algo.get("shadow_of"):
        raise HTTPException(
            status_code=409,
            detail=(
                "a shadow is a paper twin by definition — it exists to be compared "
                "against the live run, not to place orders of its own"
            ),
        )

    ctx().fleet.set_mode(algo_id, body.mode)
    _audit(request, principal, "algo.mode", f"{algo_id} -> {body.mode}")
    db.add_event(
        "critical" if body.mode == "live" else "info",
        f"'{algo['name']}' set to {body.mode.upper()} by {principal.subject}",
        source="api", algo_id=algo_id,
    )
    return _algo_view(db, db.algo(algo_id))


@router.post("/{algo_id}/start")
async def start_algo(
    algo_id: str, request: Request, body: StartRequest | None = None,
    principal: Principal = Depends(require_auth),
) -> dict:
    """Start an algorithm in the mode the operator picked.

    Starting also arms it: from here on the scheduler brings it up at the open
    and takes it down at the close, until someone stops it.
    """
    db = ctx().db
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    if algo.get("kind") != "builtin" and not algo.get("active_version"):
        raise HTTPException(
            status_code=409,
            detail="this algorithm has no active version — open it and activate one, or upload it again",
        )

    mode = (body.mode if body else None) or algo.get("mode") or "paper"
    if mode not in ("paper", "live"):
        raise HTTPException(status_code=400, detail="mode must be 'paper' or 'live'")
    if mode == "live":
        # Operators start and stop on paper; real money is the owner's, and moving an
        # algorithm onto it asks for the password again.
        _require_owner_for_live(principal, step=algo.get("mode") != "live")
    if mode == "live" and algo.get("shadow_of"):
        raise HTTPException(
            status_code=409, detail="a shadow is a paper twin and cannot place real orders"
        )
    if mode == "live":
        _refuse_real_money_on_staging()

    _audit(request, principal, "algo.start", f"{algo_id} mode={mode}")
    res = await asyncio.to_thread(ctx().fleet.start, algo_id, trigger=f"manual:{principal.subject}", mode=mode)
    if not res.get("ok"):
        raise HTTPException(status_code=409, detail=res.get("detail"))
    res = {**res, **_arm(db, algo)}
    if mode == "live":
        res = {**res, "paper_first": _note_paper_first(db, algo, principal.subject)}
    late.event(
        db, "info",           # the operator's own press of Start: on record, and nothing is wrong
        f"'{algo['name']}' started in {mode.upper()} by {principal.subject} — "
        f"it will now start itself at the open until stopped",
        source="api", algo_id=algo_id,
    )
    return {**res, "mode": mode}


class SwitchRequest(BaseModel):
    # The dashboard asks first: switching stops whatever trades real money now.
    confirm: bool = False


def _live_now(algo_id: str) -> list[tuple[str, str]]:
    """(id, name) of every other algorithm trading real money right now."""
    db, fleet = ctx().db, ctx().fleet
    out = []
    for other_id, sup in fleet.all().items():
        if other_id == algo_id:
            continue
        sup.refresh()
        if sup.state.running and sup.state.mode == "live":
            out.append((other_id, (db.algo(other_id) or {}).get("name") or other_id))
    return out


@router.post("/{algo_id}/switch")
async def switch_live(
    algo_id: str, request: Request, body: SwitchRequest | None = None,
    principal: Principal = Depends(require_owner_step_up),
) -> dict:
    """Move real-money trading to this algorithm in one step.

    Whatever trades real money now is stopped first, exactly as its Stop button
    would (a program sells any open position on its way out, and is disarmed),
    then this one starts on real money and is armed. Only one algorithm may trade
    real money on the account, so this is the way to change which one does,
    in a normal session or a special one such as Muhurat trading.
    """
    db, fleet = ctx().db, ctx().fleet
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    _refuse_real_money_on_staging()
    if algo.get("shadow_of"):
        raise HTTPException(status_code=409, detail="a shadow is a paper twin and cannot place real orders")
    if algo.get("kind") != "builtin" and not algo.get("active_version"):
        raise HTTPException(
            status_code=409,
            detail="this algorithm has no active version — open it and activate one, or upload it again",
        )
    me = fleet.get(algo_id)
    if me is None:
        raise HTTPException(status_code=404, detail="no such algorithm")
    me.refresh()
    if me.state.running and me.state.mode == "live":
        raise HTTPException(status_code=409, detail=f"'{algo['name']}' is already trading real money")
    current = _live_now(algo_id)
    if not (body and body.confirm):
        what = (f"stops {', '.join(n for _, n in current)} (a program sells any open position first) and "
                if current else "")
        raise HTTPException(status_code=409, detail=f"confirm the switch: it {what}starts '{algo['name']}' on real money")

    who = principal.subject
    _audit(request, principal, "algo.switch", f"{', '.join(i for i, _ in current) or 'none'} -> {algo_id}")
    for other_id, name in current:
        res = await asyncio.to_thread(fleet.stop, other_id, reason=f"switch to {algo['name']} by {who}")
        if not res.get("ok"):
            raise HTTPException(
                status_code=409,
                detail=f"could not stop '{name}' ({res.get('detail')}) — nothing was switched; it is still trading",
            )
        fleet.disarm(other_id)
        res = await asyncio.to_thread(trade_watch.after_stop, db, other_id, res)
        if res.get("cut_off") or res.get("open_trade"):
            # Its trade may still be on the account the next one would trade.
            raise HTTPException(
                status_code=409,
                detail=f"'{name}' is stopped, but real money was not moved. {res.get('detail')} "
                       "Once nothing is open there, switch again.",
            )
        late.event(db, "critical", f"SWITCH: '{name}' stopped by {who} to move real money to '{algo['name']}'",
                   source="api", algo_id=other_id)
    if me.state.running:
        # On paper now: stopped and started again on real money. Not an operator
        # stop, so nothing is held down afterwards.
        await asyncio.to_thread(fleet.stop, algo_id, reason=f"restarting on real money for {who}", manual=False)
    res = await asyncio.to_thread(fleet.start, algo_id, trigger=f"switch:{who}", mode="live")
    stopped = ", ".join(n for _, n in current)
    if not res.get("ok"):
        late.event(db, "critical", f"SWITCH: '{algo['name']}' did not start ({res.get('detail')})"
                   + (f" after {stopped} was stopped — nothing is trading real money" if stopped else ""),
                   source="api", algo_id=algo_id)
        raise HTTPException(
            status_code=409,
            detail=f"'{algo['name']}' did not start: {res.get('detail')}"
            + (f". {stopped} has been stopped, so nothing is trading real money now." if stopped else ""),
        )
    unarmed = _arm(db, algo).get("detail", "")
    late.event(db, "critical", f"SWITCH: '{algo['name']}' started on REAL MONEY by {who}"
               + (f", replacing {stopped}" if stopped else ""), source="api", algo_id=algo_id)
    res = {**res, "paper_first": _note_paper_first(db, algo, who)}
    return {**res, "mode": "live", "stopped": [i for i, _ in current],
            "detail": f"Real money moved to '{algo['name']}'" + (f" from {stopped}." if stopped else ".")
            + (f" {unarmed}" if unarmed else "")}


@router.post("/{algo_id}/stop")
async def stop_algo(
    algo_id: str, request: Request, principal: Principal = Depends(require_auth)
) -> dict:
    c = ctx()
    if algo_id not in c.fleet.all() and not c.db.algo(algo_id):
        raise HTTPException(status_code=404, detail="no such algorithm")
    ip = client_ip(request)

    def stop() -> dict:
        # A stop is given whatever happens to its records (app/late.py): with the disk full it used to end in
        # its own audit entry, with the program still trading.
        late.audit(c.db, principal.subject, "algo.stop", algo_id, ip, algo_id=algo_id)
        # Disarmed before it is told: the scheduler ticks while it winds up, and would
        # start an armed program it found down.
        c.fleet.disarm(algo_id)
        return c.fleet.stop(algo_id, reason=f"manual:{principal.subject}")

    # Off the event loop: a program gets up to 150s to square off, and the whole
    # desk (every request, the live feed) used to freeze while it did.
    res = await asyncio.to_thread(stop)
    # Say so when no sale was booked, while it can still be sold in the app.
    res = await asyncio.to_thread(trade_watch.after_stop, c.db, algo_id, res)
    detail = late.answer(c.db, str(res.get("detail")))
    if not res.get("ok") or res.get("cut_off"):
        raise HTTPException(status_code=409, detail=detail)
    return {**res, "detail": detail}


def _removable(db, algo_id: str) -> dict:
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    if algo.get("kind") == "builtin":
        raise HTTPException(status_code=409, detail="the built-in build cannot be removed")
    return algo


def _linked_fund(db, algo_id: str) -> tuple[dict | None, bool]:
    """The fund this algorithm's account is in, and whether anything in that fund's books came from it. On paper with no
    cash booked to it, nothing did (fund/nav.py)."""
    fund_models.ensure(db)
    fund_id = fund_models.fund_of_algo(db, algo_id)
    fund = fund_models.get_fund(db, fund_id) if fund_id is not None else None
    if fund is None or fund.get("deleted_at"):
        return None, False
    return fund, any(accounting.build(db, fund_id).algo_equity.get(algo_id, {}).values())


def _removal(c, algo: dict) -> dict:
    """What removing it deletes, what stands in the way of it now, and what the owner is asked before it."""
    db, algo_id = c.db, algo["id"]
    name = algo_meta.view_fields(db, algo)["display_name"]                          # as the Deck shows it
    targets = [t for t in (f"{algo_id}{SHADOW_SUFFIX}", algo_id) if db.algo(t)]     # its shadow goes with it
    running = [t for t in targets if c.fleet.is_running(t)]
    live = [t for t in running if c.fleet.get(t).state.mode == "live"]
    asks = []
    fund, counted = _linked_fund(db, algo_id)
    if counted:
        asks.append({"key": "fund", "text": (
            f"The fund '{fund['name']}' counts partners' money from this algorithm's account. Once it is removed, that "
            f"account stays in the fund at its last value, and the value no longer moves.")})
    left = next((x for x in (trade_watch.may_be_open(db, t) for t in targets if t not in running) if x), None)
    if left:
        asks.append({"key": "trade", "text": trade_watch.left_open_text(left, True)})
    return {
        "algo_id": algo_id, "name": name, "deletes": targets, "versions": len(db.versions(algo_id, limit=1_000_000)),
        "running": bool(running), "fund": fund["name"] if fund else None,
        "blocked": (f"{name} is running on real money. Press Stop first: it sells what it holds and ends. Then remove it."
                    if live else None),
        "asks": asks,
    }


def _may_remove(what: dict, yes: list[str]) -> None:
    if what["blocked"]:
        raise HTTPException(status_code=409, detail=what["blocked"])
    left = [a["text"] for a in what["asks"] if a["key"] not in yes]
    if left:
        raise HTTPException(status_code=status.HTTP_428_PRECONDITION_REQUIRED, detail=f"Not removed. {' '.join(left)}")


@router.get("/{algo_id}/removal")
async def removal(algo_id: str, _p: Principal = Depends(require_owner)) -> dict:
    """What the page shows before an algorithm is removed: how many versions of its code go, and what is asked first."""
    c = ctx()
    return await asyncio.to_thread(_removal, c, _removable(c.db, algo_id))


@router.delete("/{algo_id}")
async def delete_algo(
    algo_id: str, request: Request, yes: list[str] = Query(default=[], max_length=8),
    principal: Principal = Depends(require_owner_step_up),
) -> dict:
    """Take an algorithm off the desk for good: its card, its desk and every stored version of its code. Its trades,
    account values and journal stay.

    One that runs on paper is stopped first; one that runs on real money is not removed, because stopping it sells.
    Nor is one with a real-money trade that may still be open, or whose account a fund counts, until the owner says
    so (``yes``: the keys of _removal's ``asks``; 428 with what is asked otherwise). It used to answer "deleted" with
    the trade still at Angel, and from then on nothing on the desk looked after it or said a word about it."""
    c = ctx()
    db = c.db
    algo = _removable(db, algo_id)
    ip = client_ip(request)

    def remove() -> dict:
        what = _removal(c, algo)
        _may_remove(what, yes)
        # Everything is stopped before anything is deleted: a process whose registration has gone trades on with
        # nothing supervising it. Disarmed first, or the scheduler starts it again meanwhile.
        c.fleet.disarm(*what["deletes"])
        for target in what["deletes"]:
            if c.fleet.is_running(target):
                late.audit(db, principal.subject, "algo.stop", f"{target} (to be removed)", ip, algo_id=target)
                res = c.fleet.stop(target, reason=f"removed by {principal.subject}", force=True)
                if not res.get("ok"):
                    raise HTTPException(status_code=409, detail=f"{what['name']} was not removed: {res.get('detail')}")
        what = _removal(c, algo)        # as it is now: someone may have started it on real money meanwhile
        _may_remove(what, yes)
        fund, counted = _linked_fund(db, algo_id)
        if fund and not counted:        # nothing of it is in the books: the fund does not go on listing it
            fund_models.remove_algo(db, fund["id"], algo_id)
        for target in what["deletes"]:
            db.delete_algo(target)
        c.fleet.sync()                  # drops the supervisors that no longer have a registration behind them
        for target in what["deletes"]:
            algo_meta.forget(db, target)
        return what

    what = await asyncio.to_thread(remove)
    answered = [a["key"] for a in what["asks"]]
    _audit(request, principal, "algo.delete", ", ".join(what["deletes"]) + (f" (asked and answered: {', '.join(answered)})" if answered else ""))
    n = what["versions"]
    db.add_event(
        "warn", f"algorithm '{algo['name']}' removed by {principal.subject}: {n} stored version{'' if n == 1 else 's'} of its "
        f"code deleted; its trades, balances and journal are kept",
        source="api", algo_id=algo_id,
    )
    return {"ok": True, "deleted": what["deletes"], "versions": n}


# ── shadow mode ──────────────────────────────────────────────────────────────


@router.post("/{algo_id}/shadow")
async def set_shadow(
    algo_id: str, body: ShadowRequest, request: Request,
    principal: Principal = Depends(require_owner),
) -> dict:
    """Create or remove a paper twin of this algorithm.

    The shadow is a separate registration pinned to the same source, forced to
    paper and never promotable. It exists to be compared against, so it must
    never be switchable to live: a second engine quietly sending real orders is
    the opposite of what this is for.
    """
    db = ctx().db
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    if algo.get("shadow_of"):
        raise HTTPException(status_code=400, detail="a shadow cannot have a shadow of its own")

    shadow_id = f"{algo_id}{SHADOW_SUFFIX}"

    if not body.enabled:
        if ctx().fleet.is_running(shadow_id):
            raise HTTPException(status_code=409, detail="stop the shadow before removing it")
        db.delete_algo(shadow_id)
        _audit(request, principal, "algo.shadow.remove", shadow_id)
        return {"ok": True, "shadow_algo_id": None}

    version = db.version(algo.get("active_version")) if algo.get("active_version") else None
    if not version and algo.get("kind") != "builtin":
        raise HTTPException(status_code=409, detail="no active version to shadow")

    db.upsert_algo(
        shadow_id,
        f"{algo['name']} (shadow)",
        kind=algo.get("kind") or "uploaded",
        notes=f"paper twin of {algo_id}, for measuring execution drag",
    )
    db.set_algo_fields(shadow_id, shadow_of=algo_id, mode="paper", enabled=0)

    if version:
        # Same bytes as the live one, recorded as already gated: this source
        # passed the gate when it was uploaded and has not changed since.
        shadow_version_id = db.add_version(
            shadow_id, version["source"], version["sha256"], principal.subject
        )
        db.set_version_status(shadow_version_id, versions.STATUS_PASSED, {"inherited_from": version["id"]})
        db.set_algo_fields(shadow_id, active_version=shadow_version_id)

    _audit(request, principal, "algo.shadow.create", shadow_id)
    db.add_event(
        "info",
        f"shadow created for '{algo['name']}' — paper twin measuring execution drag",
        source="api", algo_id=shadow_id,
    )
    return {"ok": True, "shadow_algo_id": shadow_id, **_algo_view(db, db.algo(shadow_id))}


@router.get("/{algo_id}/shadow")
def shadow_comparison(algo_id: str) -> dict:
    db = ctx().db
    algo = db.algo(algo_id)
    if not algo:
        raise HTTPException(status_code=404, detail="no such algorithm")
    shadow_id = f"{algo_id}{SHADOW_SUFFIX}"
    if not db.algo(shadow_id):
        return {"configured": False, "live_algo_id": algo_id, "shadow_algo_id": None}
    return {"configured": True, **shadow.compare(db, algo_id, shadow_id)}
