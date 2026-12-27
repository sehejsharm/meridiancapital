"""Rate gauges, hardware alarms, shadow mode and the emergency stop."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.security import hash_password

PASSWORD = "meridian-test-password"
os.environ.setdefault("MERIDIAN_PASSWORD_HASH", hash_password(PASSWORD, rounds=1000))

REFERENCE = None


@pytest.fixture
def client(monkeypatch, tmp_path):
    from app import deps
    from app.config import settings
    from tests.test_algos import FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "room.db")
    monkeypatch.setattr(settings, "password_hash", os.environ["MERIDIAN_PASSWORD_HASH"])
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth(client):
    from tests.auth_helpers import bearer

    return bearer(client, PASSWORD)


# ── rate limiter gauges ──────────────────────────────────────────────────────
def test_the_limiter_reports_a_live_rate_not_just_a_total():
    from engine.broker import RateLimiter

    rl = RateLimiter({"ltp": 8.0})
    for _ in range(10):
        rl.acquire("ltp")
    st = rl.stats()
    endpoint = st["endpoints"][0]
    assert endpoint["calls"] == 10
    assert endpoint["rate_per_sec"] > 0
    assert 0 < endpoint["utilisation"] <= 1.0


def test_utilisation_is_capped_at_one():
    import time

    from engine.broker import RateLimiter

    # A 0.5/s cap over a 10s window is 5 calls at 100%; 8 puts it past the cap.
    rl = RateLimiter({"ltp": 0.5})
    now = time.time()
    for _ in range(8):
        rl.recent["ltp"].append(now)
    endpoint = rl.stats()["endpoints"][0]
    assert endpoint["rate_per_sec"] == 0.8
    assert endpoint["utilisation"] == 1.0, "a gauge must not run past its own dial"


def test_old_calls_leave_the_window():
    import time

    from engine.broker import RateLimiter

    rl = RateLimiter({"ltp": 8.0})
    rl.recent["ltp"].append(time.time() - (rl.WINDOW_SEC + 5))
    assert rl.rate("ltp") == 0.0, "a call older than the window must not count"


def test_penalties_are_counted_per_endpoint():
    from engine.broker import RateLimiter

    rl = RateLimiter({"ltp": 8.0, "candle": 2.0})
    rl.penalise("candle", 0.01)
    rl.penalise("candle", 0.01)
    stats = {e["endpoint"]: e for e in rl.stats()["endpoints"]}
    assert stats["candle"]["throttled"] == 2
    assert stats["ltp"]["throttled"] == 0


def test_peak_utilisation_picks_the_tightest_endpoint():
    import time

    from engine.broker import RateLimiter

    rl = RateLimiter({"ltp": 8.0, "candle": 2.0})
    now = time.time()
    for _ in range(4):
        rl.recent["ltp"].append(now)
    for _ in range(16):
        rl.recent["candle"].append(now)
    st = rl.stats()
    # candle is at 1.6/s of 2/s; ltp at 0.4/s of 8/s. The tighter one wins.
    assert st["peak_utilisation"] == max(e["utilisation"] for e in st["endpoints"])
    assert st["peak_utilisation"] > 0.5


# ── hardware alarms ──────────────────────────────────────────────────────────
def test_health_reports_machine_memory(client, auth):
    body = client.get("/api/health/detail", headers=auth).json()
    keys = {c["key"] for c in body["checks"]}
    assert "system_memory" in keys
    assert "position_open" in body


def test_memory_pressure_is_critical_when_a_position_is_open(client, auth, monkeypatch):
    """The scenario worth shouting about: an OOM kill with capital in the market."""
    from app import health

    monkeypatch.setattr(
        health, "_meminfo",
        lambda: {"total_mb": 1000.0, "available_mb": 150.0, "used_mb": 850.0,
                 "used_fraction": 0.85, "swap_total_mb": 0.0, "swap_used_mb": 0.0,
                 "swap_used_fraction": 0.0},
    )

    monkeypatch.setattr(health, "_position_open", lambda db: False)
    flat = client.get("/api/health/detail", headers=auth).json()
    mem_flat = next(c for c in flat["checks"] if c["key"] == "system_memory")
    assert mem_flat["state"] == "warning"

    monkeypatch.setattr(health, "_position_open", lambda db: True)
    exposed = client.get("/api/health/detail", headers=auth).json()
    mem_open = next(c for c in exposed["checks"] if c["key"] == "system_memory")
    assert mem_open["state"] == "critical"
    assert "POSITION IS OPEN" in mem_open["detail"]
    assert exposed["state"] == "critical"


def test_position_detection_reads_engine_snapshots(client, auth):
    from app.deps import ctx
    from app.health import _position_open
    from shared.db import snapshot_key

    db = ctx().db
    assert _position_open(db) is False
    db.kv_set(snapshot_key("gk50k"), {"position": {"tsym": "NIFTY", "lots": 2}})
    assert _position_open(db) is True


def test_unreadable_meminfo_degrades_quietly(client, auth, monkeypatch):
    from app import health

    monkeypatch.setattr(health, "_meminfo", dict)
    body = client.get("/api/health/detail", headers=auth).json()
    assert body["state"] in ("ok", "warning", "critical", "unknown")
    assert "system_memory" not in {c["key"] for c in body["checks"]}


# ── shadow mode ──────────────────────────────────────────────────────────────
def test_shadow_is_absent_until_configured(client, auth):
    body = client.get("/api/algos/gk50k/shadow", headers=auth).json()
    assert body["configured"] is False


def test_creating_a_shadow_pins_it_to_paper(client, auth):
    r = client.post("/api/algos/gk50k/shadow", json={"enabled": True}, headers=auth)
    assert r.status_code == 200
    shadow_id = r.json()["shadow_algo_id"]
    assert shadow_id == "gk50k-shadow"

    shadow = client.get(f"/api/algos/{shadow_id}", headers=auth).json()
    assert shadow["mode"] == "paper"
    assert shadow["shadow_of"] == "gk50k"


def test_a_shadow_can_never_be_switched_to_live(client, auth):
    """The whole point is that only one of the pair sends orders."""
    client.post("/api/algos/gk50k/shadow", json={"enabled": True}, headers=auth)
    r = client.post(
        "/api/algos/gk50k-shadow/mode",
        json={"mode": "live"},
        headers=auth,
    )
    assert r.status_code == 409
    assert "paper twin" in r.json()["detail"]


def test_a_shadow_cannot_have_a_shadow(client, auth):
    client.post("/api/algos/gk50k/shadow", json={"enabled": True}, headers=auth)
    r = client.post("/api/algos/gk50k-shadow/shadow", json={"enabled": True}, headers=auth)
    assert r.status_code == 400


def test_shadow_can_be_removed(client, auth):
    client.post("/api/algos/gk50k/shadow", json={"enabled": True}, headers=auth)
    r = client.post("/api/algos/gk50k/shadow", json={"enabled": False}, headers=auth)
    assert r.status_code == 200 and r.json()["shadow_algo_id"] is None
    assert client.get("/api/algos/gk50k/shadow", headers=auth).json()["configured"] is False


def test_drag_is_paper_minus_live(client, auth):
    from app.deps import ctx
    from app.shadow import compare

    db = ctx().db
    # Same session: paper thinks +2000 gross with no costs; live kept 1500
    # after 120 of real charges, so 500 of drag, 380 of it slippage.
    db.add_trade({"entry_ts": "2026-09-16T10:30", "exit_ts": "2026-09-16T11:00",
                  "session_date": "2026-09-16", "mode": "paper", "gross": 2000.0,
                  "charges": 0.0, "net": 2000.0, "algo_id": "gk50k-shadow"})
    db.add_trade({"entry_ts": "2026-09-16T10:30", "exit_ts": "2026-09-16T11:00",
                  "session_date": "2026-09-16", "mode": "live", "gross": 1620.0,
                  "charges": 120.0, "net": 1500.0, "algo_id": "gk50k"})

    out = compare(db, "gk50k", "gk50k-shadow")
    assert out["paired_sessions"] == 1
    totals = out["totals"]
    assert totals["paper_net"] == 2000.0
    assert totals["live_net"] == 1500.0
    assert totals["drag"] == 500.0
    assert totals["charges_paid"] == 120.0
    assert totals["slippage_est"] == 380.0
    assert totals["drag_pct_of_paper"] == 25.0


def test_a_session_only_one_side_traded_is_not_paired(client, auth):
    from app.deps import ctx
    from app.shadow import compare

    db = ctx().db
    db.add_trade({"entry_ts": "2026-09-16T10:30", "exit_ts": "2026-09-16T11:00",
                  "session_date": "2026-09-16", "mode": "paper", "net": 900.0,
                  "algo_id": "gk50k-shadow"})
    out = compare(db, "gk50k", "gk50k-shadow")
    assert out["paired_sessions"] == 0, "one-sided sessions must not distort the drag"
    assert out["sessions"][0]["both_traded"] is False


def test_favourable_slippage_shows_as_negative_drag(client, auth):
    from app.deps import ctx
    from app.shadow import compare

    db = ctx().db
    db.add_trade({"entry_ts": "2026-09-16T10:30", "exit_ts": "2026-09-16T11:00",
                  "session_date": "2026-09-16", "mode": "paper", "net": 1000.0,
                  "algo_id": "gk50k-shadow"})
    db.add_trade({"entry_ts": "2026-09-16T10:30", "exit_ts": "2026-09-16T11:00",
                  "session_date": "2026-09-16", "mode": "live", "net": 1100.0,
                  "charges": 100.0, "algo_id": "gk50k"})
    assert compare(db, "gk50k", "gk50k-shadow")["totals"]["drag"] == -100.0


# ── emergency stop ───────────────────────────────────────────────────────────
def test_the_nuke_needs_the_phrase(client, auth):
    r = client.post("/api/control/nuke", json={"confirm": "please"}, headers=auth)
    assert r.status_code == 400 and "NUKE ALL" in r.json()["detail"]


def test_the_nuke_needs_a_session(client):
    assert client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}).status_code == 401


def test_the_nuke_queues_exits_before_stopping_engines(client, auth):
    """A stopped engine cannot square off — the exit has to be queued first."""
    from app.deps import ctx

    client.post("/api/control/engine/start", headers=auth)
    db = ctx().db
    db.kv_set("engine:snapshot", {"position": {"tsym": "NIFTY18SEP26", "lots": 2}})

    r = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth)
    assert r.status_code == 200
    body = r.json()

    assert body["engines_stopped"], "the fleet must come down"
    assert "gk50k" in body["had_open_positions"]
    # The flatten was enqueued for the algo that was holding.
    queued = [c for c in db.recent_commands() if c["action"] == "flatten"]
    assert queued, "an exit must be queued for the open position"


def test_the_nuke_disarms_automation(client, auth):
    """Otherwise the scheduler brings the fleet straight back up."""
    client.post("/api/control/schedule", json={"enabled": True}, headers=auth)
    client.post("/api/control/engine/start", headers=auth)

    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["automation_disarmed"] is True
    assert client.get("/api/status", headers=auth).json()["schedule"]["enabled"] is False


def test_the_nuke_is_audited_as_critical(client, auth):
    client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth)
    actions = [a["action"] for a in client.get("/api/audit", headers=auth).json()["entries"]]
    assert "risk.nuke" in actions
    levels = [e["level"] for e in client.get("/api/events", headers=auth).json()["events"]]
    assert "critical" in levels


def test_the_nuke_never_reports_a_program_as_flat(client, auth):
    """A standalone program publishes no position. Saying "no engine was holding
    a position" while one was trading real money would send the operator home
    with a live position open."""
    from app.deps import ctx

    client.post("/api/control/engine/start", headers=auth)
    ctx().fleet.get("gk50k").program = True

    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()

    assert body["position_unknown"] == ["gk50k"]
    assert "No engine was holding a position" not in body["detail"]
    assert "check the Angel One app" in body["detail"]
    # Nothing is queued for a process that never reads the queue.
    assert not [c for c in ctx().db.recent_commands() if c["action"] == "flatten"]


def _two_programs(client, monkeypatch, stop):
    """A paper program and one on real money, both running, with `stop` as what stopping them does."""
    from app.deps import ctx

    c = ctx()
    for algo_id, mode in (("a-paper", "paper"), ("z-live", "live")):
        c.db.upsert_algo(algo_id, algo_id, kind="uploaded")
        c.db.set_algo_fields(algo_id, mode=mode, enabled=1)
        sup = c.fleet.get(algo_id)
        sup.program, sup.state.running, sup.state.pid, sup.state.mode = True, True, 4242, mode
    monkeypatch.setattr(c.fleet, "stop", stop)
    return c


def test_the_nuke_tells_everything_at_once_real_money_first(client, auth, monkeypatch):
    """They were told one after another: a paper program slow to end held back the one with the real trade."""
    import threading
    import time

    told, live_told = [], threading.Event()

    def stop(algo_id, reason="", force=False, manual=True):
        told.append(algo_id)
        if algo_id == "z-live":
            live_told.set()
        # The paper one ends only after the real one has been told.
        return {"ok": live_told.wait(5), "detail": "stopped"}

    c = _two_programs(client, monkeypatch, stop)
    disarm = c.fleet.disarm

    def slow_for_the_real_one(*algo_ids):
        """The database lets the paper one's entry in first, as it did on a busy machine."""
        time.sleep(0.1 if "z-live" in algo_ids else 0)
        disarm(*algo_ids)

    monkeypatch.setattr(c.fleet, "disarm", slow_for_the_real_one)
    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["ok"] is True, "the paper program's stop held back the real one"
    assert told[0] == "z-live" and sorted(told) == ["a-paper", "z-live"]
    assert not c.db.algo("z-live")["enabled"] and not c.db.algo("a-paper")["enabled"]


def test_the_nuke_says_which_program_did_not_stop(client, auth, monkeypatch):
    def stop(algo_id, reason="", force=False, manual=True):
        if algo_id == "z-live":
            raise RuntimeError("no answer")
        return {"ok": True, "detail": "stopped"}

    _two_programs(client, monkeypatch, stop)
    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["ok"] is False and body["did_not_stop"] == ["z-live"]
    assert "z-live did NOT stop" in body["detail"]


CUT_OFF = {"ok": True, "cut_off": True,
           "detail": "It did not finish stopping in time and was cut off. A trade may still be open: check the Angel One app now."}


def test_a_program_that_was_cut_off_is_named_by_the_nuke_and_by_its_stop_button(client, auth, monkeypatch):
    """It is down, so both said "stopped": the one thing to do, look in Angel, was nowhere."""
    _two_programs(client, monkeypatch, lambda algo_id, **_: CUT_OFF if algo_id == "z-live" else {"ok": True, "detail": "stopped"})
    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["cut_off"] == ["z-live"] and body["did_not_stop"] == []
    assert "z-live did not finish in time and was cut off: a trade may still be open" in body["detail"]
    r = client.post("/api/algos/z-live/stop", headers=auth)
    assert r.status_code == 409 and "A trade may still be open" in r.json()["detail"]
    assert client.post("/api/algos/a-paper/stop", headers=auth).status_code == 200


def test_real_money_does_not_move_while_the_last_ones_trade_may_be_open(client, auth, monkeypatch):
    """Two programs' trades on one account cannot be told apart: the new one could sell or double the old one's."""
    c = _two_programs(client, monkeypatch, lambda algo_id, **_: CUT_OFF)
    started = []
    monkeypatch.setattr(c.fleet, "start", lambda algo_id, **_: started.append(algo_id) or {"ok": True})
    vid = c.db.add_version("a-paper", "print('x')", "sha", "tester")
    c.db.set_algo_fields("a-paper", active_version=vid)
    r = client.post("/api/algos/a-paper/switch", json={"confirm": True}, headers=auth)
    assert r.status_code == 409 and "real money was not moved" in r.json()["detail"], r.text
    assert started == [] and c.db.algo("a-paper")["mode"] == "paper"
    assert not c.db.algo("z-live")["enabled"]


def test_flatten_does_not_claim_a_sale_after_a_cut_off(client, auth, monkeypatch):
    """The program is down, so it answered "stopped. It held X and sold it on its way out"."""
    _two_programs(client, monkeypatch, lambda algo_id, **_: CUT_OFF)
    r = client.post("/api/control/flatten", json={"confirm": "FLATTEN", "algo_id": "z-live"}, headers=auth)
    assert r.status_code == 409 and "A trade may still be open" in r.json()["detail"]


# ── what each program held, and whether it was sold ──────────────────────────
HELD = {"tsym": "NIFTY29DEC2625500CE", "right": "CE", "strike": 25500, "qty": 65, "lots": 1, "entry": 150.0,
        "opened_ts": "2026-12-22T10:41:00"}


def _holding(client, monkeypatch, **held):
    """The two programs, each with a fresh status of its own that says what it holds; stopping one sells nothing."""
    from app import trade_watch
    from app.program_status import program_snapshot
    from engine.clock import now_ist
    from shared.db import snapshot_key

    monkeypatch.setattr(trade_watch, "SALE_WAIT_SEC", 0.2)
    c = _two_programs(client, monkeypatch, lambda algo_id, **_: {"ok": True, "detail": "stopped"})
    for algo_id, mode in (("a-paper", "paper"), ("z-live", "live")):
        raw = {"ts": now_ist().replace(tzinfo=None).isoformat(timespec="seconds"), "pid": 4242, "equity": 45000.0,
               "day_pnl": 0.0, "position": held.get(mode)}
        c.db.kv_set(snapshot_key(algo_id), program_snapshot(raw, name=algo_id, mode=mode, pid=4242))
    return c


def test_the_nuke_says_what_a_program_held_and_whether_it_was_sold(client, auth, monkeypatch):
    """It called every program's position unknown, though each one's status says what it holds, and it never said
    that no sale had been booked."""
    _holding(client, monkeypatch, live=HELD)
    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["had_open_positions"] == ["z-live"] and body["position_unknown"] == []
    assert body["still_open"] == [{"algo_id": "z-live", "tsym": HELD["tsym"]}]
    assert f"No sale is on record for {HELD['tsym']}" in body["detail"] and "Angel One app" in body["detail"]


def test_the_nuke_never_sends_a_paper_trade_to_angel(client, auth, monkeypatch):
    """A shadow holds the live program's own contract. It was listed as an open position to square off at Angel, and
    doing that sells the real trade a second time."""
    c = _holding(client, monkeypatch, paper=HELD)
    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["paper"] == ["a-paper"] and body["still_open"] == [] and body["had_open_positions"] == ["a-paper"]
    assert "a paper trade: nothing of it is at Angel" in body["detail"] and "Angel One app" not in body["detail"]
    said = " ".join(e["message"] for e in c.db.events(limit=20))
    assert "NO SALE ON RECORD" not in said and "1 a paper trade" in said

    _holding(client, monkeypatch, live=HELD, paper={**HELD, "tsym": "NIFTY29DEC2625600CE", "strike": 25600})
    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["still_open"] == [{"algo_id": "z-live", "tsym": HELD["tsym"]}] and body["paper"] == ["a-paper"]
    assert "if the position is there, square it off" in body["detail"] and "25600" not in body["detail"]
    assert "1 had an open position" in body["detail"]


def test_a_paper_program_that_would_not_stop_is_no_position_at_angel(client, auth, monkeypatch):
    c = _holding(client, monkeypatch, paper=HELD)
    monkeypatch.setattr(c.fleet, "stop", lambda algo_id, **_: {"ok": algo_id != "a-paper", "detail": "no answer"})
    body = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth).json()
    assert body["ok"] is False and body["did_not_stop"] == ["a-paper"]
    assert "It is on paper" in body["detail"] and "Angel One app" not in body["detail"]


def test_real_money_does_not_move_while_the_last_ones_sale_is_not_on_record(client, auth, monkeypatch):
    """It stopped by itself and said nothing of a cut-off, but no sale was booked: its trade may still be there."""
    c = _holding(client, monkeypatch, live=HELD)
    started = []
    monkeypatch.setattr(c.fleet, "start", lambda algo_id, **_: started.append(algo_id) or {"ok": True})
    vid = c.db.add_version("a-paper", "print('x')", "sha", "tester")
    c.db.set_algo_fields("a-paper", active_version=vid)
    r = client.post("/api/algos/a-paper/switch", json={"confirm": True}, headers=auth)
    assert r.status_code == 409 and "real money was not moved" in r.json()["detail"], r.text
    assert started == [] and c.db.algo("a-paper")["mode"] == "paper"


def test_a_stop_is_answered_even_when_the_records_cannot_be_read(client, auth, monkeypatch):
    from app import trade_watch

    _holding(client, monkeypatch, live=HELD)
    monkeypatch.setattr(trade_watch, "wait_for_sale", lambda *a: 1 / 0)
    r = client.post("/api/algos/z-live/stop", headers=auth)
    assert r.status_code == 200 and r.json()["open_trade"] is None


def test_the_nuke_is_safe_with_nothing_running(client, auth):
    r = client.post("/api/control/nuke", json={"confirm": "NUKE ALL"}, headers=auth)
    assert r.status_code == 200
    assert r.json()["had_open_positions"] == []
    assert "No engine was holding a position" in r.json()["detail"]


# ── the account budget is shared, not per process ────────────────────────────
def test_two_processes_cannot_each_spend_the_whole_cap(tmp_path):
    """Angel's caps are per API key. Several engines pacing themselves
    independently would present the sum of them to Angel and get banned."""
    from shared.ratelimit import SharedRateLimiter

    db = tmp_path / "budget.db"
    engine_a = SharedRateLimiter(db)
    engine_b = SharedRateLimiter(db)

    admitted = sum(
        1
        for _ in range(10)
        for limiter in (engine_a, engine_b)
        if limiter.reserve("ltp", 4.0) == 0
    )
    assert admitted == 4, f"the account budget was breached: {admitted} calls against a 4/s cap"


def test_the_budget_refills_after_its_window(tmp_path):
    import time

    from shared.ratelimit import SharedRateLimiter

    rl = SharedRateLimiter(tmp_path / "budget.db")
    for _ in range(6):
        rl.reserve("ltp", 2.0)
    assert rl.reserve("ltp", 2.0) > 0, "should be exhausted"
    time.sleep(1.05)
    assert rl.reserve("ltp", 2.0) == 0, "should refill once the window passes"


def test_an_exhausted_budget_advises_a_bounded_wait(tmp_path):
    from shared.ratelimit import SharedRateLimiter

    rl = SharedRateLimiter(tmp_path / "budget.db")
    for _ in range(8):
        rl.reserve("ltp", 2.0)
    wait = rl.reserve("ltp", 2.0)
    assert 0 < wait <= 1.0, "a caller must stay responsive to a shutdown signal"


def test_endpoints_have_independent_budgets(tmp_path):
    from shared.ratelimit import SharedRateLimiter

    rl = SharedRateLimiter(tmp_path / "budget.db")
    for _ in range(5):
        rl.reserve("candle", 2.0)
    assert rl.reserve("candle", 2.0) > 0
    assert rl.reserve("ltp", 8.0) == 0, "exhausting one endpoint must not block another"


def test_usage_is_visible_to_any_reader(tmp_path):
    from shared.ratelimit import SharedRateLimiter

    db = tmp_path / "budget.db"
    writer = SharedRateLimiter(db)
    for _ in range(3):
        writer.reserve("ltp", 8.0)
    assert SharedRateLimiter(db).usage("ltp") == 3


def test_a_broken_ledger_never_stops_the_engine(tmp_path):
    """Losing the shared budget degrades to per-process pacing, not to a halt."""
    from shared.ratelimit import SharedRateLimiter

    rl = SharedRateLimiter(tmp_path / "budget.db")
    rl.path = tmp_path / "nonexistent-dir" / "gone.db"
    assert rl.reserve("ltp", 8.0) == 0.0


def test_the_broker_limiter_defers_to_the_account_budget(tmp_path):
    from engine.broker import RateLimiter
    from shared.ratelimit import SharedRateLimiter

    shared = SharedRateLimiter(tmp_path / "budget.db")
    for _ in range(20):  # another engine has already spent the budget
        shared.reserve("ltp", 2.0)

    waits: list[float] = []
    rl = RateLimiter({"ltp": 2.0}, shared=shared)
    rl.shared.acquire = lambda key, cap, sleep=None: (waits.append(1.0), 1.0)[1]
    rl.acquire("ltp")
    assert waits, "the broker must wait on the account budget, not only on itself"
    assert rl.stats()["shared_budget"] is True
