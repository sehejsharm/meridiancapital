"""Structured access logs, request ids, the error sink, tracing hooks and the SLO figures."""

from __future__ import annotations

import contextlib
import json
import logging
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app import errors, telemetry, tracing
from tests.test_api import auth, client  # noqa: F401  (the API fixtures)


class Lines(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines: list[str] = []

    def emit(self, record):
        self.lines.append(record.getMessage())


@pytest.fixture
def access():
    h = Lines()
    lg = logging.getLogger("meridian.access")
    lg.addHandler(h)
    was = lg.disabled
    lg.disabled = False
    yield h
    lg.removeHandler(h)
    lg.disabled = was


@pytest.fixture
def error_lines():
    h = Lines()
    lg = logging.getLogger("meridian.errors")
    lg.addHandler(h)
    yield h
    lg.removeHandler(h)


@pytest.fixture(autouse=True)
def _clean():
    telemetry.metrics.clear()
    errors.reset()
    yield
    tracing.set_tracer(None)


def _lines(h) -> list[dict]:
    return [json.loads(x) for x in h.lines]


# ── pure parts ───────────────────────────────────────────────────────────────

def test_route_groups():
    assert telemetry.group_of("/api/algos/{algo_id}/start") == "algos"
    assert telemetry.group_of("/api/reliability/slo") == "reliability"
    assert telemetry.group_of("/health") == "health"
    assert telemetry.group_of("unmatched") == "unmatched"
    assert telemetry.group_of("/") == "root"


def test_request_ids():
    assert telemetry.request_id("abc12345-xyz") == "abc12345-xyz"
    for bad in (None, "", "short", "has space in it", "x" * 80, "evil\nline-injected"):
        rid = telemetry.request_id(bad)
        assert rid != bad and len(rid) == 16


def test_log_lines_are_redacted_json():
    line = json.loads(telemetry.log_line(event="x", detail="password=hunter2 from 203.0.113.9", n=3))
    assert "hunter2" not in line["detail"] and "203.0.113.9" not in line["detail"] and line["n"] == 3


def test_slo_percentiles_and_availability():
    t = [1000.0]
    m = telemetry.Metrics(clock=lambda: t[0])
    for ms in range(1, 101):
        m.record("algos", 200, float(ms))
    m.record("algos", 500, 5.0)
    m.record("trades", 304, 10.0)
    t[0] += 10
    out = m.slo()
    algos = next(g for g in out["groups"] if g["group"] == "algos")
    assert algos["requests"] == 101 and algos["errors"] == 1
    assert 49 <= algos["p50_ms"] <= 52 and 94 <= algos["p95_ms"] <= 97
    assert out["requests"] == 102 and out["availability_pct"] == round(100 * 101 / 102, 2)
    t[0] += 3700                                              # an hour later the window is empty
    assert m.slo()["requests"] == 0 and m.slo()["availability_pct"] is None


def test_feed_freshness_is_sampled_only_in_market_hours(tmp_db):
    assert telemetry.sample_feed(tmp_db, None, now=datetime(2026, 11, 22, 11, 0)) is None     # Sunday
    assert telemetry.sample_feed(tmp_db, None, now=datetime(2026, 11, 20, 11, 0)) is False    # open, no data
    assert telemetry.metrics.slo()["feed"] == {"samples": 1, "fresh_pct": 0.0, "last_fresh": False}


def test_errors_are_grouped_and_filed_at_most_once_a_minute(tmp_db, error_lines):
    t = [0.0]

    def boom():
        raise ValueError("secret=abc123 at 10.1.2.3")

    excs = []
    for _ in range(3):
        try:
            boom()
        except ValueError as e:
            excs.append(e)
    first = errors.capture(tmp_db, excs[0], "/api/x/{id}", "req-00000001", clock=lambda: t[0])
    t[0] = 10
    second = errors.capture(tmp_db, excs[1], "/api/x/{id}", "req-00000002", clock=lambda: t[0])
    t[0] = 70
    third = errors.capture(tmp_db, excs[2], "/api/x/{id}", "req-00000003", clock=lambda: t[0])
    assert first["filed"] and not second["filed"] and third["filed"] and third["repeats"] == 1
    assert first["fingerprint"] == second["fingerprint"]
    filed = [e["message"] for e in tmp_db.events(limit=10) if e["message"].startswith("API error")]
    assert len(filed) == 2 and "1 more since the last report" in filed[0]
    assert all("abc123" not in m and "10.1.2.3" not in m for m in filed)       # the exception text never
    logged = _lines(error_lines)
    assert len(logged) == 3 and logged[0]["error"] == "ValueError" and logged[0]["request_id"] == "req-00000001"
    assert all("abc123" not in json.dumps(x) and "10.1.2.3" not in json.dumps(x) for x in logged)


class FakeSpan:
    def __init__(self, name, attributes):
        self.name, self.attributes = name, dict(attributes)

    def set_attribute(self, k, v):
        self.attributes[k] = v


class FakeTracer:
    def __init__(self):
        self.spans: list[FakeSpan] = []

    @contextlib.contextmanager
    def start_as_current_span(self, name, attributes=None):
        s = FakeSpan(name, attributes or {})
        self.spans.append(s)
        yield s


def test_tracing_is_a_no_op_unless_configured(monkeypatch):
    monkeypatch.delenv("MERIDIAN_OTEL_ENABLED", raising=False)
    assert tracing.configure() is False
    with tracing.span("x", a=1) as s:
        assert s is None
    monkeypatch.setenv("MERIDIAN_OTEL_ENABLED", "1")
    import builtins

    real = builtins.__import__

    def no_otel(name, *a, **k):
        if name.startswith("opentelemetry"):
            raise ImportError(name)
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_otel)
    assert tracing.configure() is False                       # asked for, not installed: still off


# ── through the API ──────────────────────────────────────────────────────────

def test_every_request_writes_one_json_line_with_the_route_template(client, auth, access):  # noqa: F811
    r = client.get("/api/algos/no-such-algo?q=hunter2", headers={**auth, "X-Request-ID": "trace-0000-0001"})
    assert r.headers["X-Request-ID"] == "trace-0000-0001"
    line = [x for x in _lines(access) if x["request_id"] == "trace-0000-0001"][0]
    assert line["event"] == "request" and line["method"] == "GET" and line["status"] == r.status_code
    assert "{" in line["route"] and "no-such-algo" not in line["route"] and line["group"] == "algos"
    assert line["principal"] == "owner" and isinstance(line["duration_ms"], float)
    text = json.dumps(line)
    assert "hunter2" not in text and "Bearer" not in text and "authorization" not in text.lower()


def test_an_anonymous_or_refused_request_is_logged_without_a_principal(client, access):  # noqa: F811
    client.get("/api/status")
    client.get("/api/nothing-here", headers={"X-Meridian-Relay": "v1.0.bad"})
    lines = _lines(access)
    assert lines[-2]["principal"] == "none" and lines[-2]["status"] == 401
    assert lines[-1]["route"] == "unmatched" and lines[-1]["status"] == 403


def test_the_slo_endpoint_reports_the_api_s_own_requests(client, auth):  # noqa: F811
    for _ in range(3):
        client.get("/api/status", headers=auth)
    body = client.get("/api/reliability/slo", headers=auth).json()
    assert body["requests"] >= 3 and body["availability_pct"] is not None
    groups = {g["group"]: g for g in body["groups"]}
    assert groups["status"]["requests"] >= 3 and groups["status"]["p95_ms"] is not None
    assert set(body["feed"]) == {"samples", "fresh_pct", "last_fresh"}
    assert client.get("/api/reliability/slo").status_code == 401


def test_an_unhandled_error_goes_to_the_sink_with_the_request_id(client, error_lines):  # noqa: F811
    from app.deps import ctx
    from app.main import app

    async def boom():
        raise RuntimeError("database said: password=letmein")

    app.add_api_route("/api/test-boom", boom, methods=["GET"])
    try:
        raw = TestClient(app, raise_server_exceptions=False)
        r = raw.get("/api/test-boom", headers={"X-Request-ID": "boom-0000-0001"})
    finally:
        app.router.routes[:] = [rt for rt in app.router.routes if getattr(rt, "path", "") != "/api/test-boom"]
    assert r.status_code == 500 and r.json() == {"detail": "internal error", "request_id": "boom-0000-0001"}
    line = [e for e in ctx().db.events(limit=10) if e["message"].startswith("API error RuntimeError")][0]
    assert "/api/test-boom" in line["message"] and "boom-0000-0001" in line["message"]
    assert "letmein" not in line["message"]
    assert _lines(error_lines)[-1]["route"] == "/api/test-boom"


def test_a_configured_tracer_gets_a_span_per_request(client):  # noqa: F811
    fake = FakeTracer()
    tracing.set_tracer(fake)
    client.get("/health", headers={"X-Request-ID": "span-0000-0001"})
    s = [x for x in fake.spans if x.attributes.get("meridian.request_id") == "span-0000-0001"][0]
    assert s.name == "http.request" and s.attributes["http.route"] == "/health" and s.attributes["http.status_code"] == 200
    assert not any("relay" in k.lower() or "authorization" in k.lower() for k in s.attributes)
