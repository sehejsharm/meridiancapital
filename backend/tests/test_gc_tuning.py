"""The collector's full passes skip what startup made (app/gc_tuning.py).

Under load a full pass over everything the API holds froze it for 65-76 ms, every request, action and
the live feed with it. Collected once and frozen after startup, the same pass took about 10 ms
(measured 20 Dec 2026). Frozen objects are handed back at shutdown.
"""

from __future__ import annotations

import asyncio
import gc
import threading
import weakref

import pytest
from fastapi.testclient import TestClient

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


@pytest.fixture(params=["main", "feed_main"])
def served(request, monkeypatch, tmp_path):
    """The API and the live feed's own process, each to be started with ``with TestClient(served)``."""
    import importlib

    from app import deps, notify
    from app.config import settings
    from app.security import hash_password
    from tests.test_algos import FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "gc.db")
    monkeypatch.setattr(settings, "password_hash", hash_password("123456", rounds=1000))
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)
    monkeypatch.setattr(notify, "send", lambda *a, **k: {})
    return importlib.import_module(f"app.{request.param}").app


def test_both_processes_freeze_after_startup_and_release_at_shutdown(served):
    with TestClient(served):
        assert gc.get_freeze_count() > 0, "frozen once it has started"
    assert gc.get_freeze_count() == 0, "and handed back when it stops"


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("MERIDIAN_GC_FREEZE", "0")
    assert gc_tuning.settle_after_startup() == 0
    assert gc.get_freeze_count() == 0
    assert gc_tuning.start_tidying() is None


def test_what_only_a_cycle_holds_is_collected_every_few_minutes(monkeypatch):
    """The collector of Python 3.14.0 to 3.14.4 let the closed connections of the live feed pile up."""
    monkeypatch.setattr(gc_tuning, "TIDY_SECONDS", 0.05)
    failed, real = [], gc_tuning.tidy

    def tidy():
        if not failed:
            failed.append(1)
            raise RuntimeError("once")
        return real()

    monkeypatch.setattr(gc_tuning, "tidy", tidy)

    class Connection:
        pass

    async def main():
        task = gc_tuning.start_tidying()
        gc.disable()
        try:
            left = Connection()
            left.protocol = left
            gone = weakref.ref(left)
            del left
            assert gone() is not None
            for _ in range(100):
                await asyncio.sleep(0.02)
                if gone() is None:
                    break
            assert gone() is None and failed, "and one failure does not end it"
        finally:
            gc.enable()
            task.cancel()

    asyncio.run(main())


def test_both_processes_tidy_while_they_serve(served, monkeypatch):
    monkeypatch.setattr(gc_tuning, "TIDY_SECONDS", 0.05)
    done = threading.Event()
    monkeypatch.setattr(gc_tuning, "tidy", done.set)
    with TestClient(served):
        assert done.wait(5)
    done.clear()
    assert not done.wait(0.3), "and stops with it"


def test_a_dashboards_compressor_is_small(served, monkeypatch):
    """uvicorn's own takes 256 KB for every open dashboard and compresses this feed no better (app/ws_compress.py)."""
    from uvicorn.protocols.websockets import websockets_impl

    monkeypatch.setattr(websockets_impl, "ServerPerMessageDeflateFactory", None)
    with TestClient(served):
        factory = websockets_impl.ServerPerMessageDeflateFactory()
        # What Chrome offers, what Safari and Firefox offer, and a window of the client's own choosing.
        for offer in ([("client_max_window_bits", None)], [], [("client_max_window_bits", "10"), ("server_max_window_bits", "11")]):
            answer, extension = factory.process_request_params(offer, [])
            assert extension.local_max_window_bits <= 12 and extension.compress_settings == {"memLevel": 5}, answer
            assert dict(answer)["server_max_window_bits"] in ("11", "12")
