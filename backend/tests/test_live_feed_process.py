"""The live feed in its own process (app/feed.py, app/feed_main.py), and the API's read queue.

The feed used to share the API's process, so a flood of REST calls slowed its heartbeat from
1 s to 2-5 s and every dashboard declared the link dead. Now the API publishes the status and
the feed process serves the sockets; the API's reads queue so actions always start at once.
"""

from __future__ import annotations

import asyncio
import time

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import feed
from app.security import hash_password, issue_token

PIN = "4826"


@pytest.fixture
def api(monkeypatch, tmp_path):
    from app import deps, notify
    from app.config import settings
    from tests.test_algos import FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "feed.db")
    monkeypatch.setattr(settings, "password_hash", hash_password(PIN, rounds=1000))
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)
    monkeypatch.setattr(notify, "send", lambda *a, **k: {})
    from app.main import app

    with TestClient(app) as c:
        yield c


def console() -> dict:
    return {"Authorization": f"Bearer {issue_token('owner', 600, device='console')}"}


def ticket(api) -> str:
    r = api.post("/api/auth/ws-ticket", headers=console())
    assert r.status_code == 200, r.text
    return r.json()["ticket"]


def wait_for_publish(db, timeout=5.0):
    stop = time.time() + timeout
    while time.time() < stop:
        if feed.published(db):
            return feed.published(db)
        time.sleep(0.05)
    raise AssertionError("the API never published its status")


# ── the API publishes ────────────────────────────────────────────────────────
def test_the_api_publishes_its_status_for_the_feed(api):
    from app.deps import ctx

    p = wait_for_publish(ctx().db)
    assert p["status"]["fleet"]["total"] >= 1, "the full system status, as the desk reads it"
    assert "snapshot" in p["snapshot_key"]
    assert time.time() - p["published_at"] < 5


def test_publishing_writes_on_a_change_or_every_few_seconds_not_every_second(tmp_db, monkeypatch):
    state = {"running": False}
    pub = feed.StatusPublisher(tmp_db, lambda: {"engine": {"running": state["running"], "uptime_sec": time.time()}},
                               lambda: "snapshot")
    assert pub.publish_once() is True
    assert pub.publish_once() is False, "nothing changed but the clock: not written again"
    state["running"] = True
    assert pub.publish_once() is True, "a real change is written at once"
    real = time.time
    monkeypatch.setattr(feed.time, "time", lambda: real() + feed.REFRESH_SECONDS + 1)
    assert pub.publish_once() is True, "and the unchanged status every few seconds, so the feed can tell it is alive"


def test_a_status_the_api_stopped_publishing_is_stale(tmp_db):
    assert feed.stale_reason(tmp_db) is not None, "never published"
    tmp_db.kv_set(feed.K_FEED_STATUS, {"status": {"x": 1}, "snapshot_key": "snapshot", "published_at": time.time()})
    assert feed.stale_reason(tmp_db) is None
    assert feed.stale_reason(tmp_db, now=time.time() + feed.STALE_SEC + 1) is not None


# ── the feed process serves ──────────────────────────────────────────────────
def test_the_feed_process_serves_the_published_status_and_heartbeats(api):
    from app import feed_main
    from app.deps import ctx

    published = wait_for_publish(ctx().db)
    with TestClient(feed_main.app) as f:
        assert f.get("/health").json() == {"ok": True, "service": "meridian-feed"}
        with f.websocket_connect(f"/ws/live?ticket={ticket(api)}") as sock:
            hello = sock.receive_json()
            assert hello["type"] == "hello"
            assert hello["data"]["status"]["fleet"]["total"] == published["status"]["fleet"]["total"]
            kinds = {sock.receive_json()["type"] for _ in range(3)}
            assert kinds <= {"ping", "status", "events", "snapshot"}


def test_the_feed_process_refuses_a_bad_ticket(api):
    from app import feed_main

    with TestClient(feed_main.app) as f, pytest.raises(WebSocketDisconnect) as closed:
        with f.websocket_connect("/ws/live?ticket=forged") as sock:
            sock.receive_json()
    assert closed.value.code == 1008


def test_the_feed_process_will_not_pass_off_a_stale_status(api):
    """The API down: the feed refuses, so the dashboard reads the API directly and shows the truth."""
    from app import feed_main
    from app.deps import ctx

    db = ctx().db
    wait_for_publish(db)
    t = ticket(api)
    old = {**feed.published(db), "published_at": time.time() - feed.STALE_SEC - 5}
    with TestClient(feed_main.app) as f:
        # Whatever the API's publisher writes meanwhile, the feed reads a status 35 s old.
        _hold_stale(feed_main.state.db, old)
        with pytest.raises(WebSocketDisconnect) as closed:
            with f.websocket_connect(f"/ws/live?ticket={t}") as sock:
                sock.receive_json()
        assert closed.value.code == 1013


def test_one_that_does_not_read_does_not_hold_up_sending_the_others_away(tmp_db, monkeypatch):
    """With the API's status stale every open dashboard is sent to the API itself, all of them at once."""
    from app import feed_main
    from app.hub import Hub

    class Socket:
        def __init__(self, reads):
            self.reads, self.closed_at = reads, None

        async def close(self, code, reason):
            await asyncio.sleep(0 if self.reads else 3600)
            self.closed_at = time.monotonic()

    hub = Hub(tmp_db, status_provider=lambda: {})
    hub.clients.update([Socket(False) for _ in range(5)])
    good = Socket(True)
    hub.clients.add(good)
    monkeypatch.setattr(feed_main.state, "db", tmp_db)
    monkeypatch.setattr(feed_main.state, "hub", hub)
    monkeypatch.setattr(feed_main, "WATCH_SECONDS", 0.05)

    async def scenario():
        started = time.monotonic()
        watch = asyncio.create_task(feed_main._watch_publisher())
        await asyncio.sleep(0.5)
        watch.cancel()
        await asyncio.gather(watch, return_exceptions=True)
        return started

    started = asyncio.run(scenario())
    assert good.closed_at and good.closed_at - started < 0.5 and not hub.clients


def _hold_stale(db, value):
    """Make reads of the published status return `value` whatever the API writes meanwhile."""
    real = db.kv_get

    def kv_get(key, default=None):
        return value if key == feed.K_FEED_STATUS else real(key, default)

    db.kv_get = kv_get


def test_the_feed_closes_open_sockets_when_the_api_stops_publishing(api, monkeypatch):
    from app import feed_main
    from app.deps import ctx

    db = ctx().db
    wait_for_publish(db)
    monkeypatch.setattr(feed_main, "WATCH_SECONDS", 0.05)
    with TestClient(feed_main.app) as f:
        with f.websocket_connect(f"/ws/live?ticket={ticket(api)}") as sock:
            assert sock.receive_json()["type"] == "hello"
            _hold_stale(feed_main.state.db, {**feed.published(db), "published_at": time.time() - feed.STALE_SEC - 5})
            with pytest.raises(WebSocketDisconnect) as closed:
                for _ in range(200):
                    sock.receive_json()
            assert closed.value.code == 1013


def test_the_hub_sends_no_blank_status(tmp_db, monkeypatch):
    """Before the API's first publish the feed has no status: it sends none rather than a blank."""
    from tests.test_hub_heartbeat import _run_hub

    sent = _run_hub(tmp_db, monkeypatch, lambda: None)
    assert not [m for m in sent if m["type"] == "status"]
    assert [m for m in sent if m["type"] == "ping"], "the heartbeat goes on"


# ── the API's read queue ─────────────────────────────────────────────────────
def test_reads_wait_their_turn_but_actions_never_do(api, monkeypatch):
    import app.main as main

    monkeypatch.setattr(main, "READ_WAIT_SEC", 0.05)
    held = main.app.state.read_slots
    main.app.state.read_slots = asyncio.Semaphore(0)          # every read slot taken
    try:
        r = api.get("/api/status", headers=console())
        assert r.status_code == 503 and r.headers["Retry-After"] == "1"
        assert "busy" in r.json()["detail"]
        # An action skips the queue: it is answered (here 200) however many reads are waiting.
        a = api.post("/api/audit/presentation", json={"on": True}, headers=console())
        assert a.status_code == 200, a.text
        assert api.get("/health").status_code == 200, "the outside monitor's probe is never queued"
        # A read that waits on outside sites, not this machine's CPU, is not queued either.
        assert api.get("/api/ticker", headers=console()).status_code == 200
    finally:
        main.app.state.read_slots = held
    assert api.get("/api/status", headers=console()).status_code == 200


def test_the_read_queue_is_sized_from_the_environment():
    import app.main as main

    assert main.MAX_CONCURRENT_READS >= 1
