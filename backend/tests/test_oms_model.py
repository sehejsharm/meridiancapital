"""OMS prototype: the order state machine (oms/model.py). Paper only; not wired into trading."""

from __future__ import annotations

import pytest

from oms.model import (TERMINAL, TRANSITIONS, InvalidOrder, InvalidTransition, Order, OrderType, Side, State,
                       apply_fill, transition)
from tests.oms_support import req

T0 = "2021-06-09T11:56:30"


def new_order(qty: int = 14, **kw) -> Order:
    return Order.from_request("OMS-00000001", req("k1", qty=qty, **kw), T0)


def walk(o: Order, *states: State) -> Order:
    for s in states:
        o = transition(o, s, T0)
    return o


def test_every_state_has_a_row_and_terminal_states_go_nowhere():
    assert set(TRANSITIONS) == set(State)
    for s in TERMINAL:
        assert TRANSITIONS[s] == frozenset()
    for s in set(State) - TERMINAL:
        assert TRANSITIONS[s], s


@pytest.mark.parametrize("frm", list(State))
@pytest.mark.parametrize("to", [s for s in State if s not in (State.PARTIALLY_FILLED, State.FILLED)])
def test_only_listed_arrows_are_allowed(frm, to):
    o = Order(**{**new_order().__dict__, "state": frm})
    if to in TRANSITIONS[frm]:
        assert transition(o, to, T0).state is to
    else:
        with pytest.raises(InvalidTransition):
            transition(o, to, T0)


def test_happy_path_and_version_bumps():
    o = new_order()
    assert o.state is State.NEW and o.version == 1
    o = walk(o, State.ACCEPTED, State.SENT, State.OPEN)
    assert o.version == 4
    o = apply_fill(o, 7, 136.1, T0)
    assert o.state is State.PARTIALLY_FILLED and o.filled_qty == 7 and o.remaining == 7
    o = apply_fill(o, 7, 136.4, T0)
    assert o.state is State.FILLED and o.avg_fill_price == pytest.approx(136.25)
    assert o.terminal


def test_fills_cannot_overfill_or_land_on_a_finished_order():
    o = walk(new_order(), State.ACCEPTED, State.SENT, State.OPEN)
    with pytest.raises(InvalidTransition):
        apply_fill(o, 15, 100.0, T0)
    with pytest.raises(InvalidTransition):
        apply_fill(o, 0, 100.0, T0)
    with pytest.raises(InvalidTransition):
        apply_fill(o, 7, 0.0, T0)
    done = apply_fill(o, 14, 100.0, T0)
    with pytest.raises(InvalidTransition):
        apply_fill(done, 1, 100.0, T0)
    cancelled = transition(o, State.CANCELLED, T0)
    with pytest.raises(InvalidTransition):
        apply_fill(cancelled, 1, 100.0, T0)


def test_a_fill_may_still_arrive_while_a_cancel_is_pending_or_the_send_is_unknown():
    o = walk(new_order(), State.ACCEPTED, State.SENT, State.OPEN, State.CANCEL_PENDING)
    assert apply_fill(o, 14, 100.0, T0).state is State.FILLED
    u = walk(new_order(), State.ACCEPTED, State.SENT, State.UNKNOWN)
    assert apply_fill(u, 7, 100.0, T0).state is State.PARTIALLY_FILLED


def test_fill_states_only_through_apply_fill():
    o = walk(new_order(), State.ACCEPTED, State.SENT, State.OPEN)
    with pytest.raises(InvalidTransition):
        transition(o, State.FILLED, T0)


def test_no_fill_before_the_order_reaches_a_broker():
    for s in (State.NEW, State.ACCEPTED):
        with pytest.raises(InvalidTransition):
            apply_fill(Order(**{**new_order().__dict__, "state": s}), 7, 100.0, T0)


@pytest.mark.parametrize("bad", [
    dict(qty=0), dict(qty=-7), dict(kind=OrderType.LIMIT), dict(kind=OrderType.LIMIT, limit=0.0),
    dict(limit=100.0), dict(sym=" "),
])
def test_invalid_requests_are_refused(bad):
    with pytest.raises(InvalidOrder):
        req("k", **bad).validate()


def test_fingerprint_changes_with_any_field_and_ignores_float_noise():
    a = req("k", kind=OrderType.LIMIT, limit=100.0)
    assert a.fingerprint() == req("k", kind=OrderType.LIMIT, limit=100.00001).fingerprint()
    assert a.fingerprint() != req("k", kind=OrderType.LIMIT, limit=100.5).fingerprint()
    assert a.fingerprint() != req("k", side=Side.SELL, kind=OrderType.LIMIT, limit=100.0).fingerprint()
    assert a.fingerprint() != req("k", qty=21, kind=OrderType.LIMIT, limit=100.0).fingerprint()
