"""Reliability: crash loops, Angel API errors, feed divergence and uptime (app/reliability.py)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field

from app import close_check, crypto_store, early_signs, escalation, health, notify, reliability, telemetry
from app.deps import ctx
from app.security import Principal, client_ip, require_auth

router = APIRouter(prefix="/api/reliability", tags=["reliability"], dependencies=[Depends(require_auth)])


class AckRequest(BaseModel):
    key: str = Field(min_length=1, max_length=200)


@router.get("")
def get_reliability(
    days: int = Query(30, ge=1, le=120),
    algo: str | None = Query(None, max_length=80),
) -> dict:
    db = ctx().db
    out = reliability.report(db, days=days, algo_id=algo)
    # What the real-money figures were matched against, and when: the same summary
    # the Blotter and Reports show (app/ledger.reconciliation_summary).
    from app import ledger

    aid = out.get("algo_id")
    rows = ledger.reconcile(db, db.trades(limit=5000, algo_id=aid)) if aid else []
    out["reconciliation"] = ledger.reconciliation_summary(db, rows, aid)
    # Critical alerts still waiting for an acknowledgement (app/escalation.py).
    out["escalation"] = escalation.state(db)
    return out


@router.post("/ack")
async def acknowledge(body: AckRequest, request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """Acknowledge an alert once the operator has seen it.

    ``key`` is a crash loop's banner key (takes it off the banner and stops the reminders for open
    crash-loop alerts), an escalation alert's id (``al-…``: stops its reminders and escalation), or
    ``all`` (every open critical alert)."""
    c = ctx()
    if not body.key.startswith("al-") and body.key != "all":
        reliability.acknowledge(c.db, body.key)
        reliability.clear_cache()
        # The alert centre shows who took it off the banner, and when (app/alert_centre.py).
        from app import alert_centre

        alert_centre.record_banner_ack(c.db, body.key, principal.subject)
    acked = escalation.acknowledge(c.db, body.key, principal.subject)
    c.db.audit(principal.subject, "reliability.ack", body.key, client_ip(request))
    if acked:
        c.db.add_event("info", f"{len(acked)} critical alert(s) acknowledged by {principal.subject}; reminders stopped",
                       source="api")
    return {"ok": True, "alerts": reliability.banner_alerts(c.db), "acknowledged": acked,
            "escalation": escalation.state(c.db)}


@router.get("/alerts")
def alert_channels() -> dict:
    """Which alert channels are configured (never the secrets themselves), and the escalation state:
    the policy, the open critical alerts with their next reminder, and the recently closed."""
    return {"channels": notify.channels(), "kinds": sorted(notify.TITLES),
            "escalation": escalation.state(ctx().db)}


@router.post("/alerts/test")
async def test_alert(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    c = ctx()
    c.db.audit(principal.subject, "alerts.test", "", client_ip(request))
    import asyncio

    return await asyncio.to_thread(notify.test_message, c.db)


@router.get("/slo")
async def slo() -> dict:
    """The SLO section: availability, latency p50/p95 per route group over the last hour, and feed
    freshness in market hours, from the API's own measurements (app/telemetry.py; in memory, so they
    start again when the API restarts)."""
    return telemetry.metrics.slo()


@router.get("/early-signs")
def get_early_signs() -> dict:
    """The risk register's early signs of trouble, each read now from what the desk records (app/early_signs.py)."""
    return early_signs.report(ctx().db)


@router.get("/host")
async def host() -> dict:
    """The machine (processor, memory, disk) and the desk's housekeeping: the outside
    heartbeat, the last after-close check, journal retention."""
    import asyncio

    c = ctx()
    machine = await asyncio.to_thread(health.host, c.db)
    upkeep = c.upkeep.status() if c.upkeep is not None else None
    # Whether the algorithms' code is encrypted at rest (MERIDIAN_DATA_KEY), for the Server card.
    encryption = await asyncio.to_thread(crypto_store.status, c.db)
    return {"machine": machine, "upkeep": upkeep, "encryption": encryption}


@router.get("/close-check")
def get_close_check(day: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$")) -> dict:
    """The after-close check for one day (the latest when no day is named)."""
    c = ctx()
    found = c.db.kv_get(close_check.key(day) if day else close_check.K_LATEST, None)
    return {"check": found}


@router.post("/close-check/run")
async def run_close_check(request: Request, principal: Principal = Depends(require_auth)) -> dict:
    """Run the check now. Angel is asked only if nothing is running (a second login
    would log a running program out) and the credentials are in the server's settings."""
    import asyncio

    from engine.clock import now_ist

    c = ctx()
    c.db.audit(principal.subject, "close_check.run", "", client_ip(request))
    c.fleet.refresh()
    running = any(s.state.running for s in c.fleet.all().values())
    day = now_ist().date().isoformat()
    angel = getattr(c.upkeep, "angel", close_check.ask_angel)
    result = await asyncio.to_thread(lambda: close_check.run(c.db, day, running=running, angel=angel))
    c.db.add_event({"ok": "ok", "check": "warn", "problem": "critical"}[result["status"]],
                   close_check.headline(result) + f" (run by {principal.subject})", source="api")
    return {"check": result}
