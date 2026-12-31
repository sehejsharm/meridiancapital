"""Meridian Capital — trading control plane API.

Runs on the Oracle Cloud VM alongside the engine. Serves the Vercel dashboard
over authenticated HTTPS and a WebSocket, supervises the engine process, and
starts and stops it automatically around the NSE session.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import hashlib
import json
import logging
import os
import sqlite3
import time
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import (crypto_store, edge_limit, errors, escalation, gc_tuning, last_run, late, notify, outbox, room, telemetry,
                 tracing, webpush, ws_compress)
from app.config import settings
from app.deps import build_context, ctx
from app.feed import StatusPublisher
from app.notify import Notifier
from app.program_output import ProgramOutput
from app.replay import Archiver
from app.routers import (algos, auth, control, data, desk, desk_tools, fund, history, investor, operators, public,
                         push, reliability, tuning, ws)
from app.security import relay_ok
from app.supervisor import StagingOnly
from app.upkeep import Upkeep
from engine.clock import now_ist
from engine.config import BANNER, BUILD_VERSION
from shared import db as shared_db
from shared import db_watch
from shared.db import Damaged

log = logging.getLogger("meridian.api")
API_VERSION = "1.0.0"


def _structured_logging() -> None:
    """The access log and the error sink write bare JSON lines to stdout (the systemd journal).

    uvicorn configures only its own loggers, so without a handler of their own these lines would be
    dropped (access, INFO) or printed bare by Python's last-resort handler (errors). MERIDIAN_ACCESS_LOG=0
    turns the per-request lines off; errors are always written."""
    import os
    import sys

    for name, level in (("meridian.access", logging.INFO), ("meridian.errors", logging.ERROR)):
        lg = logging.getLogger(name)
        if not lg.handlers:
            h = logging.StreamHandler(sys.stdout)
            h.setFormatter(logging.Formatter("%(message)s"))
            lg.addHandler(h)
        lg.setLevel(level)
        lg.propagate = False
    if os.environ.get("MERIDIAN_ACCESS_LOG", "1").strip() == "0":
        logging.getLogger("meridian.access").disabled = True


_structured_logging()


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """The desk (below), from its start to its end. A database too damaged to start on is said on the phone."""
    started = False
    try:
        async with _desk(app):
            started = True
            yield
    except Damaged as e:
        if not started:
            await asyncio.to_thread(notify.cannot_start, str(e))
        raise


def _journal_alerts(db, level: str, text: str) -> None:
    """An alert channel that stopped answering, or answers again (app/outbox.py)."""
    late.event(db, level, text, source="api")


@contextlib.asynccontextmanager
async def _desk(_app: FastAPI) -> AsyncIterator[None]:
    problems = settings.validate()
    if problems:
        raise RuntimeError("configuration errors: " + "; ".join(problems))
    # The read queue (RequestPath below), made on this event loop.
    _app.state.read_slots = asyncio.Semaphore(MAX_CONCURRENT_READS)
    _app.state.long_read = asyncio.Semaphore(1)
    # asyncio.to_thread's threads. The default is 6 on the server's 2 cores, and a stop holds one for as long as
    # the program takes to sell, up to 150 s: a few stops at once left none for the live figures, the scheduler
    # or a sign-in. They are made only as they are needed.
    asyncio.get_running_loop().set_default_executor(
        ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="meridian-worker"))

    c = build_context()
    # Seal any algorithm code and push secrets still stored in plaintext (no-op without
    # MERIDIAN_DATA_KEY). Reads accept both forms, so a failure here changes nothing.
    try:
        sealed = crypto_store.migrate(c.db)
        if sealed["sources"] or sealed["kv"]:
            late.event(c.db, "info", f"encryption: sealed {sealed['sources']} stored version(s) and "
                                     f"{sealed['kv']} secret setting(s) at rest", source="api")
        if sealed["key"] != "ok":
            log.warning("MERIDIAN_DATA_KEY is %s: algorithm code is stored unencrypted", sealed["key"])
    except Exception:
        log.exception("encryption migration failed; data left as it was")
    # How the run before this one ended: read before anything here writes a newer sign of life.
    last = last_run.begin(c.db)
    late.event(c.db, "info", f"API v{API_VERSION} started ({BUILD_VERSION})", source="api")
    if last and last["level"] != "info":
        late.event(c.db, last["level"], f"restart: {last_run.text(last)}", source="api")
    if not settings.relay_secret:
        log.critical(relay_secret_missing_note())
        late.event(c.db, "critical", "security: " + relay_secret_missing_note(), source="api")
    ws_compress.use_small_windows()
    await c.hub.start()
    # The status, written once a second for the live feed's own process (app/feed.py, app/feed_main.py).
    publisher = StatusPublisher(c.db, c.hub.status_provider, c.hub.snapshot_key)
    await publisher.start()
    late.on_trouble = notify.database_trouble     # the one alert that does not wait for the journal...
    outbox.journal = functools.partial(_journal_alerts, c.db)
    # Before the scheduler: what a program printed before it ended, while the API was down, is read before that
    # program can be started again into the same file.
    kept = room.Room(Path(c.db.path).parent, room.configured(),
                     tell=lambda given_up, free: notify.disk_full(c.db, given_up, free, kept.size))
    programs_out = ProgramOutput(c.db, c.fleet, room=kept)
    await programs_out.start()
    await c.sched.start()
    webpush.attach(c.db, (settings.cors_origins or [""])[0])   # phone notifications, beside Telegram
    escalation.attach(c.db)    # critical alerts stay open until acknowledged (reminders, then escalation)
    notifier = Notifier(c.db, fleet=c.fleet)
    await notifier.start()
    archiver = Archiver(c.db)
    await archiver.start()
    # Heartbeat to the outside monitor, the after-close check, the weekly summary,
    # journal retention and machine warnings. It controls no algorithm.
    c.upkeep = Upkeep(c.db, fleet=c.fleet, dashboard=(settings.cors_origins or [""])[0])
    await c.upkeep.start()
    # Reconcile immediately so a mid-session restart brings the engine back at once.
    try:
        c.sched.tick()
    except Exception:          # tried again within seconds by its own loop; the API comes up whatever happened
        log.exception("the first scheduler tick failed")
    # Startup's objects live as long as the process: frozen, so the collector's full passes skip them.
    gc_tuning.settle_after_startup()
    tidying = gc_tuning.start_tidying()
    shared_db.on_damage = notify.database_damaged     # ...nor this one. Until here, lifespan() says it.
    try:
        yield
    finally:
        last_run.end()
        shared_db.on_damage = None
        outbox.journal = None
        if tidying:
            tidying.cancel()
        gc_tuning.release()
        await c.upkeep.stop()
        await archiver.stop()
        await notifier.stop()
        escalation.attach(None)
        webpush.attach(None)
        await programs_out.stop()
        await c.sched.stop()
        await publisher.stop()
        await c.hub.stop()
        late.event(c.db, "info", "API shutting down (engine left running)", source="api")
        late.flush(c.db)
        with contextlib.suppress(*late.FAILED), late.trying(c.db):
            c.db.keep_searches()


app = FastAPI(
    title="Meridian Capital Control Plane",
    version=API_VERSION,
    description=BANNER,
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    telemetry=telemetry.FRAMEWORK_OFF,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "If-None-Match"],
    expose_headers=["ETag"],
    max_age=600,
)


# A request slower than this is written to the service log with its timing
# (journalctl -u meridian-api | grep "slow request"), so a slow desk can be
# traced to the call that made it slow instead of guessed at.
SLOW_REQUEST_MS = 800.0


def _with_tag(request: Request, start: dict, body: bytes) -> tuple[dict, bytes]:
    """ETag on a GET's JSON answer, and 304 with no body when the dashboard already has that answer.

    The dashboard polls: most polls ask for figures that have not changed since the last one (the day's
    chart, the trade list, the chain outside market hours). They are still worked out here, but only a
    few bytes travel back through the relay instead of the whole answer, and the browser skips parsing
    and redrawing it.
    """
    tag = 'W/"' + hashlib.blake2b(body, digest_size=12).hexdigest() + '"'
    headers = [h for h in start["headers"] if h[0].lower() not in (b"content-length", b"etag")]
    headers.append((b"etag", tag.encode()))
    if tag in [t.strip() for t in (request.headers.get("if-none-match") or "").split(",")]:
        return {**start, "status": 304, "headers": [h for h in headers if h[0].lower() != b"content-type"]}, b""
    headers.append((b"content-length", str(len(body)).encode()))
    return {**start, "headers": headers}, body


# Paths a caller other than the dashboard's relay may reach. /health is the
# outside monitor's; the live WebSocket (not HTTP middleware) is ticket-gated.
OPEN_PATHS = frozenset({"/health"})

# The largest request body read into memory. The relay stops at 2 MB (frontend/app/api/proxy) and the largest
# thing sent is a program's source, 512 KB.
MAX_BODY_BYTES = 4 * 1024 * 1024
TOO_LARGE = "that is too large to send"

# When the relay secret is missing, how often the refusal is written to the service log.
_RELAY_MISSING_LOG_SEC = 300.0
_relay_missing_logged = [float("-inf")]   # monotonic time can be under the interval just after boot


def relay_secret_missing_note() -> str:
    return ("MERIDIAN_RELAY_SECRET is not set: the API refuses every request but /health until it is "
            "(trading and the scheduler are unaffected). Set the same value here and in Vercel, then restart.")


WORKERS = 32

# ── reads queue, actions never do ────────────────────────────────────────────
# One Python process does about a hundred requests a second. Flooded with reads past that (many
# dashboards, a runaway client), every request used to slow down together: an action such as
# a stop or the emergency stop took 0.3-0.4 s instead of 10 ms. Now only this many reads run at
# once; the rest wait their turn, using no CPU while they wait, and a read that cannot start in
# READ_WAIT_SEC is answered 503 so the next poll tries again. Anything that is not a GET (every
# action and change) skips the queue entirely and starts at once.
MAX_CONCURRENT_READS = max(1, int(os.environ.get("MERIDIAN_MAX_CONCURRENT_READS", "4") or 4))
READ_WAIT_SEC = 15.0
# The reads that take most of a second on a year of data go one at a time: four people with a report open
# took all the slots, and every dashboard's figures waited up to 1.7 s for one (measured 22 Dec 2026). So do the two
# that Analytics asks for together: at the same time they took four times the processor time of one after the other
# (1,170 ms against 280, a year of trades, the first time after a start), because Python's lock changes hands with
# every row the database gives, and both worked out the same trades. The page is whole in 2.2 s instead of 4.9.
LONG_READS = frozenset({"/api/reports", "/api/reports.csv", "/api/reports.pdf",
                        "/api/research/execution", "/api/research/rules"})
# Reads that spend their time waiting on outside sites (the news feeds, the public index chart and
# market series), not on this machine's CPU: holding a slot while they wait would slow everything
# else and protect nothing, so they skip the queue.
NETWORK_READS = frozenset({"/api/news", "/api/market/nifty", "/api/desk/metrics", "/api/desk/early-signs",
                           "/api/ticker"})


def _relay_refusal(request: Request) -> Response | None:
    """The API answers only the dashboard's relay: a 403 for anyone else, or None.

    Every REST call the dashboard makes goes through its server-side relay on
    Vercel, which presents the secret. Anything else on the internet — a script, a
    scanner, someone holding a stolen session token — is refused before any route
    runs, so the sign-in route cannot even be reached to guess at.

    Without MERIDIAN_RELAY_SECRET the lock fails closed, per request: the process
    still starts (it runs the scheduler that starts and stops the trading program),
    but nothing except /health is answered, and the service log says why.
    """
    # scope["path"] is what the router dispatches on; request.url is rebuilt from
    # the Host header and must never decide what is let through.
    if request.scope.get("path") in OPEN_PATHS:
        return None
    if settings.relay_secret and relay_ok(request):
        return None
    if not settings.relay_secret:
        now = time.monotonic()
        if now - _relay_missing_logged[0] >= _RELAY_MISSING_LOG_SEC:
            _relay_missing_logged[0] = now
            log.critical(relay_secret_missing_note())
    return JSONResponse(status_code=403, content={"detail": "forbidden"})


def _too_large(request: Request) -> Response | None:
    size = request.headers.get("content-length", "")
    if size.isascii() and size.isdigit() and int(size) > MAX_BODY_BYTES:
        return JSONResponse(status_code=413, content={"detail": TOO_LARGE})
    return None


def _measured(receive: Receive) -> Receive:
    """For a body that does not say its size: refused as soon as what has arrived is past the limit."""
    arrived = 0

    async def piece() -> Message:
        nonlocal arrived
        message = await receive()
        arrived += len(message.get("body", b""))
        if arrived > MAX_BODY_BYTES:
            raise HTTPException(413, TOO_LARGE)
        return message

    return piece


def _route_of(scope) -> str:
    """The matched route's template (``/api/algos/{algo_id}``), never the raw path: no id or query in a log."""
    route = scope.get("route")
    path = getattr(route, "path", None)
    return str(path) if path else "unmatched"


# Every answer, including refusals: a JSON API that is never framed, sniffed, cached, indexed,
# embedded cross-origin, or given browser features. HSTS is safe here: the API is only ever
# served over TLS by Caddy (and a local call ignores it).
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
    "X-Robots-Tag": "noindex, nofollow",
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "Permissions-Policy": "accelerometer=(), camera=(), geolocation=(), gyroscope=(), microphone=(), payment=(), usb=()",
    "X-Permitted-Cross-Domain-Policies": "none",
}
_SECURITY_HEADERS = [(k.lower().encode(), v.encode()) for k, v in SECURITY_HEADERS.items()]
_OURS = frozenset([k for k, _ in _SECURITY_HEADERS] + [b"server-timing", b"x-request-id"])


class _Answer:
    """One request's answer on its way out: its ETag, its headers, its id, and when it was ready."""

    def __init__(self, request: Request, send: Send):
        self.request, self._send = request, send
        self.began = time.perf_counter()
        # One id per request in the answer and the service log, so a WAF or proxy log line can be
        # matched to this API's own. A sane id from upstream (Caddy, the relay) is kept.
        self.id = request.state.request_id = telemetry.request_id(request.headers.get("x-request-id"))
        self.work = db_watch.Work(self.id)                 # what it asked of the database
        self.status = 500                                  # until there is an answer, the request has failed
        self.ms: float | None = None
        self._held: dict | None = None                     # a JSON answer's first message, until its body is here
        self._body: list[bytes] = []

    async def send(self, message: Message) -> None:
        kind = message["type"]
        if kind == "http.response.start":
            if self.request.method == "GET" and message["status"] == 200 and \
                    Headers(raw=message["headers"]).get("content-type", "").startswith("application/json"):
                self._held = message
            else:
                await self._ready(message)
        elif kind == "http.response.body" and self._held is not None:
            self._body.append(message.get("body", b""))
            if not message.get("more_body", False):
                start, body = _with_tag(self.request, self._held, b"".join(self._body))
                self._held = None
                await self._ready(start)
                await self._send({"type": "http.response.body", "body": body})
        else:
            await self._send(message)

    async def _ready(self, start: dict) -> None:
        self.status, self.ms = start["status"], (time.perf_counter() - self.began) * 1000.0
        if self.ms >= SLOW_REQUEST_MS:
            log.warning("slow request %s %s %.0f ms (database %.0f ms in %d statements), request %s", self.request.method,
                        self.request.url.path, self.ms, self.work.ms, self.work.statements, self.id)
        headers = [h for h in start["headers"] if h[0].lower() not in _OURS]
        headers += _SECURITY_HEADERS
        headers += [(b"server-timing", f"app;dur={self.ms:.1f}".encode()), (b"x-request-id", self.id.encode())]
        await self._send({**start, "headers": headers})

    def log(self, span) -> None:
        """One JSON access-log line (app/telemetry.py) and the request counted for the SLO figures."""
        ms = self.ms if self.ms is not None else (time.perf_counter() - self.began) * 1000.0
        route = _route_of(self.request.scope)
        group = telemetry.group_of(route)
        telemetry.metrics.record(group, self.status, ms)
        telemetry.access_log.info(telemetry.log_line(
            level="info", event="request", request_id=self.id, method=self.request.method, route=route, group=group,
            status=self.status, duration_ms=round(ms, 1),
            db_ms=round(self.work.ms, 1), db_statements=self.work.statements,
            principal=getattr(self.request.state, "principal_kind", "none")))
        tracing.set_attribute(span, "http.route", route)
        tracing.set_attribute(span, "http.status_code", self.status)


class RequestPath:
    """What every HTTP request passes on its way in and out, in this order:

    1. an id, the clock, one access-log line, and a tracing span when tracing is configured (app/tracing.py);
    2. on every answer, refusals included: the security headers, and the ETag of a JSON answer;
    3. the relay's lock, and the largest body it may send;
    4. the rate limits per address and account on sign-in and on changes (app/edge_limit.py). Inside the lock,
       so only the dashboard's relay is ever counted;
    5. the read queue. Then CORS and the routes.

    One class, not five ``@app.middleware("http")`` functions as it was: each of those starts a task and a
    message channel of its own for every request, together more than half of what a small request cost.
    """

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":                        # the live WebSocket: gated by its ticket
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        answer = _Answer(request, send)
        watched = db_watch.request.set(answer.work)
        with tracing.span("http.request", **{"http.method": request.method, "meridian.request_id": answer.id}) as sp:
            try:
                refused = _relay_refusal(request) or _too_large(request)
                if refused is None:
                    refused = edge_limit.check(request)
                if "transfer-encoding" in request.headers:
                    receive = _measured(receive)
                if refused is None:
                    await self._in_turn(request, receive, answer.send)
                else:
                    await refused(scope, receive, answer.send)
            finally:
                db_watch.request.reset(watched)
                answer.log(sp)

    async def _in_turn(self, request: Request, receive: Receive, send: Send) -> None:
        """A read waits for one of the slots, a long one for its turn before that, and keeps them until its answer
        begins; anything else starts at once."""
        scope = request.scope
        state = scope["app"].state
        slots: asyncio.Semaphore | None = getattr(state, "read_slots", None)
        path = scope.get("path")
        if slots is None or request.method != "GET" or path in OPEN_PATHS or path in NETWORK_READS:
            await self.app(scope, receive, send)
            return
        holding: list[asyncio.Semaphore] = []

        def let_go() -> None:
            while holding:
                holding.pop().release()

        async def send_and_let_go(message: Message) -> None:
            if message["type"] == "http.response.start":
                let_go()
            await send(message)

        began, waited = time.perf_counter(), False
        try:
            for turn in (state.long_read, slots) if path in LONG_READS else (slots,):
                if turn.locked():
                    waited = True
                    await asyncio.wait_for(turn.acquire(), timeout=began + READ_WAIT_SEC - time.perf_counter())
                else:
                    await turn.acquire()                   # free: taken without waiting
                holding.append(turn)
        except TimeoutError:
            let_go()
            telemetry.metrics.record_queued((time.perf_counter() - began) * 1000.0, True)
            busy = JSONResponse(status_code=503, headers={"Retry-After": "1"},
                                content={"detail": "the control plane is busy; try again in a moment"})
            await busy(scope, receive, send)
            return
        except BaseException:
            let_go()
            raise
        if waited:
            telemetry.metrics.record_queued((time.perf_counter() - began) * 1000.0, False)
        try:
            await self.app(scope, receive, send_and_let_go)
        finally:
            let_go()


app.add_middleware(RequestPath)                            # added last: outside CORS, before everything


app.include_router(auth.router)
app.include_router(operators.router)
app.include_router(operators.roles_router)
app.include_router(data.router)
app.include_router(control.router)
app.include_router(tuning.router)
app.include_router(algos.router)
app.include_router(desk.router)
# Stored trade paths, the market-data chain and imported backtests (app/trade_paths.py, app/backtests.py).
app.include_router(history.router)
app.include_router(reliability.router)
app.include_router(push.router)
# Saved views, trade reviews, the alert centre, the pre-market checklist and planner: annotations only.
app.include_router(desk_tools.router)
# Fund accounting (docs/FUND_ACCOUNTING.md): the control center's books and the investor portal.
app.include_router(fund.router)
app.include_router(investor.router)
app.include_router(ws.router)
# Coarse up/degraded/down for the public status page; no session needed (app/public_status.py).
app.include_router(public.router)


def _local_or_relay(request: Request) -> bool:
    """A call made on the VM itself (the install script's check), or by the dashboard."""
    if relay_ok(request):
        return True
    host = request.client.host if request.client else ""
    # Through Caddy, uvicorn rewrites the client to the visitor's address from
    # X-Forwarded-For, which Caddy always sets; only a direct local call has neither.
    return host in ("127.0.0.1", "::1") and "x-forwarded-for" not in request.headers


@app.get("/health", tags=["meta"])
async def health(request: Request) -> dict:
    """Unauthenticated liveness probe — deliberately exposes no trading data. To
    the internet it says only that the service is up; whether anything is running
    is for the VM itself and the dashboard."""
    if not _local_or_relay(request):
        return {"ok": True, "service": "meridian-api"}
    try:
        running = ctx().sup.state.running
    except RuntimeError:
        running = None
    return {
        "ok": True,
        "service": "meridian-api",
        "version": API_VERSION,
        "engine_running": running,
        "now_ist": now_ist().isoformat(timespec="seconds"),
    }


@app.exception_handler(StagingOnly)
async def staging_only(_request: Request, exc: StagingOnly) -> JSONResponse:
    return JSONResponse(status_code=409, content={"detail": str(exc)})


@app.exception_handler(RequestValidationError)
async def not_valid(_request: Request, exc: RequestValidationError) -> Response:
    """What is wrong with a request, without repeating what was sent, as FastAPI's own answer does (a mistyped
    password, or text that cannot be written as UTF-8). Written as plain ASCII, so the answer never fails."""
    found = [{"type": e.get("type"), "loc": e.get("loc"), "msg": e.get("msg")} for e in exc.errors()]
    return Response(json.dumps({"detail": found}, default=str), status_code=422, media_type="application/json")


@app.exception_handler(OverflowError)
async def number_too_large(request: Request, exc: OverflowError) -> JSONResponse:
    """An id or a limit past what the database can hold (more than 63 bits) names nothing: the caller's
    mistake, answered as one. Any other overflow is ours and goes to the error sink."""
    if "SQLite INTEGER" not in str(exc):
        return await unhandled(request, exc)
    return JSONResponse(status_code=422, content={"detail": "a number in the request is too large"})


# What SQLite says when the database cannot be written, and what that means here.
_REFUSED = {"database or disk is full": "its disk is full", "database is locked": "its database is busy",
            "database table is locked": "its database is busy", "disk I/O error": "its disk reports errors",
            "attempt to write a readonly database": "its database is read-only"}
DAMAGED = ("The server's database is damaged, so this could not be done. " + notify.RESTORE + ". A program that is running "
           "goes on trading: watch its trade in the Angel One app.")


@app.exception_handler(sqlite3.OperationalError)
async def not_saved(request: Request, exc: sqlite3.OperationalError) -> JSONResponse:
    """The database would not take a write: nothing is wrong with the request, or with the route. Said as such,
    with what still works; it used to be "internal error"."""
    why = next((meaning for said, meaning in _REFUSED.items() if said in str(exc)), None)
    if why is None and not isinstance(exc, Damaged):
        return await unhandled(request, exc)
    rid = getattr(request.state, "request_id", None) or telemetry.request_id(None)
    log.error("not saved, %s: %s (request %s)", _route_of(request.scope), exc, rid)
    detail = DAMAGED if why is None else (f"The server cannot save anything right now: {why}. This was not done, or "
                                          f"only in part: look before you do it again. Stop, Flatten and Emergency "
                                          f"stop still work.")
    return JSONResponse(status_code=503, headers={"Retry-After": "5"}, content={"detail": detail, "request_id": rid})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception) -> JSONResponse:
    """The error sink (app/errors.py): a redacted JSON line in the service log, and a journal line per
    fingerprint at most once a minute. The caller gets the request id to quote, nothing else."""
    rid = getattr(request.state, "request_id", None) or telemetry.request_id(None)
    db = None
    with contextlib.suppress(Exception):
        db = ctx().db
    errors.capture(db, exc, _route_of(request.scope), rid)
    return JSONResponse(status_code=500, content={"detail": "internal error", "request_id": rid},
                        headers={"X-Request-ID": rid})
