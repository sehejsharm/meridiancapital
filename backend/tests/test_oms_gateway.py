"""OMS prototype: the gateway end to end on the paper broker (oms/gateway.py, oms/paper.py).

Every fill price asserted here is a real recorded minute close from
fixtures/exit_paths.json (2021-06-09, a NIFTY weekly CE). Limits are made up.
"""

from __future__ import annotations

import pytest

from oms.gateway import ApprovalRequired, Gateway
from oms.model import OrderType, Side, State
from oms.paper import BrokerTimeout, PaperBroker
from oms.risk import RiskEngine
from oms.store import IdempotencyConflict, OrderStore
from tests.oms_support import MADE_UP, at, bars, market, req

PX = dict(bars())          # the real closes, by minute


def make(tmp_path, *, upstream=None, broker_cls=PaperBroker, **broker_kw):
    m = market(tmp_path)
    broker = broker_cls(m, **broker_kw)
    gw = Gateway(OrderStore(tmp_path / "oms.db"), RiskEngine(MADE_UP), broker, m, upstream=upstream)
    return gw, broker


def run_clock(gw, start: str, end: str):
    """Step the clock a minute at a time, as the replay does."""
    h, m = map(int, start.split(":"))
    while f"{h:02d}:{m:02d}" <= end:
        gw.on_clock(at(f"{h:02d}:{m:02d}:00"))
        m += 1
        if m == 60:
            h, m = h + 1, 0


def test_the_recording_is_the_real_fixture(tmp_path):
    m = market(tmp_path)
    assert m.minutes(m.symbols()[0]) == bars()


def test_market_order_fills_at_the_next_completed_recorded_minute(tmp_path):
    gw, broker = make(tmp_path)
    r = gw.submit(req("e1"), at("11:58:10"))
    assert r.created and r.order.state is State.OPEN and r.order.broker_order_id
    assert gw.on_clock(at("11:59:30")) == []                       # 11:59 is not over yet
    ev = gw.on_clock(at("12:00:00"))
    assert [(e.qty, e.price, e.ts) for e in ev] == [(14, PX["11:59"], at("11:59:59"))]
    o = gw.store.get(r.order.order_id)
    assert o.state is State.FILLED and o.avg_fill_price == PX["11:59"]
    # never the price of the minute the order was sent in (no look-ahead)
    assert o.avg_fill_price != PX["11:58"]
    assert gw.positions(at("12:00:00"), "PAPER-A") == {r.order.symbol: 14}


def test_an_entry_before_any_price_was_recorded_is_refused(tmp_path):
    gw, broker = make(tmp_path)
    r = gw.submit(req("early"), at("11:57:30"))                     # 11:57 is the first minute; not over yet
    assert r.order.state is State.RISK_REJECTED and r.decision.codes == ("NO_REFERENCE_PRICE",)
    assert broker.lookup(r.order.order_id) is None


def test_resubmitting_a_key_never_places_a_second_order(tmp_path):
    gw, broker = make(tmp_path)
    first = gw.submit(req("e1"), at("11:58:10"))
    gw.on_clock(at("12:00:00"))
    again = gw.submit(req("e1"), at("12:05:00"))
    assert not again.created and again.order.order_id == first.order.order_id
    assert again.order.state is State.FILLED
    assert broker._seq == 1 and len(gw.store.fills()) == 1
    with pytest.raises(IdempotencyConflict):
        gw.submit(req("e1", qty=21), at("12:05:00"))


def test_a_repeated_broker_fill_message_is_applied_once(tmp_path):
    gw, broker = make(tmp_path)
    gw.submit(req("e1"), at("11:58:10"))
    (ev,) = gw.on_clock(at("12:00:00"))
    gw._apply(ev)
    assert len(gw.store.fills()) == 1
    assert gw.positions(at("12:00:00"), "PAPER-A") == {ev and gw.store.fills()[0]["symbol"]: 14}


def test_limit_orders_resting_and_marketable(tmp_path):
    gw, _ = make(tmp_path)
    rest = gw.submit(req("l1", kind=OrderType.LIMIT, limit=136.0), at("12:00:10"))
    marketable = gw.submit(req("l2", kind=OrderType.LIMIT, limit=137.0), at("12:00:10"))
    run_clock(gw, "12:01", "12:05")
    r, m = gw.store.get(rest.order.order_id), gw.store.get(marketable.order.order_id)
    # 12:01 closed at 136.70: the 137.00 limit was marketable on arrival and fills at the recorded price
    assert m.state is State.FILLED and m.avg_fill_price == PX["12:01"] == 136.7
    # 12:02 closed at 135.95, through the resting 136.00 limit: it fills at its limit
    assert PX["12:02"] <= 136.0 < PX["12:01"]
    assert r.state is State.FILLED and r.avg_fill_price == 136.0
    fill = [f for f in gw.store.fills() if f["order_id"] == r.order_id][0]
    assert fill["ts"] == at("12:02:59")


def test_partial_fills_minute_by_minute(tmp_path):
    gw, _ = make(tmp_path, fill_units_per_minute=7)
    r = gw.submit(req("p1", qty=21), at("11:58:10"))
    gw.on_clock(at("12:00:00"))
    assert gw.store.get(r.order.order_id).state is State.PARTIALLY_FILLED
    run_clock(gw, "12:01", "12:02")
    o = gw.store.get(r.order.order_id)
    assert o.state is State.FILLED and o.filled_qty == 21
    assert o.avg_fill_price == pytest.approx((PX["11:59"] + PX["12:00"] + PX["12:01"]) / 3)


def test_order_rate_through_the_gateway(tmp_path):
    gw, _ = make(tmp_path)
    states = [gw.submit(req(f"r{i}", qty=7), at(f"11:58:{10 + i:02d}")).order.state for i in range(5)]
    assert states == [State.OPEN] * 4 + [State.RISK_REJECTED]
    later = gw.submit(req("r9", qty=7), at("11:59:20"))             # 60 s after the first
    assert later.order.state is State.OPEN


def test_position_limit_counts_working_orders(tmp_path):
    gw, _ = make(tmp_path)
    gw.submit(req("a", qty=21), at("11:58:10"))
    gw.submit(req("b", qty=14), at("11:58:11"))                     # 5 lots in flight: at the limit
    r = gw.submit(req("c", qty=7), at("11:58:12"))
    assert r.order.state is State.RISK_REJECTED and "MAX_POSITION" in r.decision.codes


def test_halt_refuses_entries_and_accepts_exits(tmp_path):
    gw, _ = make(tmp_path)
    gw.submit(req("e1"), at("11:58:10"))
    gw.on_clock(at("12:00:00"))
    gw.halt(at("12:00:05"), "desk", "test")
    assert gw.submit(req("e2"), at("12:00:10")).decision.codes == ("HALTED",)
    out = gw.submit(req("x1", side=Side.SELL, reduce_only=True), at("12:00:10"))
    assert out.order.state is State.OPEN
    gw.on_clock(at("12:02:00"))
    assert gw.positions(at("12:02:00"), "PAPER-A") == {out.order.symbol: 0}
    gw.resume(at("12:03:00"), "desk")
    assert gw.submit(req("e3"), at("12:03:10")).order.state is State.OPEN


def test_kill_switch_cancels_flattens_refuses_and_needs_two_people_to_reset(tmp_path):
    gw, broker = make(tmp_path)
    gw.submit(req("e1"), at("11:58:10"))
    gw.on_clock(at("12:00:00"))
    resting = gw.submit(req("w1", kind=OrderType.LIMIT, limit=120.0), at("12:00:10")).order
    assert resting.state is State.OPEN
    closing = gw.kill(at("12:30:05"), "owner", "drill")
    assert gw.store.get(resting.order_id).state is State.CANCELLED
    assert [(o.side, o.quantity, o.reduce_only, o.state) for o in closing] == [(Side.SELL, 14, True, State.OPEN)]
    refused = gw.submit(req("e2"), at("12:30:10"))
    assert refused.decision.codes == ("KILL_SWITCH",)
    exit_ = gw.submit(req("x1", side=Side.SELL, qty=7, reduce_only=True), at("12:30:10"))
    assert "KILL_SWITCH" in exit_.decision.codes                    # strategies may not send even exits
    gw.on_clock(at("12:32:00"))
    assert gw.positions(at("12:32:00"), "PAPER-A") == {closing[0].symbol: 0}
    assert gw.store.fills()[-1]["price"] == PX["12:31"]
    # the cancelled resting order never fills, even when the price later trades through it
    run_clock(gw, "12:33", "13:15")
    assert gw.store.get(resting.order_id).filled_qty == 0
    with pytest.raises(ApprovalRequired):
        gw.reset_kill(at("13:15:00"), "owner", "owner")
    assert gw.switches()["killed"]
    gw.reset_kill(at("13:15:00"), "owner", "risk-officer")
    assert not gw.switches()["killed"]
    assert gw.submit(req("e3"), at("13:15:10")).order.state is State.OPEN


def test_kill_flattens_in_chunks_no_larger_than_one_order(tmp_path):
    gw, _ = make(tmp_path)
    gw.submit(req("a", qty=21), at("11:58:10"))
    gw.submit(req("b", qty=14), at("11:58:11"))
    gw.on_clock(at("12:00:00"))
    closing = gw.kill(at("12:10:05"), "owner", "drill")
    assert [o.quantity for o in closing] == [21, 14]
    assert all(o.state is State.OPEN for o in closing)


def test_daily_loss_lock_on_the_recorded_fall(tmp_path):
    gw, _ = make(tmp_path)
    gw.submit(req("e1"), at("11:58:10"))                            # 14 units at 11:59's 137.00
    gw.on_clock(at("12:00:00"))
    resting = gw.submit(req("w1", kind=OrderType.LIMIT, limit=118.0), at("13:05:10")).order
    run_clock(gw, "12:01", "13:07")
    # (129.05 - 137.00) x 14 = -111.30 at 13:06: under the made-up 123.00 limit
    assert not gw.switches()["loss_locked"]
    assert gw.day_pnl(at("13:07:00")) == pytest.approx((PX["13:06"] - PX["11:59"]) * 14)
    gw.on_clock(at("13:08:00"))
    # (125.65 - 137.00) x 14 = -158.90 once 13:07 is known: locked, the working entry cancelled
    assert gw.switches()["loss_locked"]
    assert gw.store.get(resting.order_id).state is State.CANCELLED
    assert gw.submit(req("e2"), at("13:08:10")).decision.codes == ("DAILY_LOSS_LOCK",)
    out = gw.submit(req("x1", side=Side.SELL, reduce_only=True), at("13:08:10"))
    assert out.order.state is State.OPEN
    gw.on_clock(at("13:10:00"))
    assert gw.store.get(out.order.order_id).avg_fill_price == PX["13:09"]
    assert gw.day_pnl(at("13:10:00")) == pytest.approx((PX["13:09"] - PX["11:59"]) * 14)
    assert gw.switches()["loss_locked"]                             # stays locked when flat
    with pytest.raises(ApprovalRequired):
        gw.reset_loss_lock(at("13:11:00"), "trader", "")
    gw.reset_loss_lock(at("13:11:00"), "trader", "risk-officer")
    assert not gw.switches()["loss_locked"]


def test_unknown_send_is_reconciled_never_resent(tmp_path):
    gw, broker = make(tmp_path)
    broker.lose_next_reply()
    r = gw.submit(req("u1"), at("11:58:10"))
    assert r.order.state is State.UNKNOWN
    again = gw.submit(req("u1"), at("11:58:20"))
    assert not again.created and again.order.state is State.UNKNOWN
    assert broker._seq == 1
    (o,) = gw.reconcile(at("11:58:30"))
    assert o.state is State.OPEN and o.broker_order_id == broker.lookup(o.order_id)["broker_order_id"]
    gw.on_clock(at("12:00:00"))
    assert gw.store.get(o.order_id).avg_fill_price == PX["11:59"]


class _DeafBroker(PaperBroker):
    """Times out without ever taking the order."""

    def submit(self, order, ts):
        raise BrokerTimeout("network")


def test_unknown_send_the_broker_never_saw_becomes_rejected(tmp_path):
    gw, _ = make(tmp_path, broker_cls=_DeafBroker)
    r = gw.submit(req("u1"), at("11:58:10"))
    assert r.order.state is State.UNKNOWN
    (o,) = gw.reconcile(at("11:58:30"))
    assert o.state is State.REJECTED and "never received" in o.reason


def test_broker_refusals(tmp_path):
    gw, broker = make(tmp_path)
    broker.refuse_next("margin")
    r = gw.submit(req("b1"), at("11:58:10"))
    assert r.order.state is State.REJECTED and r.order.reason == "margin"
    # straight to the broker: a symbol with no recording, or another day, is refused, never priced
    from oms.model import Order

    o = Order.from_request("OMS-X", req("z", sym="NOT-RECORDED"), at("11:58:10"))
    ack = broker.submit(o, at("11:58:10"))
    assert not ack.accepted and "never invents a price" in ack.reason
    o2 = Order.from_request("OMS-Y", req("y"), "2021-06-10T11:58:10")
    assert not broker.submit(o2, "2021-06-10T11:58:10").accepted


def test_upstream_switches_are_honoured(tmp_path):
    flags = {"halted": False, "killed": False}
    gw, _ = make(tmp_path, upstream=lambda: flags)
    assert gw.submit(req("a", qty=7), at("11:58:10")).order.state is State.OPEN
    flags["halted"] = True
    assert gw.submit(req("b", qty=7), at("11:58:11")).decision.codes == ("HALTED",)
    flags.update(halted=False, killed=True)
    assert gw.submit(req("c", qty=7), at("11:58:12")).decision.codes == ("KILL_SWITCH",)


def test_cancel_and_end_of_session(tmp_path):
    gw, _ = make(tmp_path)
    a = gw.submit(req("a", kind=OrderType.LIMIT, limit=120.0), at("11:58:10")).order
    b = gw.submit(req("b", kind=OrderType.LIMIT, limit=121.0), at("11:58:11")).order
    c = gw.cancel(a.order_id, at("11:59:00"))
    assert c.state is State.CANCELLED
    assert gw.cancel(a.order_id, at("11:59:05")).state is State.CANCELLED        # idempotent
    events = gw.end_session(at("12:00:00"))
    assert gw.store.get(b.order_id).state is State.EXPIRED
    assert any(e.kind == "expired" for e in events)
    trail = [e["to_state"] for e in gw.store.events(b.order_id)]
    assert trail == ["NEW", "ACCEPTED", "SENT", "OPEN", "EXPIRED"]


def test_pnl_books_partial_closes_and_flips(tmp_path):
    gw, _ = make(tmp_path)
    gw.submit(req("a", qty=14), at("11:58:10"))                                   # +14 at 11:59
    gw.on_clock(at("12:00:00"))
    gw.submit(req("b", side=Side.SELL, qty=7, reduce_only=True), at("12:10:10"))  # -7 at 12:11
    gw.on_clock(at("12:12:00"))
    realised = (PX["12:11"] - PX["11:59"]) * 7
    marked = (PX["12:11"] - PX["11:59"]) * 7
    assert gw.day_pnl(at("12:12:00")) == pytest.approx(realised + marked)
    sym = gw.store.fills()[0]["symbol"]
    assert gw.positions(at("12:12:00"), "PAPER-A") == {sym: 7}
