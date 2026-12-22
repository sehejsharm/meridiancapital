"""Paper or real money, while a program runs: what it was started in, whatever is pressed or saved since.

The rule "one algorithm on real money at a time", the red "real money" on every screen and what a Flatten warns of all
go by it, so it is taken from the program itself and not from the desk's records."""

from __future__ import annotations

import pytest

from app.supervisor import Supervisor
from tests.test_cannot_write import READER, desk, quick  # noqa: F401  (desk and quick are fixtures)
from tests.test_programs import register

LIVE = {"mode": "live"}


@pytest.fixture
def live(desk):  # noqa: F811
    """A program told it is on real money (it is a stand-in: it has no broker). (client, headers, db, its supervisor)"""
    from app.deps import ctx

    client, h, db = desk
    register(db, "og", READER)
    register(db, "two", READER)
    r = client.post("/api/algos/og/start", json=LIVE, headers=h)
    assert r.status_code == 200, r.text
    sup = ctx().fleet.get("og")
    assert sup.state.running and sup.state.mode == "live"
    return client, h, db, sup


def test_a_start_on_paper_leaves_a_running_one_as_it_is(live):
    client, h, db, sup = live
    r = client.post("/api/algos/og/start", json={"mode": "paper"}, headers=h)
    assert r.status_code == 409 and "already running on real money" in r.json()["detail"]
    assert sup.state.mode == "live" and db.algo("og")["mode"] == "live"
    r = client.post("/api/algos/two/start", json=LIVE, headers=h)
    assert r.status_code == 409 and "already trading real money" in r.json()["detail"], "still only one"


def test_a_desk_that_starts_again_takes_the_mode_from_the_program(live):
    """Its record may say something else by then: changed since, or restored from a backup."""
    _client, _h, db, sup = live
    db.set_algo_fields("og", mode="paper")
    again = Supervisor(db, "og", mode_provider=lambda: db.algo("og")["mode"])
    assert again.state.adopted and again.state.pid == sup.state.pid
    assert again.state.mode == "live" and again.desired_mode() == "paper"


def test_a_stopped_one_still_starts_in_the_mode_that_was_chosen(live):
    client, h, db, sup = live
    assert client.post("/api/algos/og/stop", headers=h).status_code == 200
    r = client.post("/api/algos/og/start", json={"mode": "paper"}, headers=h)
    assert r.status_code == 200, r.text
    assert sup.state.mode == "paper" and db.algo("og")["mode"] == "paper"
