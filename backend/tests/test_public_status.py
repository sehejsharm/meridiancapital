"""The public status answer: up / degraded / down only, no figures, cached and rate limited."""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

import pytest

from app import backups, public_status
from app.routers import public
from tests.test_api import client  # noqa: F401  (the API fixture)

OPEN = datetime(2026, 11, 20, 11, 0)     # a Friday, in the session
CLOSED = datetime(2026, 11, 22, 11, 0)   # a Sunday


@pytest.fixture(autouse=True)
def _fresh():
    public.reset()
    yield
    public.reset()


def _backup(db, hours: float, off_machine: str = "ok", restore_ok: bool | None = None):
    folder = backups.folder(db)
    folder.mkdir(parents=True, exist_ok=True)
    ts = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    (folder / "last-backup.json").write_text(json.dumps({"ts": ts, "off_machine": off_machine, "verified": True}))
    if restore_ok is not None:
        (folder / "last-restore-test.json").write_text(json.dumps({"ts": ts, "ok": restore_ok}))


def test_feed_grades():
    assert public_status.grade_feed(5, True) == "up"
    assert public_status.grade_feed(60, True) == "degraded"
    assert public_status.grade_feed(600, True) == "down"
    assert public_status.grade_feed(None, True) == "down"
    assert public_status.grade_feed(None, False) == "up"       # nothing to judge outside market hours


def test_market_hours():
    class Db:
        def holidays(self):
            return []
    assert public_status.market_open(Db(), OPEN) is True
    assert public_status.market_open(Db(), CLOSED) is False
    assert public_status.market_open(Db(), OPEN.replace(hour=16)) is False


def test_backup_grades(tmp_db):
    assert public_status.grade_backup(tmp_db) == "down"                       # never backed up
    _backup(tmp_db, 10)
    assert public_status.grade_backup(tmp_db) == "up"
    _backup(tmp_db, 10, off_machine="not set up")
    assert public_status.grade_backup(tmp_db) == "degraded"                   # only on the VM
    _backup(tmp_db, 48)
    assert public_status.grade_backup(tmp_db) == "degraded"
    _backup(tmp_db, 100)
    assert public_status.grade_backup(tmp_db) == "down"
    _backup(tmp_db, 10, restore_ok=False)
    assert public_status.grade_backup(tmp_db) == "degraded"


def test_the_overall_status_is_the_worst_component(tmp_db):
    _backup(tmp_db, 10)
    out = public_status.compute(tmp_db, None, now=CLOSED)
    assert out == {"status": "up", "components": {"api": "up", "feed": "up", "backup": "up"}, "market_open": False}
    out = public_status.compute(tmp_db, None, now=OPEN)       # in the session with no data at all
    assert out["components"]["feed"] == "down" and out["status"] == "down"


def test_the_feed_age_reads_the_chain(tmp_db):
    from engine.clock import now_ist
    from engine.market_feed import K_CHAIN

    tmp_db.kv_set(K_CHAIN, {"ts": (now_ist() - timedelta(seconds=10)).replace(tzinfo=None).isoformat(timespec="seconds")})
    age = public_status.feed_age(tmp_db, None)
    assert age is not None and 5 <= age <= 30


def test_cache_and_limiter():
    t = [0.0]
    cache = public_status.Cached(ttl=15, clock=lambda: t[0])
    calls = []
    make = lambda: calls.append(1) or {"n": len(calls)}  # noqa: E731
    assert cache.get(make) == {"n": 1}
    t[0] = 14
    assert cache.get(make) == {"n": 1}
    t[0] = 16
    assert cache.get(make) == {"n": 2}

    lim = public_status.Limiter(per_min=3, max_tracked=2, clock=lambda: t[0])
    assert [lim.check("a") for _ in range(3)] == [None, None, None]
    assert lim.check("a") > 0
    assert lim.check("b") is None
    t[0] += 61
    assert lim.check("a") is None
    for k in ("c", "d", "e"):
        lim.check(k)
    assert len(lim._hits) <= 2                                 # memory stays bounded


def test_the_endpoint_needs_no_session_and_says_nothing_else(client):  # noqa: F811
    r = client.get("/api/public/status")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"status", "components", "market_open"}
    assert set(body["components"]) == {"api", "feed", "backup"}
    assert all(v in ("up", "degraded", "down") for v in [body["status"], *body["components"].values()])
    text = r.text
    assert not re.search(r"\d", text)                          # no figure, no time, no version, no address
    assert "gk50k" not in text and "version" not in text


def test_the_endpoint_is_behind_the_relay_lock(client):  # noqa: F811
    r = client.get("/api/public/status", headers={"X-Meridian-Relay": "v1.0.bad"})
    assert r.status_code == 403


def test_the_endpoint_is_rate_limited(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(public, "_limiter", public_status.Limiter(per_min=2))
    assert client.get("/api/public/status").status_code == 200
    assert client.get("/api/public/status").status_code == 200
    r = client.get("/api/public/status")
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
