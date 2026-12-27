"""Every trade's price path, stored when it closes and backfilled from what was recorded (app/trade_paths.py).

The prices below are test fixtures shaped like the desk's own records, not market data in the product.
"""

from __future__ import annotations

import gzip
import json
from datetime import date

from app import research, trade_paths
from app.marketdata import recorded
from app.upkeep import Upkeep
from tests.test_desk import auth, client  # noqa: F401  (fixtures)

DAY = "2026-11-10"
TSYM = "NIFTY18NOV2625300CE"


def _trade(db, entry="2026-11-10T11:20:05", exit_="2026-11-10T11:24:40", **kw) -> int:
    t = {"entry_ts": entry, "exit_ts": exit_, "session_date": DAY, "mode": "live", "side": "CE", "strike": 25300,
         "expiry": "2026-11-18", "tsym": TSYM, "qty": 65, "lots": 1, "entry_prem": 100.0, "exit_prem": 112.0,
         "net": 700.0, "reason": "TRAIL", "algo_id": "og"}
    t.update(kw)
    return db.add_trade(t)


def _ticks(db, minutes, start_price=100.0, algo="og", opened="2026-11-10T11:20:05"):
    for i, hhmm in enumerate(minutes):
        for sec in ("05", "35"):
            db.add_tick({"ts": f"{DAY}T{hhmm}:{sec}", "session_date": DAY, "algo_id": algo, "mode": "live",
                         "tsym": TSYM, "side": "CE", "strike": 25300, "expiry": "2026-11-18", "opened_ts": opened,
                         "entry": 100.0, "premium": start_price + i * 3, "peak_pct": None, "stop_price": 55.0,
                         "spot": 25310.0 + i})


def _chain(db, minutes, tsym=TSYM, start=100.0, with_symbol=True):
    for i, hhmm in enumerate(minutes):
        row = [start + i, 1000 + i, 5000, 25300, "CE"] + ([tsym] if with_symbol else [])
        other = [50.0, 10, 10, 25350, "CE"] + (["NIFTY18NOV2625350CE"] if with_symbol else [])
        db.chain_minute_put(DAY, hhmm, {"111": row, "222": other, "_spot": [25300.0 + i]})
    recorded._chain_cache.clear()


def _candles(db, contract_bars, index_bars):
    folder = research.folder(db)
    folder.mkdir(parents=True, exist_ok=True)
    with gzip.open(folder / f"candles-{DAY}.json.gz", "wt", encoding="utf-8") as fh:
        json.dump({"day": DAY, "index": index_bars, "contracts": [{"tsym": TSYM, "bars": contract_bars}]}, fh)


def _session_minutes(start: str, end: str) -> list[str]:
    a = int(start[:2]) * 60 + int(start[3:])
    b = int(end[:2]) * 60 + int(end[3:])
    return [f"{m // 60:02d}:{m % 60:02d}" for m in range(a, b + 1)]


def test_a_closed_trade_is_stored_from_the_programs_own_readings(tmp_db):
    tid = _trade(tmp_db)
    _trade(tmp_db, entry="2026-11-10T13:00:00", exit_=None)          # still open: not captured
    _ticks(tmp_db, ["11:20", "11:21", "11:22", "11:23", "11:24"])
    assert trade_paths.capture_pending(tmp_db) == 1
    p = trade_paths.get(tmp_db, tid)
    assert p["option_resolution"] == "tick" and "program's own readings" in p["option_source"]
    assert p["option"][0] == ["11:20:05", 100.0] and p["option"][-1] == ["11:24:35", 112.0]
    assert p["option_coverage"] == 1.0
    assert p["spot"][0] == ["11:20", 25310.0] and p["spot_source"]
    # Nothing left to do on the next tick.
    assert trade_paths.capture_pending(tmp_db) == 0


def test_a_past_trade_without_readings_is_backfilled_from_the_chain_and_runs_past_the_exit(tmp_db):
    tid = _trade(tmp_db)
    _chain(tmp_db, _session_minutes("11:15", "15:10"))
    trade_paths.capture_pending(tmp_db)
    p = trade_paths.get(tmp_db, tid)
    assert "option chain" in p["option_source"] and p["option_resolution"] == "minute"
    assert [x[0] for x in p["option"]] == ["11:20", "11:21", "11:22", "11:23", "11:24"]
    assert p["option"][0][1] == 105.0                       # 11:20 is the sixth minute kept
    assert p["minutes_complete"] and p["minutes"][-1][0] == "15:09"
    assert p["spot"][0] == ["11:20", 25305.0]
    # The exit-rule replay reads it: the whole path, decided past the live exit.
    path = research.path(tmp_db, tmp_db.trade_by_id(tid), day_candles=None)
    assert path["complete"] and path["bars"][0] == ("11:21", 106.0)
    assert research.rules_on_trade(tmp_db, tmp_db.trade_by_id(tid), day_candles=None)["rules"]


def test_older_chain_minutes_without_the_symbol_match_by_strike_and_say_so(tmp_db):
    tid = _trade(tmp_db)
    _chain(tmp_db, _session_minutes("11:20", "11:24"), with_symbol=False)
    trade_paths.capture_pending(tmp_db)
    assert "matched by strike and side" in trade_paths.get(tmp_db, tid)["option_source"]


def test_after_close_candles_replace_a_chain_path_on_the_next_refresh(tmp_db):
    tid = _trade(tmp_db)
    _chain(tmp_db, _session_minutes("11:20", "11:24"))
    trade_paths.capture_pending(tmp_db)
    assert "option chain" in trade_paths.get(tmp_db, tid)["option_source"]
    mins = _session_minutes("09:15", "15:29")
    _candles(tmp_db, [[m, 90.0, 91.0, 89.0, 90.0 + i * 0.1, 100] for i, m in enumerate(mins)],
             [[m, 25000.0, 25001.0, 24999.0, 25000.0 + i] for i, m in enumerate(mins)])
    assert trade_paths.refresh_recent(tmp_db, today=date(2026, 11, 10)) == 1
    p = trade_paths.get(tmp_db, tid)
    assert "candles" in p["option_source"] and p["minutes_complete"]
    assert "candles" in p["spot_source"]
    assert trade_paths.refresh_recent(tmp_db, today=date(2026, 11, 10)) == 0     # nothing new: no rewrite


def test_a_trade_with_nothing_recorded_is_stored_empty_and_counted(tmp_db):
    tid = _trade(tmp_db)
    _trade(tmp_db, entry="2026-11-10T12:00:00", exit_="2026-11-10T12:30:00")
    _ticks(tmp_db, ["12:00", "12:01"], opened="2026-11-10T12:00:00")
    trade_paths.capture_pending(tmp_db)
    p = trade_paths.get(tmp_db, tid)
    assert p["option"] == [] and p["option_source"] is None
    s = trade_paths.coverage_summary(tmp_db)
    assert s["closed_trades"] == 2 and s["captured"] == 2 and s["pending"] == 0
    assert s["with_option_prices"] == 1 and s["without_prices"] == 1 and s["tick_resolution"] == 1
    assert s["full_window"] == 0                # two minutes of a thirty-one-minute trade


def test_the_upkeep_clock_captures_paths(tmp_db):
    tid = _trade(tmp_db)
    _ticks(tmp_db, ["11:20", "11:21"])
    up = Upkeep(tmp_db, sender=lambda *a, **k: {}, fetch=lambda url: None, angel=lambda *a, **k: None)
    assert up.trade_paths(None)["stored"] == 1
    assert trade_paths.get(tmp_db, tid)["option"]


def test_replay_carries_each_trades_stored_path(tmp_db):
    tmp_db.upsert_algo("og", "og")
    tid = _trade(tmp_db)
    _ticks(tmp_db, ["11:20", "11:21", "11:22"])
    from app import replay

    s = replay.session(tmp_db, DAY, "og")
    assert s["paths"][str(tid)]["option"][0] == ["11:20:05", 100.0]


def test_the_api_returns_a_trades_path_and_captures_it_on_demand(client, auth):  # noqa: F811
    from app.deps import ctx

    db = ctx().db
    # The prices first, as in life: they are read while the trade is open. The app's housekeeping runs beside this
    # test; between a closed trade and its prices it stored an empty path (GitHub, 28 Dec 2026).
    _ticks(db, ["11:20", "11:21", "11:22"])
    tid = _trade(db)
    r = client.get(f"/api/trades/{tid}/path", headers=auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["path"]["option"][0] == ["11:20:05", 100.0] and body["trade"]["tsym"] == TSYM
    assert client.get("/api/trades/99999/path", headers=auth).status_code == 404
    open_id = _trade(db, entry="2026-11-10T14:00:00", exit_=None)
    assert client.get(f"/api/trades/{open_id}/path", headers=auth).json()["open"] is True
    cov = client.get("/api/trades/paths/coverage", headers=auth).json()
    assert cov["with_option_prices"] == 1
    assert client.get(f"/api/trades/{tid}/path").status_code == 401

