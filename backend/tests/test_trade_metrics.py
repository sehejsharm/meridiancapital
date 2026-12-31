"""Greeks for each trade, and the Deck's metrics panel."""

from __future__ import annotations

import json
import math
import threading
import time

import pytest

from app import desk_metrics as dm
from app import trade_greeks as tg
from shared.db import Database
from tests.test_desk import auth, client  # noqa: F401

TRADE = {"entry_ts": "2026-11-17T10:17:00", "exit_ts": "2026-11-17T11:54:00", "session_date": "2026-11-17",
         "mode": "live", "side": "CE", "strike": 25300, "expiry": "2026-11-24", "tsym": "NIFTY24NOV2625300CE",
         "lots": 1, "qty": 65, "entry_prem": 251.90, "exit_prem": 300.25, "spot_entry": 25420.0, "spot_exit": 25480.0,
         "gross": (300.25 - 251.90) * 65, "charges": 91.29, "net": (300.25 - 251.90) * 65 - 91.29, "reason": "STOPPED",
         "algo_id": "og"}


def test_greeks_at_entry_and_exit_and_the_split_of_the_result(tmp_path):
    db = Database(tmp_path / "g.db")
    g = tg.for_trade(db, TRADE)
    e, x = g["entry"], g["exit"]
    assert 0.5 < e["delta"] < 1 and 0.5 < x["delta"] < 1          # an in-the-money call
    assert e["theta"] < 0 and e["vega"] > 0 and e["gamma"] > 0 and 5 < e["iv"] < 60
    assert e["delta_position"] == round(e["delta"] * 65, 1) and e["dte"] == 7
    s = g["split"]
    assert s["nifty_points"] == 60.0
    assert s["nifty_move"] == pytest.approx((e["delta"] + x["delta"]) / 2 * 65 * 60, abs=0.01)
    assert s["time_decay"] < 0                                     # 97 minutes of decay costs money
    assert s["nifty_move"] + s["time_decay"] + s["volatility"] + s["rest"] == pytest.approx(s["gross"], abs=0.02)
    assert s["gross"] == pytest.approx(3142.75)


def test_a_missing_nifty_level_is_found_from_the_programs_status_or_left_blank(tmp_path):
    db = Database(tmp_path / "g.db")
    t = {**TRADE, "spot_entry": None, "spot_exit": None}
    assert tg.for_trade(db, t)["entry"] is None and tg.for_trade(db, t)["split"] is None   # never guessed
    db.add_equity_sample("2026-11-17", 43000, 0, 43000, 0, algo_id="og", spot=25418.0)
    with db.conn() as c:   # the sample a minute after entry
        c.execute("UPDATE equity_samples SET ts = '2026-11-17T10:18:00'")
    g = tg.for_trade(db, t)
    assert g["entry"]["spot"] == 25418.0 and g["exit"] is None    # the exit is 96 minutes away: no stand-in
    assert tg.brief(db, TRADE)["delta_in"] == tg.for_trade(db, TRADE)["entry"]["delta"]


def test_performance_ratios():
    trades = [{"mode": "live", "exit_ts": f"2026-11-{d:02d}T12:00", "net": n} for d, n in
              ((10, 1000.0), (11, -500.0), (12, 2000.0), (13, -1500.0), (14, 800.0), (17, 700.0))]
    p = dm.performance(trades)
    assert p["trades"] == 6 and p["win_rate"] == pytest.approx(4 / 6, abs=1e-4)
    assert p["profit_factor"] == pytest.approx(4500 / 2000, abs=0.01)
    assert p["expectancy"] == pytest.approx(2500 / 6, abs=0.01)
    assert p["max_drawdown"] == -1500.0                            # 2,500 high, then down to 1,000
    assert p["from_best"] == 0.0 and p["streak"] == {"kind": "win", "count": 2}
    assert dm.performance([]) == {"trades": 0}


def test_alpha_and_beta_against_nifty():
    # NIFTY rises 1% a day; the strategy makes 0.5% of its balance a day plus a fixed 0.2%: beta 0.5, alpha 0.2%/day.
    days = [f"2026-10-{d:02d}" for d in range(1, 31)]
    closes, level = {}, 25000.0
    for i, d in enumerate(days):
        level *= 1 + (0.01 if i % 2 else -0.004)
        closes[d] = level
    trades, opens = [], {}
    for i, d in enumerate(days[1:], start=1):
        m = closes[d] / closes[days[i - 1]] - 1
        opens[d] = 50000.0
        trades.append({"mode": "live", "exit_ts": d + "T12:00", "session_date": d, "net": 50000.0 * (0.5 * m + 0.002)})
    r = dm.against_market(trades, opens, closes)
    assert r["available"] and r["enough"] and r["days"] == 29
    assert r["beta"] == pytest.approx(0.5, abs=1e-3)
    assert r["alpha_daily"] == pytest.approx(0.002, abs=1e-6)
    assert r["alpha_annual"] == pytest.approx(0.504, abs=1e-3)
    assert r["correlation"] == pytest.approx(1.0, abs=1e-6)
    assert dm.against_market([], {}, closes)["available"] is False


def test_daily_closes_are_cached_and_survive_an_unreachable_feed():
    dm._cache.clear()
    calls = []

    def fetch(url):
        calls.append(url)
        return json.dumps({"chart": {"result": [{"timestamp": [1763337600, 1763424000],
                                                  "indicators": {"quote": [{"close": [25000.0, 25250.0]}]}}]}}).encode()
    a = dm.daily_closes("%5ENSEI", fetch)
    assert list(a.values()) == [25000.0, 25250.0] and len(calls) == 1
    dm.daily_closes("%5ENSEI", fetch)
    assert len(calls) == 1                                          # cached

    def down(url):
        raise OSError("no network")
    dm._cache["%5ENSEI"]["at"] = 0
    assert dm.daily_closes("%5ENSEI", down) == a                    # the last good closes stand
    # ...and the feed is tried again after a few minutes, not after the full six hours.
    assert dm.daily_closes("%5ENSEI", fetch) == a and len(calls) == 1    # within the retry wait: no call
    dm._cache["%5ENSEI"]["at"] -= dm.RETRY_SEC + 1
    dm.daily_closes("%5ENSEI", fetch)
    assert len(calls) == 2
    m = dm.market(None, {"analytics": {"pcr_oi": 0.86, "atm_iv": 12.4, "max_pain": 25350}}, fetch)
    assert m["nifty_change_pct"] == 1.0 and m["pcr_oi"] == 0.86 and m["max_pain"] == 25350
    dm._cache.clear()


def _yahoo(*closes):
    return json.dumps({"chart": {"result": [{"timestamp": [1763337600 + 86400 * k for k in range(len(closes))],
                                             "indicators": {"quote": [{"close": list(closes)}]}}]}}).encode()


class SlowYahoo:
    """Answers when it is let go, and notes who asked."""

    def __init__(self, answer):
        self.answer, self.go, self.asked = answer, threading.Event(), []

    def __call__(self, url):
        self.asked.append(url.split("/chart/")[1].split("?")[0])
        assert self.go.wait(10)
        return self.answer


def _until(ready):
    end = time.monotonic() + 5
    while not ready() and time.monotonic() < end:
        time.sleep(0.005)
    assert ready()


def test_a_page_does_not_wait_for_a_yahoo_that_does_not_answer(client, auth, monkeypatch):  # noqa: F811
    """Metrics waited 8 s for NIFTY and then 8 s for VIX, and the early signs behind them. Now: a second at most, the
    last figures until then, and one question to Yahoo however many are waiting."""
    monkeypatch.setattr(dm, "PAGE_WAIT_SEC", 0.05)
    monkeypatch.setattr(dm, "_fetch", lambda url: _yahoo(25000.0, 25250.0))
    first = client.get("/api/desk/metrics", headers=auth).json()["market"]
    assert first["nifty_close"] == 25250.0 and first["nifty_change_pct"] == 1.0

    for kept in dm._cache.values():
        kept["at"] = 0                                        # hours later
    slow = SlowYahoo(_yahoo(25000.0, 25500.0))
    monkeypatch.setattr(dm, "_fetch", slow)
    began = time.monotonic()
    for _ in range(3):
        assert client.get("/api/desk/metrics", headers=auth).json()["market"] == first
        assert client.get("/api/desk/early-signs", headers=auth).status_code == 200
    assert time.monotonic() - began < 4
    assert sorted(slow.asked) == ["%5EINDIAVIX", "%5ENSEI"], "once for everyone"
    slow.go.set()
    _until(lambda: all(kept["at"] for kept in dm._cache.values()))
    assert client.get("/api/desk/metrics", headers=auth).json()["market"]["nifty_change_pct"] == 2.0
    assert len(slow.asked) == 2


def test_the_first_page_after_a_start_waits_a_little_longer_as_there_is_nothing_to_show_yet():
    slow = SlowYahoo(_yahoo(25000.0, 25250.0))
    threading.Timer(0.7, slow.go.set).start()
    assert dm.market(None, None, slow, wait=0.5)["nifty_close"] == 25250.0
    silent = SlowYahoo(b"")
    dm._cache.clear()
    began = time.monotonic()
    assert dm.market(None, None, silent, wait=0.05)["nifty_close"] is None and time.monotonic() - began < 2
    silent.go.set()


def test_nifty_and_vix_are_asked_for_at_the_same_time():
    both = threading.Barrier(2, timeout=5)                    # asked one after the other, the first never gets past it

    def fetch(url):
        both.wait()
        return _yahoo(25000.0, 25250.0)
    m = dm.market(None, None, fetch)
    assert m["nifty_close"] == 25250.0 and m["vix"] == 25250.0


def test_the_daily_look_for_early_signs_waits_for_the_real_figure(tmp_db):
    """It sends the warning to the phone: it must not go by an old figure because Yahoo is slow."""
    from app import early_signs

    slow = SlowYahoo(_yahoo(14.0, 9.5))
    threading.Timer(0.3, slow.go.set).start()
    quiet = next(s for s in early_signs.build(tmp_db, fetch=slow)["signs"] if s["key"] == "quiet")
    assert quiet["state"] == "watch" and quiet["value"] == 9.5


def test_a_question_that_failed_is_asked_again_later():
    """A thread that ended, however it ended, never stands in the way of the next question."""
    dm.daily_closes("%5ENSEI", lambda url: b"not json")
    kept = dm._cache["%5ENSEI"]
    assert kept["v"] == {} and not kept["asking"].is_alive()
    kept["at"] -= dm.RETRY_SEC + 1
    assert list(dm.daily_closes("%5ENSEI", lambda url: _yahoo(25000.0)).values()) == [25000.0]


def test_the_routes(client, auth, monkeypatch):  # noqa: F811
    from app.deps import ctx

    monkeypatch.setattr(dm, "_fetch", lambda url: (_ for _ in ()).throw(OSError("offline")))
    dm._cache.clear()
    db = ctx().db
    tid = db.add_trade(dict(TRADE))
    detail = client.get(f"/api/trades/{tid}/detail", headers=auth).json()
    assert detail["greeks"]["entry"]["delta"] > 0.5 and detail["greeks"]["split"]["nifty_points"] == 60.0
    rows = client.get("/api/trades", headers=auth).json()["trades"]
    assert rows[0]["greeks"]["delta_in"] == detail["greeks"]["entry"]["delta"]
    m = client.get("/api/desk/metrics", headers=auth).json()
    assert m["performance"]["trades"] == 1 and m["vs_nifty"]["available"] is False and "market" in m
    assert math.isfinite(m["performance"]["expectancy"])
    dm._cache.clear()
