"""Test bootstrap. Environment must be set before engine.config is first imported."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

_TMP = Path(tempfile.mkdtemp(prefix="meridian-test-"))
os.environ["MERIDIAN_DATA_DIR"] = str(_TMP)
os.environ["MERIDIAN_DB_PATH"] = str(_TMP / "test.db")
os.environ.setdefault("MERIDIAN_JWT_SECRET", "x" * 48)
os.environ.setdefault("MERIDIAN_TRADING_MODE", "paper")
# Never let a test tick spawn a real engine against a real broker.
os.environ["MERIDIAN_AUTOSTART"] = "0"
# The built-in is retired in production; most tests still exercise its machinery.
# tests/test_builtin_retired.py checks the retired default itself.
os.environ["MERIDIAN_BUILTIN_RETIRED"] = "0"
# The API refuses every request but /health without a relay secret (app/main.py).
# Test clients present it the way the dashboard's relay does (below).
os.environ.setdefault("MERIDIAN_RELAY_SECRET", "test-relay-" + "r" * 40)
# The API collects and freezes its startup objects (app/gc_tuning.py): once per process in production,
# but a test run starts the app hundreds of times, and each full collection of a big test process
# cost the suite about 40 s. tests/test_gc_tuning.py switches it back on.
os.environ["MERIDIAN_GC_FREEZE"] = "0"

import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

# Tests that are about the relay lock itself turn this off (tests/test_relay_ip.py).
AUTO_RELAY = {"on": True}
_request = TestClient.request


def _request_via_relay(self, method, url, *args, headers=None, **kwargs):
    """Every TestClient call carries a current relay token, as every dashboard call does,
    unless the test sends its own X-Meridian-Relay or switched this off."""
    from app.config import settings
    from app.security import relay_token

    if AUTO_RELAY["on"] and settings.relay_secret:
        given = {k.lower() for k in (headers or {})}
        if "x-meridian-relay" not in given:
            headers = {**(headers or {}), "X-Meridian-Relay": relay_token(settings.relay_secret)}
    return _request(self, method, url, *args, headers=headers, **kwargs)


TestClient.request = _request_via_relay


@pytest.fixture
def tmp_db(tmp_path):
    from shared.db import Database

    return Database(tmp_path / "bus.db")


@pytest.fixture(autouse=True)
def _no_address_lookup(monkeypatch):
    """The housekeeping asks an outside site for this server's address on a trading morning; tests do not."""
    monkeypatch.setattr("app.server_address.real_public_ip", lambda timeout=5.0: None)


@pytest.fixture(autouse=True)
def _no_market_history(monkeypatch):
    """Nor do they ask Yahoo for NIFTY and India VIX, which the after-close housekeeping does; a test gives its own."""
    def refused(url):
        raise OSError("no outside calls in tests")

    monkeypatch.setattr("app.desk_metrics._fetch", refused)
    monkeypatch.setattr("app.desk_metrics._cache", {})


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    """Keep one test's lockout from leaking into the next.

    The limiter is process-global by design — it has to be, to be worth
    anything — so a test that deliberately triggers a lockout would otherwise
    lock out every test that logs in afterwards.
    """
    from app import devices, edge_limit, totp
    from app.security import login_throttle

    def reset() -> None:
        for t in (login_throttle, totp.throttle):
            t._hits.clear()
            t._locked.clear()
            t._strikes.clear()
        edge_limit.reset()
        devices.unknown_budget.reset()
        devices.alert_gate.reset()
        devices._forget()

    reset()
    yield
    reset()
