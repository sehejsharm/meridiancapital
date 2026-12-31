"""Faster reads that must answer exactly what the slower ones did (measured on a year of data, 1 Dec 2026).

* each session's opening balance: hopping the index from session to session instead of grouping every sample
  (~10 ms a call, called several times by every ledger page);
* a date range of the journal: sorting the matching ids alone instead of every matching row;
* the blotter's Greeks: one implied-volatility solve per distinct contract moment, not two per trade per visit;
* the research pages: a day with no candles kept is looked up once, not once more per trade;
* the live feed: one database trip a second, and each message encoded once for every dashboard.
"""

from __future__ import annotations

import asyncio
import json
import random
from decimal import Decimal

from app import hub as hub_mod
from app import ledger, research, trade_greeks


def _openings_by_grouping(db, algo_id):
    """The query openings() used before, as the reference."""
    with db.conn() as c:
        rows = c.execute(
            """SELECT e.session_date, e.equity, e.day_pl FROM equity_samples e
               JOIN (SELECT MIN(id) AS id FROM equity_samples WHERE algo_id = ? GROUP BY session_date) first
                 ON first.id = e.id ORDER BY e.session_date""", (algo_id,)).fetchall()
    return {r["session_date"]: ledger._d(Decimal(str(r["equity"])) - Decimal(str(r["day_pl"])))
            for r in rows if r["equity"] is not None and r["day_pl"] is not None}


def test_openings_match_the_grouping_query_across_algorithms_and_days(tmp_db):
    rnd = random.Random(7)
    days = [f"2026-10-{d:02d}" for d in (5, 6, 7, 9, 12, 13, 14)]
    # Interleaved writers, sessions written out of order, a session with a NULL day P&L first.
    for _ in range(600):
        algo = rnd.choice(["og", "other", "third"])
        day = rnd.choice(days)
        day_pl = None if rnd.random() < 0.05 else round(rnd.uniform(-900, 900), 2)
        tmp_db.add_equity_sample(day, round(rnd.uniform(40_000, 60_000), 2), 0.0, None, day_pl, algo_id=algo)
    for algo in ("og", "other", "third", "nobody"):
        got = ledger.openings(tmp_db, algo)
        assert got == _openings_by_grouping(tmp_db, algo)
        assert list(got) == sorted(got), "in session order, as before"
    assert ledger.openings(tmp_db, "nobody") == {}


def test_openings_take_each_sessions_first_sample(tmp_db):
    tmp_db.add_equity_sample("2026-10-13", 46_910.77, 0.0, None, 0.0, algo_id="og")
    tmp_db.add_equity_sample("2026-10-12", 45_291.21, 0.0, None, 0.0, algo_id="og")     # written later, earlier day
    tmp_db.add_equity_sample("2026-10-12", 46_984.46, 0.0, None, 1_693.25, algo_id="og")
    assert ledger.openings(tmp_db, "og") == {"2026-10-12": Decimal("45291.21"), "2026-10-13": Decimal("46910.77")}


def test_a_year_on_paper_is_not_walked_to_find_the_real_money_days(tmp_db):
    """An algorithm on paper has a balance a minute that is none of Angel's: each reading of the books asks the index of
    the real ones and finds the few there are."""
    from app.fund import nav

    for d in range(1, 29):
        for _ in range(40):
            tmp_db.add_equity_sample(f"2026-11-{d:02d}", 200_000.0, 0.0, None, 0.0, algo_id="og", mode="paper")
    tmp_db.add_equity_sample("2026-11-10", 50_100.0, 0.0, None, 100.0, algo_id="og", mode="live")
    tmp_db.add_equity_sample("2026-11-10", 50_300.0, 0.0, None, 300.0, algo_id="og")            # from before the column
    steps = []

    def work(fn):
        """How much the database does for it (not how long it takes): the thread's connection is used again."""
        steps.clear()
        with tmp_db.conn() as c:
            c.set_progress_handler(lambda: steps.append(1) and None, 100)
        try:
            return fn(), len(steps)
        finally:
            with tmp_db.conn() as c:
                c.set_progress_handler(None, 0)

    every, walked = work(lambda: ledger.openings(tmp_db, "og", paper=True))
    assert set(every) == {f"2026-11-{d:02d}" for d in range(1, 29)} and walked > 0
    for fn, want in ((lambda: ledger.openings(tmp_db, "og"), {"2026-11-10": Decimal("50000.00")}),
                     (lambda: nav.closing_equity(tmp_db, "og"), {"2026-11-10": Decimal("50300.00")}),
                     (lambda: nav.on_paper_only(tmp_db, "og"), False)):
        got, steps_for = work(fn)
        assert got == want and steps_for < walked / 4, (got, steps_for, walked)


def _insert_events(db, rows):
    with db.conn() as c:
        c.executemany("INSERT INTO events(ts, level, source, message, extra, algo_id) VALUES(?,?,?,?,?,?)", rows)


def test_a_date_range_of_the_journal_is_unchanged(tmp_db):
    rnd = random.Random(3)
    rows = []
    for i in range(900):
        day = f"2026-11-{rnd.randint(1, 20):02d}"     # ids and times deliberately out of step
        rows.append((f"{day}T{rnd.randint(9, 15):02d}:{rnd.randint(0, 59):02d}:00", rnd.choice(["info", "warn", "error"]),
                     "engine", f"line {i}", json.dumps({"i": i}) if i % 3 == 0 else None, rnd.choice(["og", "system"])))
    _insert_events(tmp_db, rows)

    def reference(limit, lo=None, hi_exclusive=None, algo=None, levels=None):
        with tmp_db.conn() as c:
            all_rows = [dict(r) for r in c.execute("SELECT * FROM events ORDER BY id DESC")]
        keep = [r for r in all_rows if (lo is None or r["ts"] >= lo) and (hi_exclusive is None or r["ts"] < hi_exclusive)
                and (algo is None or r["algo_id"] == algo) and (levels is None or r["level"] in levels)]
        return [r["id"] for r in keep[:limit]]

    ids = lambda evs: [e["id"] for e in evs]  # noqa: E731
    assert ids(tmp_db.events(limit=50, date_from="2026-11-03", date_to="2026-11-09")) == reference(50, "2026-11-03", "2026-11-10")
    assert ids(tmp_db.events(limit=2000, date_from="2026-11-01", date_to="2026-11-20")) == reference(2000, "2026-11-01", "2026-11-21")
    assert ids(tmp_db.events(limit=30, day="2026-11-07", algo_id="og")) == reference(30, "2026-11-07", "2026-11-08", algo="og")
    assert ids(tmp_db.events(limit=40, date_from="2026-11-02", levels=["error"])) == reference(40, "2026-11-02", levels={"error"})
    assert ids(tmp_db.events(limit=40, date_to="2026-11-05", after_id=100)) == [
        i for i in reference(10_000, None, "2026-11-06") if i > 100][:40]
    e = tmp_db.events(limit=1, day=rows[0][0][:10])[0]
    assert set(e) >= {"id", "ts", "level", "source", "message", "extra", "algo_id"}, "whole rows, extra parsed as before"


def test_the_greeks_are_solved_once_per_contract_moment_and_handed_out_as_copies(monkeypatch):
    from datetime import datetime

    trade_greeks._at.cache_clear()
    calls = []
    real = trade_greeks.G.greeks
    monkeypatch.setattr(trade_greeks.G, "greeks", lambda *a: calls.append(a) or real(*a))
    when = datetime(2026, 11, 17, 10, 31)
    a = trade_greeks.at(120.5, 25_480.0, 25_450, "2026-11-22", "CE", when, 65)
    a["delta"] = 99                                      # a caller changing its copy changes nothing for the next
    b = trade_greeks.at(120.5, 25_480.0, 25_450, "2026-11-22", "CE", when, 65)
    assert len(calls) == 1 and b["delta"] != 99 and 0 < b["delta"] < 1
    assert trade_greeks.at(None, 25_480.0, 25_450, "2026-11-22", "CE", when, 65) is None
    assert trade_greeks.at([1], 25_480.0, 25_450, "2026-11-22", "CE", when, 65) is None, "an odd argument still answers"


def test_a_day_without_candles_is_looked_up_once_for_all_its_trades(tmp_db, monkeypatch):
    for i in range(4):
        tmp_db.add_trade({"entry_ts": f"2026-11-17T10:3{i}:00", "exit_ts": f"2026-11-17T11:0{i}:00", "session_date": "2026-11-17",
                          "mode": "live", "side": "CE", "strike": 25450, "tsym": "NIFTY", "qty": 65, "entry_prem": 100.0,
                          "exit_prem": 110.0, "gross": 650.0, "charges": 70.0, "net": 580.0, "algo_id": "og"})
    looked = []
    real = research.candles
    monkeypatch.setattr(research, "candles", lambda db, day: looked.append(day) or real(db, day))
    trades = tmp_db.trades()
    research.rules_report(tmp_db, trades)
    assert looked == ["2026-11-17"]
    looked.clear()
    research.execution_report(tmp_db, trades)
    assert looked == ["2026-11-17"]
    looked.clear()
    research.path(tmp_db, trades[0])                     # asked alone, it still looks the day up itself
    research.execution(tmp_db, trades[0])
    assert looked == ["2026-11-17", "2026-11-17"]


class _Socket:
    def __init__(self):
        self.texts: list[str] = []

    async def send_text(self, text):
        self.texts.append(text)


def test_a_broadcast_is_encoded_once_for_every_dashboard(tmp_db, monkeypatch):
    encoded = []
    real = json.dumps
    monkeypatch.setattr(hub_mod.json, "dumps", lambda *a, **k: encoded.append(1) or real(*a, **k))
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {})
    socks = [_Socket() for _ in range(5)]
    h.clients.update(socks)
    asyncio.run(h.broadcast({"type": "ping", "ts": 1.0}))
    assert len(encoded) == 1 and all(s.texts == ['{"type": "ping", "ts": 1.0}'] for s in socks)


def test_one_seconds_reads_happen_in_one_trip(tmp_db):
    tmp_db.kv_set("engine:snapshot", {"ts": "2026-11-17T10:00:00"})
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False, "uptime_sec": 3}})
    first = tmp_db.add_event("info", "one")
    rev, snap, events, status, encoded = h._read_tick()
    assert snap == {"ts": "2026-11-17T10:00:00"} and [e["id"] for e in events] == [first]
    assert status["engine"]["uptime_sec"] == 3 and "uptime_sec" not in encoded, "compared without its clocks"
    h._last_rev = rev
    assert h._read_tick()[1] is None, "an unchanged snapshot is not read again"


def test_the_level_near_a_trade_is_the_closest_sample_and_is_looked_up_once(tmp_db):
    """The blotter asks for every trade's entry and exit every 30 s: a past moment's level is remembered, a recent one
    (samples may still come) and a missing one are asked again."""
    from datetime import datetime, timedelta

    from engine.clock import now_ist

    trade_greeks._SPOTS.clear()

    def sample(ts: str, spot: float | None, algo: str = "og") -> None:
        tmp_db.add_equity_sample(ts[:10], 45_000.0, 0.0, 45_000.0, 0.0, algo_id=algo, spot=spot)
        with tmp_db.conn() as c:
            c.execute("UPDATE equity_samples SET ts=? WHERE id=(SELECT MAX(id) FROM equity_samples)", (ts,))

    when = datetime(2026, 11, 6, 10, 30, 0)
    sample("2026-11-06T10:24:59", 1.0)             # outside the five minutes
    sample("2026-11-06T10:28:00", 25_400.0)
    sample("2026-11-06T10:29:30", 25_410.0)        # as close as the next: the earlier one, as always
    sample("2026-11-06T10:30:30", 25_420.0)
    sample("2026-11-06T10:30:05", None)            # closest, but it carries no level
    sample("2026-11-06T10:30:01", 99_999.0, "other")
    assert trade_greeks.spot_near(tmp_db, "og", when) == 25_410.0
    asked = []
    real = tmp_db.conn
    tmp_db.conn = lambda: asked.append(1) or real()
    try:
        assert trade_greeks.spot_near(tmp_db, "og", when) == 25_410.0 and not asked, "asked of the database once"
        assert trade_greeks.spot_near(tmp_db, "og", datetime(2026, 11, 6, 14, 0)) is None and len(asked) == 1
        assert trade_greeks.spot_near(tmp_db, "og", datetime(2026, 11, 6, 14, 0)) is None and len(asked) == 2, "a missing level is asked again"
        now = now_ist().replace(microsecond=0)
        sample((now - timedelta(minutes=2)).isoformat(), 25_500.0)
        assert trade_greeks.spot_near(tmp_db, "og", now - timedelta(minutes=1)) == 25_500.0
        sample((now - timedelta(minutes=1)).isoformat(), 25_555.0)
        assert trade_greeks.spot_near(tmp_db, "og", now - timedelta(minutes=1)) == 25_555.0, "a closer sample came in"
    finally:
        tmp_db.conn = real
    assert trade_greeks.spot_near(tmp_db, None, when) is None and trade_greeks.spot_near(tmp_db, "og", None) is None


def test_the_level_near_a_trade_is_found_by_time_not_by_walking_the_day(tmp_db):
    with tmp_db.conn() as c:
        seen = []
        c.set_trace_callback(seen.append)
        trade_greeks._SPOTS.clear()
        from datetime import datetime

        real = tmp_db.conn
        from contextlib import contextmanager

        @contextmanager
        def same():
            yield c

        tmp_db.conn = same
        try:
            trade_greeks.spot_near(tmp_db, "og", datetime(2026, 11, 6, 10, 30))
        finally:
            tmp_db.conn = real
            c.set_trace_callback(None)
        plan = " ".join(str(tuple(r)) for r in c.execute("EXPLAIN QUERY PLAN " + next(q for q in seen if "equity_samples" in q)))
    assert "idx_equity_ts" in plan, plan
