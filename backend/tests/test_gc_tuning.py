"""The collector's full passes skip what startup made (app/gc_tuning.py).

Under load a full pass over everything the API holds froze it for 65-76 ms, every request, action and
the live feed with it. Collected once and frozen after startup, the same pass took about 10 ms
(measured 20 Dec 2026). Frozen objects are handed back at shutdown.
"""

from __future__ import annotations

import gc

import pytest

from app import gc_tuning


@pytest.fixture(autouse=True)
def freezing_on(monkeypatch):
    """The suite switches it off (tests/conftest.py); here it is what is tested."""
    monkeypatch.setenv("MERIDIAN_GC_FREEZE", "1")


def test_startup_objects_are_frozen_and_handed_back():
    try:
        assert gc_tuning.settle_after_startup() > 0
        assert gc.get_freeze_count() > 0
    finally:
        gc_tuning.release()
    assert gc.get_freeze_count() == 0


def test_the_api_freezes_after_startup_and_releases_at_shutdown(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app import deps, notify
    from app.config import settings
    from app.security import hash_password
    from tests.test_algos import FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "gc.db")
    monkeypatch.setattr(settings, "password_hash", hash_password("123456", rounds=1000))
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)
    monkeypatch.setattr(notify, "send", lambda *a, **k: {})
    from app.main import app

    seen = []
    with TestClient(app):
        seen.append(gc.get_freeze_count())
    assert seen[0] > 0, "frozen once the API has started"
    assert gc.get_freeze_count() == 0, "and handed back when it stops"


def test_the_feed_process_does_the_same(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import feed_main
    from app.config import settings

    monkeypatch.setattr(settings, "db_path", tmp_path / "feed.db")

    with TestClient(feed_main.app):
        assert gc.get_freeze_count() > 0
    assert gc.get_freeze_count() == 0


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("MERIDIAN_GC_FREEZE", "0")
    assert gc_tuning.settle_after_startup() == 0
    assert gc.get_freeze_count() == 0
