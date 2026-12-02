"""OMS prototype: each pre-trade risk check on its own (oms/risk.py). Made-up limits only."""

from __future__ import annotations

import dataclasses

import pytest

from oms.model import OrderType, Side
from oms.risk import RiskConfig, RiskContext, RiskEngine
from tests.oms_support import MADE_UP, req

ENGINE = RiskEngine(MADE_UP)
FRESH = dict(reference_price=136.0, reference_age_sec=30.0)


def check(r, **ctx):
    return ENGINE.check(r, RiskContext(**{**FRESH, **ctx}))


def test_a_plain_order_passes():
    d = check(req("k", qty=14))
    assert d.ok and d.codes == ()


def test_config_has_no_defaults_and_rejects_nonsense():
    assert all(f.default is dataclasses.MISSING for f in dataclasses.fields(RiskConfig))
    with pytest.raises(TypeError):
        RiskConfig()  # type: ignore[call-arg]
    with pytest.raises(ValueError):
        dataclasses.replace(MADE_UP, lot_size=0)
    with pytest.raises(ValueError):
        dataclasses.replace(MADE_UP, daily_loss_limit=0)
    with pytest.raises(TypeError):
        RiskEngine(None)  # type: ignore[arg-type]


def test_lot_multiple():
    assert check(req("k", qty=10)).codes == ("LOT_MULTIPLE",)


def test_max_lots_per_order():
    assert check(req("k", qty=21)).ok                       # 3 lots: at the limit
    assert check(req("k", qty=28)).codes == ("MAX_LOTS",)   # 4 lots


def test_max_position_counts_working_orders_both_ways():
    assert check(req("k", qty=21), position=14).ok                         # 5 lots
    assert "MAX_POSITION" in check(req("k", qty=21), position=14, working=7).codes
    assert "MAX_POSITION" in check(req("k", side=Side.SELL, qty=21), position=-21).codes
    assert check(req("k", side=Side.SELL, qty=21), position=14).ok          # reduces, then -1 lot


def test_order_rate():
    assert check(req("k"), sent_last_minute=3).ok
    assert check(req("k"), sent_last_minute=4).codes == ("ORDER_RATE",)
    exit_ = req("x", side=Side.SELL, reduce_only=True)
    assert check(exit_, sent_last_minute=40, position=14).ok                # exits are not rate-limited


def test_reference_price_must_exist_and_be_fresh_for_entries():
    assert check(req("k"), reference_price=None, reference_age_sec=None).codes == ("NO_REFERENCE_PRICE",)
    assert check(req("k"), reference_age_sec=151.0).codes == ("NO_REFERENCE_PRICE",)
    assert check(req("k"), reference_age_sec=150.0).ok
    exit_ = req("x", side=Side.SELL, reduce_only=True)
    assert check(exit_, position=14, reference_price=None, reference_age_sec=None).ok


def test_price_band_both_sides():
    inside = req("k", kind=OrderType.LIMIT, limit=156.3)     # +14.9 %
    above = req("k", kind=OrderType.LIMIT, limit=156.5)      # +15.07 %
    below = req("k", side=Side.SELL, kind=OrderType.LIMIT, limit=115.0, reduce_only=True)
    assert check(inside).ok
    assert check(above).codes == ("PRICE_BAND",)
    assert check(below, position=14).codes == ("PRICE_BAND",)  # a fat-fingered exit is still caught


def test_reduce_only_cannot_open_flip_or_double_exit():
    sell = lambda q: req("x", side=Side.SELL, qty=q, reduce_only=True)  # noqa: E731
    assert check(sell(14), position=14).ok
    assert check(sell(14), position=0).codes == ("REDUCE_ONLY",)
    assert check(sell(21), position=14).codes == ("REDUCE_ONLY",)            # would flip short
    assert check(sell(14), position=14, working_reduce=-14).codes == ("REDUCE_ONLY",)  # already exiting
    assert check(req("x", side=Side.BUY, qty=7, reduce_only=True), position=14).codes == ("REDUCE_ONLY",)
    assert check(req("x", side=Side.BUY, qty=7, reduce_only=True), position=-14).ok


def test_halt_blocks_entries_not_exits():
    assert check(req("k"), halted=True).codes == ("HALTED",)
    assert check(req("x", side=Side.SELL, reduce_only=True), halted=True, position=14).ok


def test_kill_switch_blocks_everything_from_strategies():
    assert check(req("k"), killed=True).codes == ("KILL_SWITCH",)
    assert check(req("x", side=Side.SELL, reduce_only=True), killed=True, position=14).codes == ("KILL_SWITCH",)


def test_daily_loss_lock_trips_at_the_limit_and_allows_exits():
    assert check(req("k"), day_pnl=-122.99).ok
    d = check(req("k"), day_pnl=-123.0)
    assert d.codes == ("DAILY_LOSS_LOCK",) and d.lock_now
    already = check(req("k"), day_pnl=50.0, loss_locked=True)
    assert already.codes == ("DAILY_LOSS_LOCK",) and not already.lock_now   # stays locked if P&L recovers
    exit_ = check(req("x", side=Side.SELL, reduce_only=True), day_pnl=-500.0, position=14)
    assert exit_.ok and exit_.lock_now                                       # exit allowed, lock still set


def test_every_failing_reason_is_reported():
    d = check(req("k", qty=30), halted=True, sent_last_minute=9, reference_price=None)
    assert d.codes == ("HALTED", "LOT_MULTIPLE", "MAX_LOTS", "ORDER_RATE", "NO_REFERENCE_PRICE")
    assert "HALTED:" in d.text()
