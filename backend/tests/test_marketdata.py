"""The market-data chain: ProgramFeed -> RecordedBars -> [vendor] -> Yahoo (if enabled), each answer labelled."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from app import market, marketdata
from app.marketdata import Contract, RecordedBars, VendorProvider
from app.marketdata.base import Bars, chart_bar_time
from engine.market_feed import K_BARS

_T0 = int(datetime(2026, 9, 10, 3, 35, tzinfo=timezone.utc).timestamp())
YAHOO = json.dumps({"chart": {"result": [{
    "timestamp": [_T0], "indicators": {"quote": [{"open": [25000], "high": [25010], "low": [24990], "close": [25005]}]},
}]}}).encode()


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    market._yahoo.update(at=0.0, bars=None, error=None)
    monkeypatch.delenv("MERIDIAN_MARKETDATA_PUBLIC_FALLBACK", raising=False)
    marketdata.register_vendor(None)
    yield
    marketdata.register_vendor(None)
    market._yahoo.update(at=0.0, bars=None, error=None)


def _now_iso(offset_sec=0):
    return (datetime.now().astimezone() - timedelta(seconds=offset_sec)).isoformat(timespec="seconds")


class FakeVendor(VendorProvider):
    key = "vendor"
    label = "Fixture vendor (licensed)"

    def available(self):
        return True

    def index_bars(self, db, day):
        return Bars(self.key, self.label, [{"t": 1, "o": 1, "h": 1, "l": 1, "c": 1}], "fixture")

    def option_series(self, db, contract, day, start, end):
        return None


def test_the_chain_is_asked_in_order_and_the_public_feed_can_be_switched_off(monkeypatch):
    assert [p["key"] for p in marketdata.describe()] == ["program_feed", "recorded", "yahoo"]
    assert [p["public"] for p in marketdata.describe()] == [False, False, True]
    marketdata.register_vendor(FakeVendor())
    assert [p["key"] for p in marketdata.describe()] == ["program_feed", "recorded", "vendor", "yahoo"]
    monkeypatch.setenv("MERIDIAN_MARKETDATA_PUBLIC_FALLBACK", "0")
    assert [p["key"] for p in marketdata.describe()] == ["program_feed", "recorded", "vendor"]


def test_the_vendor_slot_is_abstract_and_unconfigured_it_is_never_asked():
    with pytest.raises(TypeError):
        VendorProvider()                                  # an implementation must fill both methods

    class Unset(FakeVendor):
        def available(self):
            return False

    marketdata.register_vendor(Unset())
    assert "vendor" not in [p["key"] for p in marketdata.describe()]


def test_the_running_programs_feed_wins_and_says_so(tmp_db):
    tmp_db.kv_set(K_BARS, {"ts": _now_iso(10), "bars": [{"t": 1, "o": 1, "h": 1, "l": 1, "c": 1}]})
    out = market.nifty_chart(tmp_db, fetch=lambda url: pytest.fail("must not call Yahoo"))
    assert out["provider"] == "program_feed" and out["source"] == "angel" and "Angel One" in out["label"]


def test_yahoo_answers_labelled_as_public_and_not_at_all_when_switched_off(tmp_db, monkeypatch):
    out = market.nifty_chart(tmp_db, fetch=lambda url: YAHOO)
    assert out["provider"] == "yahoo" and "public" in out["label"]
    market._yahoo.update(at=0.0, bars=None, error=None)
    monkeypatch.setenv("MERIDIAN_MARKETDATA_PUBLIC_FALLBACK", "0")
    out = market.nifty_chart(tmp_db, fetch=lambda url: pytest.fail("switched off: must not call Yahoo"))
    assert out["bars"] == [] and "switched off" in out["error"]
    # Off, a stopped program's last candles are still shown, marked stale.
    tmp_db.kv_set(K_BARS, {"ts": _now_iso(3600), "bars": [{"t": 1, "o": 1, "h": 1, "l": 1, "c": 1}]})
    out = market.nifty_chart(tmp_db, fetch=lambda url: pytest.fail("switched off"))
    assert out["provider"] == "program_feed" and out["stale"] is True


def test_a_vendor_comes_before_the_public_feed(tmp_db):
    marketdata.register_vendor(FakeVendor())
    out = market.nifty_chart(tmp_db, fetch=lambda url: pytest.fail("the vendor answered first"))
    assert out["provider"] == "vendor" and out["label"] == "Fixture vendor (licensed)"


def test_a_past_day_comes_from_the_recorded_bars_with_their_feed_in_the_label(tmp_db):
    day = "2026-11-06"
    tmp_db.kv_set(f"market:bars:{day}", {"day": day, "source": "yahoo",
                                          "bars": [{"t": chart_bar_time(day, "09:15"), "o": 1, "h": 2, "l": 0.5, "c": 1.5}]})
    out = marketdata.index_bars(tmp_db, day, fetch=lambda url: pytest.fail("Yahoo serves today only"))
    assert out["provider"] == "recorded" and "Yahoo" in out["label"] and "Recorded" in out["label"]
    tmp_db.kv_set(f"market:bars:{day}", {"day": day, "source": "angel",
                                          "bars": [{"t": chart_bar_time(day, "09:15"), "o": 1, "h": 2, "l": 0.5, "c": 1.5}]})
    out = marketdata.index_bars(tmp_db, day)
    assert out["source"] == "angel" and "Angel One" in out["label"]
    s = marketdata.index_minutes(tmp_db, day, "09:15", "09:20")
    assert s.provider == "recorded" and s.points == [("09:15", 1.5)]


def test_todays_public_archive_never_beats_the_public_feed_itself(tmp_db):
    from engine.clock import now_ist

    today = now_ist().date().isoformat()
    tmp_db.kv_set(f"market:bars:{today}", {"day": today, "source": "yahoo",
                                            "bars": [{"t": chart_bar_time(today, "09:15"), "o": 1, "h": 1, "l": 1, "c": 1}]})
    assert RecordedBars().index_bars(tmp_db, today) is None


def test_option_prices_come_from_the_programs_readings_before_the_recorded_chain(tmp_db):
    day = "2026-11-10"
    c = Contract(tsym="NIFTY18NOV2625300CE", strike=25300, side="CE", holder="og")
    for hhmm in ("11:20", "11:21", "11:22"):
        tmp_db.chain_minute_put(day, hhmm, {"1": [90.0, 1, 1, 25300, "CE", "NIFTY18NOV2625300CE"]})
    from app.marketdata import recorded

    recorded._chain_cache.clear()
    s = marketdata.option_series(tmp_db, c, day, "11:20:00", "11:22:59")
    assert s.provider == "recorded" and s.points[0] == ("11:20", 90.0)
    for hhmm in ("11:20", "11:21", "11:22"):
        tmp_db.add_tick({"ts": f"{day}T{hhmm}:10", "session_date": day, "algo_id": "og", "tsym": c.tsym,
                         "side": "CE", "strike": 25300, "opened_ts": f"{day}T11:20:00", "premium": 91.5})
    s = marketdata.option_series(tmp_db, c, day, "11:20:00", "11:22:59")
    assert s.provider == "program_feed" and s.resolution == "tick" and s.points[0] == ("11:20:10", 91.5)
    # Another algorithm's readings of the same contract are not this trade's.
    other = Contract(tsym=c.tsym, strike=25300, side="CE", holder="someone-else")
    assert marketdata.option_series(tmp_db, other, day, "11:20:00", "11:22:59").provider == "recorded"
