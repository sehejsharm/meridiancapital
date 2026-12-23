"""Who may change the trading calendar, and how a day is written in it."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app import operators
from engine.clock import now_ist
from tests.auth_helpers import approve, device_headers
from tests.test_operators import client, owner  # noqa: F401  (fixtures)

PW = "a-long-password-1"


@pytest.fixture
def as_role(client):  # noqa: F811
    def sign_in(role: str) -> dict:
        from app.deps import ctx

        operators.create(ctx().db, f"the-{role}", PW, None, by="test", role=role)
        approve()
        r = client.post("/api/auth/login", json={"operator": f"the-{role}", "password": PW}, headers=device_headers())
        return {"Authorization": f"Bearer {r.json()['token']}"}
    return sign_in


def _day(n: int = 0) -> str:
    return (now_ist().date() + timedelta(days=n)).isoformat()


def _events() -> list[str]:
    from app.deps import ctx

    return [e["message"] for e in ctx().db.events(50)]


def _changes(day: str) -> list[tuple[str, str, dict | None]]:
    return [("POST", "/api/control/holidays", {"day": day, "label": "Closed"}),
            ("DELETE", f"/api/control/holidays/{day}", None),
            ("POST", "/api/control/special-sessions", {"day": day, "open": "18:00", "close": "19:15"}),
            ("DELETE", f"/api/control/special-sessions/{day}", None)]


def test_todays_entry_takes_the_right_to_start_and_stop(client, as_role):  # noqa: F811
    """It starts or stops programs within seconds: Ops, who may do neither, keeps the calendar of the days to come."""
    ops, trader = as_role("ops"), as_role("trader")
    assert client.post("/api/control/halt", json={}, headers=ops).status_code == 403
    for method, url, body in _changes(_day()):
        r = client.request(method, url, json=body, headers=ops)
        assert r.status_code == 403 and "start and stop them" in r.json()["detail"], url
    # However the day is written.
    assert client.post("/api/control/holidays", json={"day": _day().replace("-", "")}, headers=ops).status_code == 403
    for who, day in ((ops, _day(3)), (trader, _day()), (trader, _day(3))):
        assert [client.request(m, u, json=b, headers=who).status_code for m, u, b in _changes(day)] == [200] * 4


def test_the_journal_says_who_changed_the_calendar(client, as_role):  # noqa: F811
    trader = as_role("trader")
    for method, url, body in _changes(_day()):
        client.request(method, url, json=body, headers=trader)
    said = [m for m in _events() if "the-trader" in m and _day() in m]
    assert len(said) == 4


def test_a_day_is_kept_as_it_is_looked_up(client, owner):  # noqa: F811
    for typed in ("20270126", "2027-W04-2", " 2027-01-26 "):
        days = client.post("/api/control/holidays", json={"day": typed, "label": "Republic Day"}, headers=owner).json()["holidays"]
        assert [h["day"] for h in days if h["label"] == "Republic Day" and h["source"] == "operator"] == ["2027-01-26"]
        r = client.post("/api/control/special-sessions", json={"day": typed, "open": "18:00", "close": "19:15"}, headers=owner)
        assert "2027-01-26" in [s["day"] for s in r.json()["sessions"]]
    assert client.post("/api/control/holidays", json={"day": "2027-02-01", "label": "x" * 81}, headers=owner).status_code == 422
