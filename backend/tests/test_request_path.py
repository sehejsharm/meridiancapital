"""The one pass every request goes through (app/main.py RequestPath): what the older tests do not say.

It took the place of five ``@app.middleware("http")`` functions, which cost more than a small request's own
work. The lock, the limits, the log and the headers have their tests where they always were (test_relay_ip,
test_phase4_auth, test_observability, test_live_feed_process), unchanged.
"""

from __future__ import annotations

import asyncio

import pytest
from fastapi.responses import JSONResponse, PlainTextResponse, StreamingResponse
from fastapi.testclient import TestClient

import app.main as main
from app import feed_main
from tests.test_live_feed_process import api, console  # noqa: F401 (api is a fixture)


@pytest.fixture
def routes():
    """Add a route for one test."""
    before = list(main.app.router.routes)

    def add(path, endpoint, **kw):
        main.app.add_api_route(path, endpoint, **{"methods": ["GET"], **kw})
        return path

    yield add
    main.app.router.routes[:] = before


def _free() -> int:
    return main.app.state.read_slots._value


def test_nothing_starts_a_task_of_its_own_for_every_request():
    """``@app.middleware("http")`` or a BaseHTTPMiddleware would: add the step to RequestPath instead."""
    assert [m.cls.__name__ for m in main.app.user_middleware] == ["RequestPath", "CORSMiddleware"]


@pytest.mark.parametrize("app", [main.app, feed_main.app])
def test_the_frameworks_own_telemetry_is_off(app):
    """It ran for every request with nothing listening, and would send out full paths and queries."""
    assert app._native_telemetry.enabled() is False


def test_a_read_gives_its_slot_back_however_it_ends(api, routes):  # noqa: F811
    async def fine():
        return {"a": 1}

    async def crash():
        raise RuntimeError("no")

    def crash_in_a_thread():
        raise RuntimeError("no")

    fine_, crash_, thread_ = (routes(f"/api/test-{f.__name__}", f) for f in (fine, crash, crash_in_a_thread))
    raw = TestClient(main.app, raise_server_exceptions=False)
    tag = api.get(fine_, headers=console()).headers["etag"]
    for _ in range(main.MAX_CONCURRENT_READS + 1):
        assert api.get(fine_, headers={**console(), "If-None-Match": tag}).status_code == 304
        assert raw.get(crash_, headers=console()).status_code == 500
        assert raw.get(thread_, headers=console()).status_code == 500
        assert api.get("/api/no-such-thing", headers=console()).status_code == 404
        assert api.get("/api/status").status_code in (401, 403)
    assert _free() == main.MAX_CONCURRENT_READS


def test_a_download_does_not_keep_its_slot_while_it_is_sent(api, routes):  # noqa: F811
    """A slot is for working an answer out. Four slow downloads must not stop every other read."""
    seen = []

    async def lines():
        for i in range(3):
            seen.append(_free())
            yield f"line {i}\n"

    async def download():
        seen.append(_free())
        return StreamingResponse(lines(), media_type="text/plain")

    r = api.get(routes("/api/test-download", download), headers=console())
    assert r.text == "line 0\nline 1\nline 2\n"
    assert seen == [main.MAX_CONCURRENT_READS - 1] + [main.MAX_CONCURRENT_READS] * 3


def test_a_json_answer_that_breaks_half_way_is_an_error_not_half_an_answer(api, routes):  # noqa: F811
    """It used to go out as "200 OK" with whatever had been worked out so far."""
    async def parts():
        yield '{"open_positions": [1,'
        raise RuntimeError("the database went away")

    async def broken():
        return StreamingResponse(parts(), media_type="application/json")

    r = TestClient(main.app, raise_server_exceptions=False).get(routes("/api/test-broken", broken), headers=console())
    assert r.status_code == 500 and r.json()["detail"] == "internal error"
    assert _free() == main.MAX_CONCURRENT_READS


def test_a_json_answer_sent_in_parts_arrives_whole_with_its_tag(api, routes):  # noqa: F811
    async def parts():
        for piece in ('{"a": ', "[1, 2", "]}"):
            yield piece

    async def whole():
        return StreamingResponse(parts(), media_type="application/json")

    path = routes("/api/test-parts", whole)
    r = api.get(path, headers=console())
    assert r.json() == {"a": [1, 2]} and r.headers["content-length"] == str(len(r.content))
    again = api.get(path, headers={**console(), "If-None-Match": f'"another", {r.headers["etag"]}'})
    assert again.status_code == 304 and again.content == b"" and "content-type" not in again.headers
    assert again.headers["x-frame-options"] == "DENY" and again.headers["etag"] == r.headers["etag"]


def test_a_routes_own_headers_never_weaken_ours_and_none_is_sent_twice(api, routes):  # noqa: F811
    theirs = {"X-Frame-Options": "ALLOWALL", "Cache-Control": "public", "X-Request-ID": "not-this-one", "ETag": '"x"', "X-Kept": "yes"}

    async def json_():
        return JSONResponse({"a": 1}, headers=theirs)

    async def text():
        return PlainTextResponse("a", headers=theirs)

    for path in (routes("/api/test-json", json_), routes("/api/test-text", text)):
        r = api.get(path, headers={**console(), "X-Request-ID": "mine-0000-0001"})
        names = [k.lower() for k, _ in r.headers.multi_items()]
        assert len(names) == len(set(names)), names
        assert r.headers["x-frame-options"] == "DENY" and r.headers["cache-control"] == "no-store"
        assert r.headers["x-request-id"] == "mine-0000-0001" and r.headers["x-kept"] == "yes"
        assert r.headers["server-timing"].startswith("app;dur=")


def test_a_read_waits_for_a_slot_and_goes_when_one_is_free(api, monkeypatch):  # noqa: F811
    """With every slot taken it waits, and runs once one is given back, first come first served."""
    order = []

    async def inner(scope, receive, send):
        order.append((scope["n"], slots._value))
        await JSONResponse({"n": scope["n"]})(scope, receive, send)

    class State:
        pass

    class App:
        state = State()

    async def nothing(*_):
        return {"type": "http.request", "body": b"", "more_body": False}

    async def go():
        global_app.state.read_slots = slots
        await slots.acquire()
        scope = lambda n: {"type": "http", "method": "GET", "path": "/health2", "headers": [], "app": global_app, "n": n}  # noqa: E731
        waiting = [asyncio.create_task(path._in_turn(main.Request(scope(n)), nothing, nothing)) for n in (1, 2)]
        await asyncio.sleep(0.05)
        assert order == [], "none runs while the slot is taken"
        slots.release()
        await asyncio.gather(*waiting)

    slots, global_app, path = asyncio.Semaphore(1), App(), main.RequestPath(inner)
    asyncio.run(go())
    assert order == [(1, 0), (2, 0)] and slots._value == 1


class _Reads:
    """RequestPath's queue on its own: every read runs until ``done`` is set for it."""

    def __init__(self, slots=4):
        self.running, self.done, self.answers = [], {}, {}
        self.app = type("App", (), {"state": type("S", (), {"read_slots": asyncio.Semaphore(slots), "long_read": asyncio.Semaphore(1)})()})()
        self.path = main.RequestPath(self._work)

    async def _work(self, scope, receive, send):
        self.running.append(scope["n"])
        await self.done.setdefault(scope["n"], asyncio.Event()).wait()
        self.running.remove(scope["n"])
        await JSONResponse({})(scope, receive, send)

    def ask(self, n, path):
        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            if message["type"] == "http.response.start":
                self.answers[n] = message["status"]

        scope = {"type": "http", "method": "GET", "path": path, "headers": [], "app": self.app, "n": n}
        return asyncio.create_task(self.path._in_turn(main.Request(scope), receive, send))

    def finish(self, n):
        self.done.setdefault(n, asyncio.Event()).set()


def test_reports_go_one_at_a_time_and_leave_the_other_slots_free():
    """Four people with a year's report open took every slot, and each figure on every dashboard waited behind them."""
    async def go():
        reads = _Reads()
        tasks = [reads.ask(f"report {i}", path) for i, path in enumerate(["/api/reports", "/api/reports.csv", "/api/reports.pdf", "/api/reports"])]
        await asyncio.sleep(0.02)
        assert reads.running == ["report 0"]
        tasks += [reads.ask(f"poll {i}", "/api/status") for i in range(3)]
        await asyncio.sleep(0.02)
        assert reads.running == ["report 0", "poll 0", "poll 1", "poll 2"], "the polls do not wait for the reports in front of them"
        reads.finish("report 0")
        await asyncio.sleep(0.02)
        assert "report 1" in reads.running and "report 2" not in reads.running
        for n in ("report 1", "report 2", "report 3", "poll 0", "poll 1", "poll 2"):
            reads.finish(n)
        await asyncio.gather(*tasks)
        assert set(reads.answers.values()) == {200} and len(reads.answers) == 7
        assert (reads.app.state.long_read._value, reads.app.state.read_slots._value) == (1, 4)

    asyncio.run(go())


def test_the_two_trade_reports_of_analytics_run_one_after_the_other():
    """The page asks for both at once. Side by side they worked out the same trades twice, for four times the
    processor time; the second one finds what the first has read."""
    async def go():
        reads = _Reads()
        tasks = [reads.ask("execution", "/api/research/execution"), reads.ask("rules", "/api/research/rules"),
                 reads.ask("summary", "/api/research")]
        await asyncio.sleep(0.02)
        assert reads.running == ["execution", "summary"], "the page's other reads do not wait for them"
        reads.finish("execution")
        await asyncio.sleep(0.02)
        assert reads.running == ["summary", "rules"]
        reads.finish("rules")
        reads.finish("summary")
        await asyncio.gather(*tasks)
        assert set(reads.answers.values()) == {200} and len(reads.answers) == 3

    asyncio.run(go())


def test_a_report_that_waited_too_long_or_whose_reader_left_takes_nothing_with_it(monkeypatch):
    async def go():
        monkeypatch.setattr(main, "READ_WAIT_SEC", 0.05)
        reads = _Reads(slots=1)
        first = reads.ask("first", "/api/reports")
        await asyncio.sleep(0.01)
        late, poll = reads.ask("late", "/api/reports"), reads.ask("poll", "/api/status")
        await asyncio.gather(late, poll)
        assert reads.answers == {"late": 503, "poll": 503}
        gone = reads.ask("gone", "/api/reports")
        await asyncio.sleep(0.01)
        gone.cancel()
        await asyncio.gather(gone, return_exceptions=True)
        reads.finish("first")
        await first
        assert (reads.app.state.long_read._value, reads.app.state.read_slots._value) == (1, 1)
        # A report that got its turn and then no slot gives the turn back.
        reads.finish("busy")
        await reads.app.state.read_slots.acquire()
        await reads.ask("no slot", "/api/reports")
        assert reads.answers["no slot"] == 503 and reads.app.state.long_read._value == 1

    asyncio.run(go())


def test_the_long_reads_exist():
    """A route renamed here and not there would quietly go back to taking every slot."""
    assert main.LONG_READS <= set(main.app.openapi()["paths"])


def test_a_large_csv_is_put_together_off_the_event_loop(api, monkeypatch):  # noqa: F811
    import threading

    from app import reports

    where, real = [], reports.to_csv
    monkeypatch.setattr(reports, "to_csv", lambda payload: where.append(threading.current_thread().name) or real(payload))
    loop = []

    async def note():
        loop.append(threading.current_thread().name)
        return {}

    main.app.add_api_route("/api/test-where", note, methods=["GET"])
    assert api.get("/api/test-where", headers=console()).status_code == 200
    main.app.router.routes.pop()
    assert api.get("/api/reports.csv", headers=console()).status_code == 200
    assert where and where[0] != loop[0]
