"""OMS prototype: the idempotent order store (oms/store.py). Paper only; its own SQLite file."""

from __future__ import annotations

import sqlite3
import threading

import pytest

from oms.model import State, apply_fill, transition
from oms.store import IdempotencyConflict, NotPaperStore, OrderStore, StaleWrite
from tests.oms_support import req

T0 = "2021-06-09T11:56:30"


@pytest.fixture
def store(tmp_path):
    return OrderStore(tmp_path / "oms.db")


def test_same_key_same_request_is_the_same_order(store):
    a, created = store.insert_new(req("k1"), T0)
    b, again = store.insert_new(req("k1"), "2021-06-09T11:59:00")
    assert created and not again
    assert a.order_id == b.order_id and b.created_ts == T0
    assert len(store.orders()) == 1
    assert len(store.events(a.order_id)) == 1


def test_same_key_different_request_is_refused(store):
    store.insert_new(req("k1", qty=14), T0)
    with pytest.raises(IdempotencyConflict):
        store.insert_new(req("k1", qty=21), T0)
    assert len(store.orders()) == 1


def test_keys_are_per_account(store):
    a, _ = store.insert_new(req("k1", account="A"), T0)
    b, created = store.insert_new(req("k1", account="B"), T0)
    assert created and a.order_id != b.order_id


def test_concurrent_submits_of_one_key_store_one_order(store):
    results, errors = [], []

    def go():
        try:
            results.append(store.insert_new(req("race"), T0))
        except Exception as exc:  # pragma: no cover - would fail the assertion below
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert sum(1 for _, created in results if created) == 1
    assert len({o.order_id for o, _ in results}) == 1


def test_a_stale_copy_cannot_overwrite_a_newer_state(store):
    o, _ = store.insert_new(req("k1"), T0)
    accepted = store.save(o, transition(o, State.ACCEPTED, T0))
    with pytest.raises(StaleWrite):
        store.save(o, transition(o, State.RISK_REJECTED, T0, reason="late"))
    assert store.get(o.order_id).state is State.ACCEPTED
    assert store.get(o.order_id).version == accepted.version


def test_a_repeated_fill_is_recorded_once(store):
    o, _ = store.insert_new(req("k1"), T0)
    for s in (State.ACCEPTED, State.SENT, State.OPEN):
        o = store.save(o, transition(o, s, T0))
    after = apply_fill(o, 7, 136.1, T0)
    assert store.save_fill(o, after, "F1", 7, 136.1, T0) is True
    assert store.save_fill(after, apply_fill(after, 7, 136.1, T0), "F1", 7, 136.1, T0) is False
    assert store.get(o.order_id).filled_qty == 7
    assert len(store.fills()) == 1


def test_events_are_an_append_only_trail(store):
    o, _ = store.insert_new(req("k1"), T0)
    o2 = store.save(o, transition(o, State.ACCEPTED, T0), {"risk": "passed"})
    store.save(o2, transition(o2, State.CANCELLED, T0, reason="test"))
    ev = store.events(o.order_id)
    assert [(e["from_state"], e["to_state"]) for e in ev] == [(None, "NEW"), ("NEW", "ACCEPTED"),
                                                              ("ACCEPTED", "CANCELLED")]


def test_survives_a_reopen(tmp_path):
    path = tmp_path / "oms.db"
    o, _ = OrderStore(path).insert_new(req("k1"), T0)
    again = OrderStore(path)
    assert again.get(o.order_id) == o
    _, created = again.insert_new(req("k1"), T0)
    assert not created
    n, _ = again.insert_new(req("k2"), T0)
    assert n.order_id == "OMS-00000002"


def test_every_table_is_prefixed_oms(store):
    with sqlite3.connect(store.path) as c:
        names = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")
                 if not r[0].startswith("sqlite_")]
    assert names and all(n.startswith("oms_") for n in names)


def test_refuses_the_control_plane_database(tmp_path):
    from shared.db import Database

    Database(tmp_path / "meridian.db")
    with pytest.raises(NotPaperStore):
        OrderStore(tmp_path / "meridian.db")


def test_state_flags_round_trip(store):
    assert store.state_get("killed") is None
    store.state_set("killed", {"on": True, "by": "a"}, T0)
    assert store.state_get("killed") == {"on": True, "by": "a"}
