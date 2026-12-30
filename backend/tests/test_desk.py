"""Deck feeds: health, news, ticker and the downloadable reports."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.security import hash_password
from tests.test_algos import FakeSupervisor  # noqa: F401 - reused test double

PASSWORD = "meridian-test-password"
os.environ.setdefault("MERIDIAN_PASSWORD_HASH", hash_password(PASSWORD, rounds=1000))


@pytest.fixture
def client(monkeypatch, tmp_path):
    from app import deps
    from app.config import settings
    from tests.test_algos import FakeSupervisor as FS

    monkeypatch.setattr(settings, "db_path", tmp_path / "desk.db")
    monkeypatch.setattr(settings, "password_hash", os.environ["MERIDIAN_PASSWORD_HASH"])
    monkeypatch.setattr(deps, "Supervisor", FS)
    # The machine the tests run on is not the VM: its disk, memory or load must not file
    # alerts into the journal these tests count (a crowded CI box or container would).
    from app import upkeep

    monkeypatch.setattr(upkeep.Upkeep, "machine_warnings", lambda self, now: [])

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth(client):
    from tests.auth_helpers import bearer

    return bearer(client, PASSWORD)


@pytest.fixture
def seeded(client, auth, monkeypatch):
    from datetime import datetime

    from app.deps import ctx
    from shared import db as dbmod

    # Equity marks and events are stamped with the clock; pin it inside the
    # September the report tests ask for, so they do not depend on today's date.
    monkeypatch.setattr(dbmod, "now_ist", lambda: datetime(2026, 9, 2, 11, 0, 0))
    db = ctx().db
    for i in range(4):
        db.add_trade({
            "entry_ts": f"2026-09-0{i + 1}T10:20", "exit_ts": f"2026-09-0{i + 1}T11:00",
            "session_date": f"2026-09-0{i + 1}", "mode": "paper", "view": "C",
            "tsym": f"NIFTY10SEP2624{i}00CE", "lots": 2, "qty": 150,
            "entry_prem": 140.0, "exit_prem": 170.0 if i % 2 else 110.0,
            "net": 2000.0 if i % 2 else -1200.0, "charges": 80.0,
            "reason": "TARGET" if i % 2 else "STOP", "algo_id": "gk50k",
        })
    db.add_equity_sample("2026-09-01", 50000, 0, 50000, 0, algo_id="gk50k", mode="paper")
    db.add_equity_sample("2026-09-02", 46000, -4000, 50000, -4000, algo_id="gk50k", mode="paper")
    db.add_event("error", "broker timeout", source="engine", algo_id="gk50k")
    return db


# ── auth ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("path", ["/api/health/detail", "/api/news", "/api/ticker"])
def test_desk_feeds_need_a_token(client, path):
    assert client.get(path).status_code == 401


# ── health ───────────────────────────────────────────────────────────────────
def test_health_detail_reports_every_component(client, auth):
    body = client.get("/api/health/detail", headers=auth).json()
    assert body["state"] in ("ok", "warning", "critical", "unknown")
    keys = {c["key"] for c in body["checks"]}
    assert {"memory", "disk", "database", "engines"} <= keys
    assert body["uptime_seconds"] >= 0


def test_health_grades_thresholds_in_both_directions():
    from app.health import _grade

    assert _grade(2500, 1024, 2048, higher_is_worse=True) == "critical"
    assert _grade(1500, 1024, 2048, higher_is_worse=True) == "warning"
    assert _grade(200, 1024, 2048, higher_is_worse=True) == "ok"
    # Disk is the other way round: small is bad.
    assert _grade(100, 1024, 256, higher_is_worse=False) == "critical"
    assert _grade(800, 1024, 256, higher_is_worse=False) == "warning"
    assert _grade(9000, 1024, 256, higher_is_worse=False) == "ok"
    assert _grade(None, 1, 2, higher_is_worse=True) == "unknown"


# ── news ─────────────────────────────────────────────────────────────────────
def test_news_never_raises_when_every_feed_is_down(client, auth, monkeypatch):
    from app import feeds

    def boom(url):
        raise OSError("network unreachable")

    monkeypatch.setattr(feeds, "_fetch", boom)
    fresh = feeds.NewsFeed()
    body = fresh.get(force=True)
    assert body["items"] == []
    assert body["errors"], "a total outage should be reported, not hidden"


def test_news_parses_rss_and_drops_incomplete_items():
    from app.feeds import _parse_rss

    xml = b"""<?xml version="1.0"?><rss version="2.0"><channel>
    <item><title>Nifty ends higher</title><link>https://e.test/a</link>
      <description>&lt;p&gt;Markets   rose&lt;/p&gt;</description>
      <pubDate>Mon, 14 Sep 2026 10:30:00 +0530</pubDate></item>
    <item><title>Missing link</title></item>
    <item><link>https://e.test/c</link></item>
    </channel></rss>"""
    items = _parse_rss("Test", xml)
    assert len(items) == 1
    assert items[0]["summary"] == "Markets rose"  # tags stripped, whitespace collapsed
    assert items[0]["published"].startswith("2026-09-14T05:00")


def test_a_headline_leads_to_a_web_address_only():
    """It is opened from the desk, with whoever reads it signed in."""
    from app.feeds import _parse_rss

    links = ("javascript:alert(1)", "data:text/html,x", "//e.test/a", "HTTPS://e.test/b", "http://e.test/c")
    xml = "<rss><channel>" + "".join(f"<item><title>t</title><link>{x}</link></item>" for x in links) + "</channel></rss>"
    assert [i["link"] for i in _parse_rss("Test", xml.encode())] == list(links[3:])


def test_news_deduplicates_across_sources(monkeypatch):
    from app import feeds

    def two_sources(url):
        return b"""<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>Same headline everywhere</title><link>https://e.test/x</link>
        <pubDate>Mon, 14 Sep 2026 10:30:00 +0530</pubDate></item>
        </channel></rss>"""

    monkeypatch.setattr(feeds, "_fetch", two_sources)
    feed = feeds.NewsFeed(feeds=(("A", "https://a.test"), ("B", "https://b.test")))
    body = feed.get(force=True)
    assert len(body["items"]) == 1, "the same headline from two sources must appear once"


def test_news_keeps_the_last_good_payload_when_a_refresh_fails(monkeypatch):
    from app import feeds

    good = b"""<?xml version="1.0"?><rss version="2.0"><channel>
    <item><title>Cached headline</title><link>https://e.test/1</link>
    <pubDate>Mon, 14 Sep 2026 10:30:00 +0530</pubDate></item></channel></rss>"""
    monkeypatch.setattr(feeds, "_fetch", lambda url: good)
    feed = feeds.NewsFeed(feeds=(("A", "https://a.test"),))
    assert feed.get(force=True)["items"]

    # Age the cache past the TTL so the next call is a genuine refresh rather
    # than one the force-throttle serves from cache.
    feed._cache.fetched_at -= feed.ttl + 1

    monkeypatch.setattr(feeds, "_fetch", lambda url: (_ for _ in ()).throw(OSError("down")))
    after = feed.get(force=True)
    assert after["items"], "a failed refresh must not blank the panel"
    assert after["errors"]


# ── ticker ───────────────────────────────────────────────────────────────────
def _no_chart(monkeypatch, bars=None):
    from app import market

    monkeypatch.setattr(market, "nifty_chart", lambda db, fetch=None: {
        "source": "yahoo" if bars else None, "label": "Yahoo Finance (public feed, may lag a minute)" if bars else None,
        "bars": bars or []})


def test_ticker_is_empty_before_any_engine_publishes(client, auth, monkeypatch):
    _no_chart(monkeypatch)
    body = client.get("/api/ticker", headers=auth).json()
    assert body["live"] is False and body["spot"] is None
    assert body["server_time"]


def test_ticker_reads_the_spot_where_the_engine_publishes_it(client, auth):
    """The engine puts the index under "signal"; reading "market" showed no
    price at all while the engine was running."""
    from app.deps import ctx
    from engine.clock import now_ist
    from shared.db import snapshot_key

    ctx().db.kv_set(snapshot_key("gk50k"), {
        "ts": now_ist().isoformat(timespec="seconds"),
        "market": {"open": True, "session_date": "2026-09-14"},
        "signal": {"spot": 24981.5, "channel_high": 25100.0, "channel_low": 24800.0, "bar_close": 24979.0},
    })
    ctx().fleet.get("gk50k").state.running = True
    body = client.get("/api/ticker", headers=auth).json()
    assert body["spot"] == 24981.5 and body["live"] is True and body["delayed"] is False
    assert body["channel_high"] == 25100.0 and body["bar_close"] == 24979.0
    assert body["source_algo"] == "gk50k"


def test_ticker_still_reads_older_snapshots(client, auth):
    from app.deps import ctx
    from engine.clock import now_ist
    from shared.db import snapshot_key

    ctx().db.kv_set(snapshot_key("gk50k"), {
        "ts": now_ist().isoformat(timespec="seconds"),
        "market": {"spot": 24981.5, "channel_high": 25100.0, "channel_low": 24800.0},
    })
    ctx().fleet.get("gk50k").state.running = True
    body = client.get("/api/ticker", headers=auth).json()
    assert body["spot"] == 24981.5 and body["live"] is True


def test_a_just_stopped_engines_price_is_not_live(client, auth, monkeypatch):
    """Seconds after a stop its snapshot is still fresh, but it is a record now."""
    from app.deps import ctx
    from engine.clock import now_ist
    from shared.db import snapshot_key

    _no_chart(monkeypatch)
    ctx().db.kv_set(snapshot_key("gk50k"), {
        "ts": now_ist().isoformat(timespec="seconds"),
        "signal": {"spot": 24981.5, "channel_high": 25100.0, "channel_low": 24800.0},
    })
    ctx().fleet.get("gk50k").state.running = False
    body = client.get("/api/ticker", headers=auth).json()
    assert body["live"] is False


def test_with_no_engine_the_strip_shows_the_delayed_public_price(client, auth, monkeypatch):
    """An empty strip read as broken; the chart's public feed has the index."""
    _no_chart(monkeypatch, bars=[{"t": 1, "o": 1, "h": 1, "l": 1, "c": 25012.35}])
    body = client.get("/api/ticker", headers=auth).json()
    assert body["spot"] == 25012.35 and body["delayed"] is True and body["live"] is False
    assert body["source"] == "yahoo" and "Yahoo" in body["label"]
    assert body["channel_high"] is None, "the channel belongs to an engine, never to the public feed"


def test_an_old_engine_price_is_not_shown_as_live(client, auth, monkeypatch):
    from datetime import timedelta

    from app.deps import ctx
    from engine.clock import now_ist
    from shared.db import snapshot_key

    _no_chart(monkeypatch)
    ctx().db.kv_set(snapshot_key("gk50k"), {
        "ts": (now_ist() - timedelta(hours=2)).isoformat(timespec="seconds"),
        "signal": {"spot": 24000.0},
    })
    body = client.get("/api/ticker", headers=auth).json()
    assert body["live"] is False


def test_age_reads_naive_timestamps_as_ist():
    """On a UTC server a naive IST timestamp used to measure 5.5 hours in the future."""
    from datetime import timedelta

    from app.market import _age
    from engine.clock import now_ist

    assert abs(_age(now_ist().isoformat(timespec="seconds"))) < 2
    assert 7190 < _age((now_ist() - timedelta(hours=2)).isoformat(timespec="seconds")) < 7210


# ── reports ──────────────────────────────────────────────────────────────────
def test_report_summary_maths(client, auth, seeded):
    body = client.get(
        "/api/reports", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=auth
    ).json()
    s = body["summary"]
    assert s["trades"] == 4 and s["wins"] == 2 and s["losses"] == 2
    assert s["net_pnl"] == pytest.approx(1600.0)          # 2*2000 - 2*1200
    assert s["profit_factor"] == pytest.approx(4000 / 2400, rel=1e-3)
    # Measured on trading alone: 50,000 opening capital, then -1200, +2000, -1200, +2000 in the order
    # they closed: 48,800 (1,200 below 50,000 = 2.4%), 50,800, 49,600 (1,200 below 50,800 = 2.36%).
    assert s["max_drawdown_rs"] == pytest.approx(1200.0)
    assert s["max_drawdown_pct"] == pytest.approx(2.4)
    # The return basis is stated: the opening balance of the period's first session (this one's on paper, like its trades).
    assert (s["opening_capital"], s["opening_capital_date"]) == (50000.0, "2026-09-01")
    assert s["return_pct"] == pytest.approx(3.2)                 # 1,600 / 50,000
    assert "start_balance" not in s, "the 'usual balance' (median opening) denominator is gone"
    assert s["period"]["net"] == s["net_pnl"] and s["since_inception"]["net"] == pytest.approx(1600.0)
    curve = body["pnl_curve"]
    assert [p["equity"] for p in curve] == [-1200.0, 800.0, -400.0, 1600.0]
    assert curve[-1]["equity"] == pytest.approx(s["net_pnl"]), "the curve ends at the period's trading P&L"
    assert s["errors"] == 1


def test_report_respects_the_date_window(client, auth, seeded):
    body = client.get(
        "/api/reports", params={"start": "2026-09-01", "end": "2026-09-02"}, headers=auth
    ).json()
    assert body["summary"]["trades"] == 2


def test_an_inverted_date_range_is_refused(client, auth):
    r = client.get("/api/reports", params={"start": "2026-09-30", "end": "2026-09-01"}, headers=auth)
    assert r.status_code == 400


def test_csv_download_carries_every_section(client, auth, seeded):
    r = client.get("/api/reports.csv", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=auth)
    assert r.status_code == 200
    assert "attachment;" in r.headers["content-disposition"]
    assert r.headers["content-disposition"].endswith('.csv"')
    for section in ("SUMMARY", "TRADES", "EQUITY MARKS", "EVENT LOG"):
        assert section in r.text
    assert "broker timeout" in r.text


def test_pdf_download_is_a_real_pdf(client, auth, seeded):
    r = client.get("/api/reports.pdf", params={"start": "2026-09-01", "end": "2026-09-30"}, headers=auth)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-1.4")
    assert r.content.rstrip().endswith(b"%%EOF")


def test_pdf_paginates_a_long_report(client, auth):
    from app.deps import ctx
    from app import reports as R

    db = ctx().db
    for i in range(300):
        db.add_trade({"entry_ts": "2026-09-01T10:00", "exit_ts": "2026-09-01T10:05",
                      "session_date": "2026-09-01", "mode": "paper", "tsym": f"SYM{i}",
                      "net": 10.0, "algo_id": "gk50k"})
    payload = R.build_payload(db, "gk50k", "2026-09-01", "2026-09-30", "Long")
    pdf = R.to_pdf(payload)
    assert pdf.count(b"/Type /Page\n") >= 0
    assert b"/Count " in pdf
    # More rows than fit on one page must produce more than one page object.
    assert pdf.count(b"/Type /Page ") > 1


def test_reports_are_scoped_to_one_algo(client, auth, seeded):
    from app.deps import ctx

    ctx().db.add_trade({"entry_ts": "2026-09-01T10:20", "session_date": "2026-09-01",
                        "exit_ts": "2026-09-01T11:00", "mode": "paper", "net": 99999.0,
                        "algo_id": "other"})
    mine = client.get("/api/reports", params={"start": "2026-09-01", "end": "2026-09-30",
                                              "algo_id": "gk50k"}, headers=auth).json()
    assert mine["summary"]["net_pnl"] == pytest.approx(1600.0), "another algo's P&L leaked in"


def test_a_forced_refresh_cannot_hammer_the_publishers(monkeypatch):
    """Otherwise ?force=true is an open tap pointed at someone else's server."""
    from app import feeds

    fetches = {"n": 0}

    def counted(url):
        fetches["n"] += 1
        return b"""<?xml version="1.0"?><rss version="2.0"><channel>
        <item><title>Headline</title><link>https://e.test/1</link>
        <pubDate>Mon, 14 Sep 2026 10:30:00 +0530</pubDate></item></channel></rss>"""

    monkeypatch.setattr(feeds, "_fetch", counted)
    feed = feeds.NewsFeed(feeds=(("A", "https://a.test"),))
    feed.get(force=True)
    first = fetches["n"]
    assert first == 1

    for _ in range(20):
        feed.get(force=True)
    assert fetches["n"] == first, "repeated forced refreshes must be served from cache"


# ── daily log export ─────────────────────────────────────────────────────────
def test_log_export_covers_only_the_requested_day(client, auth):
    from app.deps import ctx

    db = ctx().db
    db.add_event("ok", "today's event", source="engine", algo_id="gk50k")
    with db.conn() as c:
        c.execute(
            "INSERT INTO events(ts, level, source, message, algo_id) VALUES(?,?,?,?,?)",
            ("2026-01-02T10:00:00", "info", "engine", "a different day", "gk50k"),
        )

    body = client.get("/api/logs", params={"day": "2026-01-02"}, headers=auth).json()
    assert body["events"] == 1 and body["day"] == "2026-01-02"


def test_log_summary_counts_errors(client, auth):
    from app.deps import ctx
    from engine.clock import now_ist

    db = ctx().db
    db.add_event("error", "broker timeout", source="engine")
    db.add_event("critical", "kill switch", source="engine")
    db.add_event("info", "routine", source="engine")

    today = now_ist().strftime("%Y-%m-%d")
    body = client.get("/api/logs", params={"day": today}, headers=auth).json()
    assert body["errors"] == 2, "error and critical both count as errors"
    # The API logs its own startup, so the total is >= what this test added.
    assert body["events"] >= 3
    assert body["by_level"]["error"] == 1 and body["by_level"]["critical"] == 1


def test_log_csv_downloads_with_a_dated_filename(client, auth):
    from app.deps import ctx
    from engine.clock import now_ist

    ctx().db.add_event("ok", "engine started", source="engine")
    today = now_ist().strftime("%Y-%m-%d")

    r = client.get("/api/logs.csv", params={"day": today}, headers=auth)
    assert r.status_code == 200
    assert "attachment;" in r.headers["content-disposition"]
    assert today in r.headers["content-disposition"]
    assert "engine started" in r.text
    assert "Timestamp,Level,Source" in r.text


def test_log_text_is_greppable_one_line_per_event(client, auth):
    from app.deps import ctx
    from engine.clock import now_ist

    ctx().db.add_event("error", "broker timeout", source="engine")
    today = now_ist().strftime("%Y-%m-%d")

    r = client.get("/api/logs.txt", params={"day": today}, headers=auth)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    body_lines = [ln for ln in r.text.splitlines() if not ln.startswith("#")]
    assert any("ERROR" in ln and "broker timeout" in ln for ln in body_lines)


def test_log_export_defaults_to_today(client, auth):
    from engine.clock import now_ist

    body = client.get("/api/logs", headers=auth).json()
    assert body["day"] == now_ist().strftime("%Y-%m-%d")


def test_a_malformed_day_is_refused(client, auth):
    r = client.get("/api/logs.csv", params={"day": "not-a-date"}, headers=auth)
    assert r.status_code == 400


def test_an_empty_day_still_produces_a_file(client, auth):
    r = client.get("/api/logs.txt", params={"day": "2019-01-01"}, headers=auth)
    assert r.status_code == 200
    assert "no events recorded" in r.text


def test_logs_need_a_token(client):
    assert client.get("/api/logs.csv").status_code == 401


def test_the_option_chain_explains_itself_while_a_program_trades(client, auth):
    from pathlib import Path

    from app.deps import ctx

    idle = client.get("/api/market/chain", headers=auth).json()
    assert idle["available"] is False and "No program is publishing" in idle["reason"] and "one session per key" in idle["reason"]

    sup = ctx().fleet.get(next(iter(ctx().fleet.all())))
    sup.state.running = True
    sup.program_path = Path("/var/lib/meridian/programs/og/og.py")
    try:
        out = client.get("/api/market/chain", headers=auth).json()
    finally:
        sup.state.running = False
        sup.program_path = None
    assert out["available"] is False
    assert "Your program" in out["reason"] and "request budget" in out["reason"]
    assert "program" in out, "the panel shows the program's own contract instead of an empty box"


def test_the_option_panel_shows_the_contract_of_the_desk_it_is_on(client, auth):
    """With a program on real money and others on paper it showed whichever had written its status last: a paper
    trade stood on the real-money desk as "the contract your program holds"."""
    from pathlib import Path

    from app.deps import ctx
    from shared.db import snapshot_key
    from tests.test_algos import FakeSupervisor as FS

    db, sups = ctx().db, ctx().fleet._sups

    def runs(algo_id, mode, strike, ts):
        db.upsert_algo(algo_id, algo_id, kind="uploaded")
        sup = sups[algo_id] = FS(db, algo_id)
        sup.program_path = Path(f"/var/lib/meridian/programs/{algo_id}/{algo_id}.py")
        sup.state.running, sup.state.mode = True, mode
        db.kv_set(snapshot_key(algo_id), {
            "ts": ts, "engine": {"mode": mode, "name": algo_id}, "signal": {"spot": 25510.0},
            "position": {"tsym": f"NIFTY{strike}CE", "side": "CE", "strike": strike, "expiry": "2026-12-31", "qty": 65,
                         "entry_premium": 180.0, "live_premium": 200.0}})

    runs("practice", "paper", 25600, "2026-12-30T11:00:09")       # the newest status of all
    runs("sketch", "paper", 25700, "2026-12-30T11:00:05")
    runs("real", "live", 25500, "2026-12-30T11:00:01")

    def panel(algo=None):
        p = client.get("/api/market/chain", params={"algo": algo} if algo else {}, headers=auth).json()["program"]
        return p and (p["name"], p["mode"], p["held"]["strike"])

    assert panel() == ("real", "live", 25500), "real money first"
    assert panel("real") == ("real", "live", 25500)
    assert panel("practice") == ("practice", "paper", 25600)
    assert panel("sketch") == ("sketch", "paper", 25700)
    sups["sketch"].state.running = False
    assert panel("sketch") is None, "a stopped algorithm's desk does not show another one's trade"
    sups["real"].state.running = False
    assert panel() == ("practice", "paper", 25600), "only paper left, and it says so"


def test_a_period_report_says_how_it_adds_up_to_every_real_money_trade(client, auth):
    """Reports covers chosen dates; the Blotter every trade. The split makes the two meet."""
    from app.deps import ctx

    db = ctx().db

    def live(day, net):
        db.add_trade({"entry_ts": f"{day}T10:30:00", "exit_ts": f"{day}T11:30:00", "session_date": day, "mode": "live",
                      "side": "CE", "strike": 25500, "expiry": day, "tsym": "NIFTY", "lots": 1, "qty": 65,
                      "entry_prem": 150.0, "exit_prem": 150.0 + (net + 70) / 65, "gross": net + 70, "charges": 70.0,
                      "net": net, "reason": "TRAIL", "algo_id": "og"})

    for day, net in (("2026-09-10", 3000.0), ("2026-09-11", -1000.0),                  # before the period
                     ("2026-10-20", -2000.0), ("2026-10-21", 500.0), ("2026-10-22", -4000.0),  # in it
                     ("2026-11-20", 1000.0)):                                            # after it
        live(day, net)
    # Openings in the period: 40,000 most days, 8,000 on a morning money was moving (a fund transfer).
    for day, bal in (("2026-10-20", 40000), ("2026-10-21", 8000), ("2026-10-22", 40000)):
        db.add_equity_sample(day, bal, 0, bal, 0, algo_id="og")

    s = client.get("/api/reports", params={"start": "2026-10-19", "end": "2026-11-18"}, headers=auth).json()["summary"]
    c = s["context"]
    assert (c["period"]["trades"], c["period"]["net"]) == (3, -5500.0)
    assert (c["before"]["trades"], c["before"]["net"], c["before"]["last"]) == (2, 2000.0, "2026-09-11")
    assert (c["after"]["trades"], c["after"]["net"]) == (1, 1000.0)
    assert (c["all"]["trades"], c["all"]["net"]) == (6, -2500.0)
    assert c["before"]["net"] + c["period"]["net"] + c["after"]["net"] == c["all"]["net"]
    blotter = client.get("/api/trades", headers=auth).json()["stats"]
    assert (blotter["n"], blotter["net"]) == (c["all"]["trades"], c["all"]["net"])   # the Blotter's headline
    assert c["period"]["win_rate_pct"] == pytest.approx(33.33) and c["all"]["win_rate_pct"] == pytest.approx(50.0)
    # The period opens at Angel's 40,000 opening balance on 20 Oct (its first session); in order
    # -2,000, +500, -4,000 takes the equity to 34,500: 5,500 below the 40,000 peak, 13.75% of it.
    assert (s["opening_capital"], s["opening_capital_date"]) == (40000.0, "2026-10-20")
    assert s["max_drawdown_rs"] == pytest.approx(5500.0) and s["max_drawdown_pct"] == pytest.approx(13.75)
    assert s["return_pct"] == pytest.approx(-13.75)               # -5,500 / 40,000
    # Since inception, beside it: all six trades; no balance on record before the first one (10 Sep),
    # so no return is claimed rather than one on a later balance.
    i = s["since_inception"]
    assert (i["trades"], i["net"], i["start"], i["return_pct"]) == (6, -2500.0, "2026-09-10", None)
    assert i["return_basis"] == "no opening balance on record"
    rec = s["reconciliation"]
    assert rec["trades"] == 3 and rec["matched"] + rec["provisional"] + rec["fund_transfer"] == 3
    assert [x["key"] for x in rec["sources"]] == ["angel_ledger", "money_log", "angel_trade_book"]


def test_a_report_with_no_dates_runs_from_inception_to_today(client, auth):
    from app.deps import ctx
    from engine.clock import now_ist

    db = ctx().db
    for day, net in (("2026-09-10", 3000.0), ("2026-10-21", -1000.0)):
        db.add_trade({"entry_ts": f"{day}T10:30:00", "exit_ts": f"{day}T11:30:00", "session_date": day,
                      "mode": "live", "tsym": "NIFTY", "lots": 1, "qty": 65, "entry_prem": 150.0,
                      "exit_prem": 160.0, "gross": net + 70, "charges": 70.0, "net": net, "algo_id": "og"})
    body = client.get("/api/reports", headers=auth).json()
    assert (body["start"], body["end"]) == ("2026-09-10", now_ist().date().isoformat())
    p, i = body["summary"]["period"], body["summary"]["since_inception"]
    assert p["trades"] == i["trades"] == 2 and p["net"] == i["net"] == 2000.0
    assert client.get("/api/reports", params={"start": "2026-10-01"}, headers=auth).json()["summary"]["trades"] == 1
    csv = client.get("/api/reports.csv", headers=auth).text
    assert "SELECTED PERIOD VS SINCE INCEPTION" in csv and "RECONCILIATION" in csv
    assert client.get("/api/reports.pdf", headers=auth).content.startswith(b"%PDF")


def test_a_paper_balance_is_never_the_real_accounts_last_close(client, auth):
    """An algorithm that traded real money this morning and was then started on paper: its balance now is practice money."""
    from app.deps import ctx
    from engine.clock import now_ist
    from shared.db import snapshot_key

    db, today = ctx().db, now_ist().strftime("%Y-%m-%d")
    db.upsert_algo("og", "og", kind="uploaded")
    db.add_trade({"entry_ts": f"{today}T09:30:00", "exit_ts": f"{today}T09:40:00", "session_date": today, "mode": "live",
                  "tsym": "NIFTY", "lots": 1, "qty": 65, "entry_prem": 150.0, "exit_prem": 160.0, "gross": 650.0,
                  "charges": 70.0, "net": 580.0, "algo_id": "og"})
    db.add_equity_sample(today, 50_580.0, 580.0, 50_580.0, day_pl=580.0, algo_id="og", mode="live")

    def last(mode):
        db.kv_set(snapshot_key("og"), {"ts": f"{today}T10:00:00", "engine": {"mode": mode}, "position": None,
                                       "account": {"money": {"balance": 10_00_00_000.0 if mode == "paper" else 50_575.0}}})
        return client.get("/api/equity", headers=auth).json()["daily"][-1]["equity"]

    assert last("live") == 50_575.0
    assert last("paper") == 50_580.0


def test_an_unchanged_answer_comes_back_as_304_with_no_body(client, auth):
    """The dashboard polls; an answer it already has costs a few bytes instead of the whole body."""
    first = client.get("/api/market/expiry-outlook", headers=auth)
    tag = first.headers.get("etag")
    assert first.status_code == 200 and tag and tag.startswith('W/"')
    again = client.get("/api/market/expiry-outlook", headers={**auth, "If-None-Match": tag})
    assert again.status_code == 304 and again.content == b"" and again.headers.get("etag") == tag
    assert again.headers.get("cache-control") == "no-store" and "server-timing" in again.headers
    other = client.get("/api/market/expiry-outlook", headers={**auth, "If-None-Match": 'W/"not-this"'})
    assert other.status_code == 200 and other.json() == first.json()
    # Downloads and errors are never turned into a 304.
    assert client.get("/api/logs.csv?day=2026-11-17", headers={**auth, "If-None-Match": tag}).status_code == 200
    assert client.get("/api/trades/999999/detail", headers={**auth, "If-None-Match": tag}).status_code == 404
