"""End-to-end API tests against the real app, with the supervisor stubbed.

The supervisor is the one component that must never be exercised for real in a
test — starting it would log into a live brokerage — so it is replaced with a
fake that records what it was asked to do.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.security import hash_password
from app.supervisor import Supervisor, SupervisorState

PASSWORD = "meridian-test-password"
os.environ["MERIDIAN_PASSWORD_HASH"] = hash_password(PASSWORD, rounds=1000)


class FakeSupervisor:
    # What happens after a crash is the real thing: a stand-in without the wait hid that no program ever came back (F31).
    note_crash, new_session, restart_due = Supervisor.note_crash, Supervisor.new_session, Supervisor.restart_due

    def __init__(self, db, algo_id="gk50k", mode_provider=None, strategy_path=None):
        self.db = db
        self.algo_id = algo_id
        self.mode_provider = mode_provider
        self.strategy_path = strategy_path
        self.state = SupervisorState()
        self.program_path, self.outfile = None, Path(db.path).parent / f"{algo_id}.out"      # as the real one
        self.calls: list[tuple] = []

    def desired_mode(self):
        return self.state.mode

    def set_mode(self, mode):
        self.state.mode = mode

    stopping = None

    def hold_for_today(self, held=True):
        self.state.manual_override = held

    def refresh(self):
        pass

    def is_program(self, pid=None):
        return False

    def start(self, trigger="manual"):
        self.calls.append(("start", trigger))
        if self.state.running:
            return {"ok": False, "detail": "engine already running"}
        self.state.running = True
        self.state.pid = 1234
        return {"ok": True, "pid": 1234, "mode": self.state.mode}

    def stop(self, reason="manual", force=False, trigger="manual"):
        self.calls.append(("stop", reason, force))
        self.state.running = False
        self.state.pid = None
        return {"ok": True, "detail": "stopped"}

    def restart(self, trigger="manual"):
        self.stop(force=True)
        return self.start(trigger)

    def snapshot(self):
        return {"running": self.state.running, "pid": self.state.pid, "mode": self.state.mode}

    def refresh_state(self):
        pass


@pytest.fixture
def client(monkeypatch, tmp_path):
    from app import deps
    from app.config import settings

    monkeypatch.setattr(settings, "db_path", tmp_path / "api.db")
    monkeypatch.setattr(settings, "password_hash", os.environ["MERIDIAN_PASSWORD_HASH"])
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth(client):
    from tests.auth_helpers import login

    r = login(client, PASSWORD)
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


# ── auth ─────────────────────────────────────────────────────────────────────
def test_health_needs_no_token(client):
    r = client.get("/health")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_health_leaks_no_trading_data(client):
    body = r"{}".join([]) or client.get("/health").text
    for forbidden in ("equity", "position", "strike", "premium"):
        assert forbidden not in body.lower()


def test_login_with_wrong_password_is_rejected(client):
    from tests.auth_helpers import login

    assert login(client, "nope").status_code == 401


def test_status_without_a_token_is_rejected(client):
    assert client.get("/api/status").status_code == 401


def test_status_with_a_garbage_token_is_rejected(client):
    r = client.get("/api/status", headers={"Authorization": "Bearer garbage"})
    assert r.status_code == 401


def test_status_with_a_valid_token_succeeds(client, auth):
    r = client.get("/api/status", headers=auth)
    assert r.status_code == 200
    assert r.json()["fund"] == "Meridian Capital"


def test_me_returns_the_operator(client, auth):
    assert client.get("/api/auth/me", headers=auth).json()["operator"]


def test_ws_ticket_is_scoped_to_ws(client, auth):
    from app.security import authenticate_ws_ticket

    ticket = client.post("/api/auth/ws-ticket", headers=auth).json()["ticket"]
    assert authenticate_ws_ticket(ticket).scope == "ws"


def test_security_headers_are_present(client):
    h = client.get("/health").headers
    assert h["X-Frame-Options"] == "DENY"
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["Cache-Control"] == "no-store"


# ── control surface ──────────────────────────────────────────────────────────
def test_engine_start_and_stop(client, auth):
    assert client.post("/api/control/engine/start", headers=auth).json()["ok"]
    assert client.get("/api/status", headers=auth).json()["engine"]["running"] is True
    assert client.post("/api/control/engine/stop", json={}, headers=auth).json()["ok"]
    assert client.get("/api/status", headers=auth).json()["engine"]["running"] is False


def test_starting_a_running_engine_conflicts(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    assert client.post("/api/control/engine/start", headers=auth).status_code == 409


def test_manual_stop_blocks_the_scheduler_from_restarting(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    client.post("/api/control/engine/stop", json={}, headers=auth)
    assert client.get("/api/status", headers=auth).json()["schedule"]["manual_override"] is True


def test_switching_to_live_has_to_be_confirmed(client, auth):
    """The dashboard asks; an unanswered ask is not a yes."""
    r = client.post("/api/control/mode", json={"mode": "live"}, headers=auth)
    assert r.status_code == 400


def test_switching_to_live_once_confirmed_succeeds(client, auth):
    r = client.post("/api/control/mode", json={"mode": "live", "confirm": True}, headers=auth)
    assert r.status_code == 200 and r.json()["mode"] == "live"


def test_switching_to_paper_needs_no_confirmation(client, auth):
    r = client.post("/api/control/mode", json={"mode": "paper"}, headers=auth)
    assert r.status_code == 200 and r.json()["mode"] == "paper"


def test_mode_cannot_change_while_the_engine_runs(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    r = client.post("/api/control/mode", json={"mode": "live", "confirm": True}, headers=auth)
    assert r.status_code == 409


def test_invalid_mode_is_rejected(client, auth):
    assert client.post("/api/control/mode", json={"mode": "yolo"}, headers=auth).status_code == 422


def test_flatten_requires_the_confirmation_phrase(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    assert client.post("/api/control/flatten", json={}, headers=auth).status_code == 400


def test_flatten_queues_a_command_for_the_engine(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    r = client.post("/api/control/flatten", json={"confirm": "FLATTEN"}, headers=auth)
    assert r.status_code == 200
    actions = [c["action"] for c in client.get("/api/commands", headers=auth).json()["commands"]]
    assert "flatten" in actions


def test_flatten_without_a_running_engine_is_refused(client, auth):
    r = client.post("/api/control/flatten", json={"confirm": "FLATTEN"}, headers=auth)
    assert r.status_code == 409
    assert "Angel One app" in r.json()["detail"]


def test_halt_queues_a_command(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    assert client.post("/api/control/halt", headers=auth).json()["ok"]
    actions = [c["action"] for c in client.get("/api/commands", headers=auth).json()["commands"]]
    assert "halt" in actions


def test_halt_without_a_running_engine_is_refused(client, auth):
    assert client.post("/api/control/halt", headers=auth).status_code == 409


def test_schedule_can_be_armed_and_disarmed(client, auth):
    assert client.post("/api/control/schedule", json={"enabled": True}, headers=auth).json()["enabled"]
    r = client.post("/api/control/schedule", json={"enabled": False}, headers=auth)
    assert r.json()["enabled"] is False


def test_holidays_can_be_added_and_removed(client, auth):
    r = client.post("/api/control/holidays", json={"day": "2026-10-21", "label": "Diwali"}, headers=auth)
    added = {"day": "2026-10-21", "label": "Diwali", "source": "operator"}
    assert added in r.json()["holidays"]
    after = client.delete("/api/control/holidays/2026-10-21", headers=auth).json()["holidays"]
    assert added not in after


def test_nse_holidays_are_loaded_without_anyone_typing_them(client, auth):
    body = client.get("/api/control/holidays", headers=auth).json()
    nse = {h["day"]: h["label"] for h in body["holidays"] if h["source"] == "NSE"}
    assert nse["2026-10-02"] == "Mahatma Gandhi Jayanti"
    assert nse["2026-10-20"] == "Dussehra"
    assert 2026 in body["published_years"]
    sched = client.get("/api/status", headers=auth).json()["schedule"]
    assert sched["calendar_configured"] or not sched["now_ist"].startswith("2026-")
    assert {"today", "ahead", "next_session", "next_holiday"} <= set(sched["closures"])


def test_bad_holiday_date_is_rejected(client, auth):
    r = client.post("/api/control/holidays", json={"day": "21-10-2026"}, headers=auth)
    assert r.status_code == 422


def test_control_endpoints_reject_anonymous_callers(client):
    assert client.post("/api/control/engine/start").status_code == 401
    assert client.post("/api/control/flatten", json={"confirm": "FLATTEN"}).status_code == 401


# ── data surface ─────────────────────────────────────────────────────────────
def test_trades_endpoint_returns_stats(client, auth):
    r = client.get("/api/trades", headers=auth)
    assert r.status_code == 200 and "stats" in r.json()
    # The same reconciliation summary the Reports and Reliability pages show.
    rec = r.json()["reconciliation"]
    assert rec["state"] == "no_trades" and [s["key"] for s in rec["sources"]] == [
        "angel_ledger", "money_log", "angel_trade_book"]
    rel = client.get("/api/reliability", headers=auth).json()["reconciliation"]
    assert rel["state"] == "no_trades" and rel["sources"][2]["state"] in ("read", "not_read", "could_not_read")


def test_the_blotter_lists_trades_by_when_they_were_placed(client, auth):
    """A trade imported late (a program's log read after a restart) is not a newer trade."""
    from app.deps import ctx

    db = ctx().db
    for day in ("2026-10-09", "2026-10-12", "2026-10-08"):
        db.add_trade({"entry_ts": f"{day}T10:30", "exit_ts": f"{day} 12:35", "session_date": day,
                      "mode": "paper", "net": 1.0, "algo_id": "gk50k"})
    rows = client.get("/api/trades", headers=auth).json()["trades"]
    assert [t["session_date"] for t in rows][:3] == ["2026-10-12", "2026-10-09", "2026-10-08"]


def test_the_desks_rows_only_read_matches_the_full_one(client, auth):
    """summary=false (the Desk's recent trades, every 30 s) returns the same rows, reconciled the same way,
    without the headline figures and reconciliation that reconcile every trade ever made."""
    from app.deps import ctx

    db = ctx().db
    algo = "gk-rows"
    db.add_equity_sample("2026-10-12", 50000.0, 0.0, 50000.0, 0.0, algo_id=algo)
    db.add_equity_sample("2026-10-13", 50730.0, 0.0, 50730.0, 0.0, algo_id=algo)   # gross 850 - charges 120
    for hh, gross in (("10", 400.0), ("11", -150.0), ("13", 600.0)):
        db.add_trade({"entry_ts": f"2026-10-12T{hh}:30", "exit_ts": f"2026-10-12 {hh}:50", "session_date": "2026-10-12",
                      "mode": "live", "gross": gross, "charges": 50.0, "net": gross - 50.0, "qty": 65,
                      "entry_prem": 100.0, "exit_prem": 110.0, "algo_id": algo})
    for limit in (2, 3, 10):          # cutting through the day, exactly all, and more than there are
        full = client.get("/api/trades", params={"limit": limit, "algo": algo}, headers=auth).json()
        rows = client.get("/api/trades", params={"limit": limit, "algo": algo, "summary": "0"}, headers=auth).json()
        assert rows == {"trades": full["trades"]}, limit
        assert "stats" in full and "reconciliation" in full
    assert sum(t["charges_angel"] for t in rows["trades"]) == pytest.approx(120.0)


def test_equity_endpoint_returns_both_series(client, auth):
    body = client.get("/api/equity", headers=auth).json()
    assert "intraday" in body and "daily" in body


def test_the_days_chart_is_one_account_even_when_the_day_had_a_paper_run(client, auth):
    """A run on paper in the morning and one on real money after it put both balances on one line."""
    from app.deps import ctx

    db = ctx().db
    for equity, pl, mode in ((500000.0, 0.0, "paper"), (501500.0, 1500.0, "paper"), (20000.0, 0.0, "live"), (20050.0, 50.0, "live")):
        db.add_equity_sample("2026-12-29", equity, 0.0, equity, pl, algo_id="both", mode=mode)
    ask = lambda **q: client.get("/api/equity", params={"algo": "both", "daily": 0, **q}, headers=auth).json()  # noqa: E731
    out = ask()
    assert (out["session_date"], out["recorded"], out["paper"]) == ("2026-12-29", True, False)
    assert [p["equity"] for p in out["intraday"]] == [20000.0, 20050.0]
    # The day ends on paper: the paper account's marks, and called that.
    db.add_equity_sample("2026-12-29", 501500.0, 0.0, 501500.0, 1500.0, algo_id="both", mode="paper")
    out = ask(session_date="2026-12-29")
    assert out["paper"] is True and [p["equity"] for p in out["intraday"]] == [500000.0, 501500.0, 501500.0]
    # Marks from before the mode was kept are real money's; a day without any is an empty chart.
    db.add_equity_sample("2026-12-28", 19000.0, 0.0, 19000.0, 0.0, algo_id="both")
    out = ask(session_date="2026-12-28")
    assert out["paper"] is False and [p["equity"] for p in out["intraday"]] == [19000.0]
    assert ask(session_date="2026-12-27") == {"intraday": [], "session_date": "2026-12-27", "recorded": True,
                                              "paper": False, "daily": []}


def test_events_endpoint_records_api_activity(client, auth):
    client.post("/api/control/schedule", json={"enabled": True}, headers=auth)
    messages = [e["message"] for e in client.get("/api/events", headers=auth).json()["events"]]
    assert any("auto start/stop" in m for m in messages)


def test_audit_log_records_control_actions(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    actions = [e["action"] for e in client.get("/api/audit", headers=auth).json()["entries"]]
    assert "engine.start" in actions


def test_snapshot_endpoint_is_shaped_for_the_dashboard(client, auth):
    body = client.get("/api/snapshot", headers=auth).json()
    assert set(body) == {"snapshot", "status"}


# ── strategy tuning ──────────────────────────────────────────────────────────
def test_tuning_requires_a_token(client):
    assert client.get("/api/tuning").status_code == 401


def test_tuning_returns_schema_and_defaults(client, auth):
    body = client.get("/api/tuning", headers=auth).json()
    assert body["overrides"] == {} and body["changed"] == []
    keys = {p["key"] for p in body["params"]}
    assert {"STOP_FRAC", "TARGET_PTS", "ENTRY_START"} <= keys
    assert body["effective"]["STOP_FRAC"] == body["defaults"]["STOP_FRAC"]


def test_tuning_never_exposes_non_strategy_internals(client, auth):
    keys = {p["key"] for p in client.get("/api/tuning", headers=auth).json()["params"]}
    for internal in ("INDEX_TOKEN", "LOT_SIZE", "RATE_LIMITS", "DB_PATH", "NTP_SERVERS"):
        assert internal not in keys


def test_a_safer_change_saves_without_the_phrase(client, auth):
    r = client.post("/api/tuning", json={"values": {"STOP_FRAC": 0.30}}, headers=auth)
    assert r.status_code == 200
    assert r.json()["overrides"]["STOP_FRAC"] == 0.30
    assert r.json()["changed"] == ["STOP_FRAC"]


def test_a_riskier_change_is_refused_without_the_phrase(client, auth):
    r = client.post("/api/tuning", json={"values": {"STOP_FRAC": 0.70}}, headers=auth)
    assert r.status_code == 400 and "RETUNE" in r.json()["detail"]
    assert client.get("/api/tuning", headers=auth).json()["overrides"] == {}


def test_a_riskier_change_saves_with_the_phrase(client, auth):
    r = client.post(
        "/api/tuning", json={"values": {"STOP_FRAC": 0.70}, "confirm": "RETUNE"}, headers=auth
    )
    assert r.status_code == 200 and r.json()["overrides"]["STOP_FRAC"] == 0.70


def test_an_out_of_bounds_value_is_refused(client, auth):
    r = client.post("/api/tuning", json={"values": {"MAX_LOTS": 500}}, headers=auth)
    assert r.status_code == 400 and "between" in r.json()["detail"]


def test_an_incoherent_combination_is_refused(client, auth):
    r = client.post(
        "/api/tuning",
        json={"values": {"ENTRY_START": "14:00", "ENTRY_CUTOFF": "11:00"}, "confirm": "RETUNE"},
        headers=auth,
    )
    assert r.status_code == 400


def test_a_value_returned_to_its_default_stops_being_an_override(client, auth):
    client.post("/api/tuning", json={"values": {"STOP_FRAC": 0.30}}, headers=auth)
    defaults = client.get("/api/tuning", headers=auth).json()["defaults"]
    r = client.post("/api/tuning", json={"values": {"STOP_FRAC": defaults["STOP_FRAC"]}}, headers=auth)
    assert r.json()["overrides"] == {} and r.json()["changed"] == []


def test_reset_clears_every_override(client, auth):
    client.post("/api/tuning", json={"values": {"STOP_FRAC": 0.30}}, headers=auth)
    r = client.post("/api/tuning/reset", headers=auth)
    assert r.status_code == 200 and r.json()["overrides"] == {}


def test_saving_while_the_engine_runs_is_staged_not_live(client, auth):
    client.post("/api/control/engine/start", headers=auth)
    r = client.post("/api/tuning", json={"values": {"STOP_FRAC": 0.30}}, headers=auth)
    assert r.json()["pending_restart"] is True


def test_a_tuning_change_is_audited(client, auth):
    client.post("/api/tuning", json={"values": {"TARGET_PTS": 80}}, headers=auth)
    actions = [a["action"] for a in client.get("/api/audit", headers=auth).json()["entries"]]
    assert "tuning.save" in actions


def test_a_refused_command_names_the_program_it_cannot_reach(client, auth):
    """6 Nov 2026: Halt, Resume, Clear weekly kill and Flatten reach only the
    built-in engine. With only an uploaded program trading, the refusal said
    "engine is not running" — read beside a live program as "nothing is
    trading". It now names the program and what does reach it."""
    from app.deps import ctx

    c = ctx()
    c.db.upsert_algo("og", "ganesh_kavach_og_real (3)")
    sup = c.fleet.get("og")
    sup.state.running, sup.state.mode = True, "live"
    for path, body in (("/api/control/halt", None), ("/api/control/resume", {}),
                       ("/api/control/flatten", {"confirm": "FLATTEN"})):
        r = client.post(path, json=body, headers=auth)
        assert r.status_code == 409
        detail = r.json()["detail"]
        assert "ganesh_kavach_og_real (3) (real money)" in detail
        assert "reads no commands" in detail and "Stop on its card" in detail
    actions = [x["action"] for x in client.get("/api/commands", headers=auth).json()["commands"]]
    assert not {"halt", "resume", "flatten"} & set(actions), "nothing was queued for an engine that is off"


def test_the_journal_can_be_read_for_one_day(client, auth):
    """The journal's date picker filtered only the day's summary; the list kept
    scrolling back through earlier days. /events takes the day too."""
    from app.deps import ctx

    db = ctx().db
    for ts, msg in (("2026-11-05T15:20:00", "yesterday"), ("2026-11-06T09:05:00", "today open"),
                    ("2026-11-06T15:25:12", "today close"), ("2026-11-07T09:00:00", "tomorrow")):
        eid = db.add_event("info", msg, source="program", algo_id="og")
        with db.conn() as c:
            c.execute("UPDATE events SET ts=? WHERE id=?", (ts, eid))
    r = client.get("/api/events?day=2026-11-06&algo=og", headers=auth)
    assert [e["message"] for e in r.json()["events"]] == ["today close", "today open"]
    assert client.get("/api/events?day=06-11-2026", headers=auth).status_code == 422


# ── Option A: in-session controls on an uploaded program (7 Nov 2026) ────────
def _program(status_ts=None, position=None):
    from app.deps import ctx
    from app.program_status import program_snapshot
    from engine.clock import now_ist
    from shared.db import snapshot_key

    c = ctx()
    c.db.upsert_algo("og", "ganesh_kavach_og_real (3)")
    c.db.set_algo_fields("og", enabled=1, mode="live")
    sup = c.fleet.get("og")
    sup.state.running, sup.state.mode, sup.state.pid = True, "live", 4242
    ts = status_ts or now_ist().replace(tzinfo=None).isoformat(timespec="seconds")
    raw = {"ts": ts, "pid": 4242, "equity": 45000.0, "day_pnl": 0.0, "position": position}
    c.db.kv_set(snapshot_key("og"), program_snapshot(raw, name="og", mode="live", pid=4242))
    return c, sup


HOLDING = {"tsym": "NIFTY10NOV2624500CE", "right": "CE", "strike": 24500, "qty": 65, "lots": 1,
           "entry": 150.0, "live_premium": 160.0}


def _sells_on_its_way_out(c, sup):
    """What the live program does on Ctrl-C: it sells and books the trade, then exits."""
    from engine.clock import now_ist
    from shared.db import snapshot_key

    stop = sup.stop

    def selling(*a, **kw):
        pos = c.db.kv_get(snapshot_key("og"), {})["position"]
        now = now_ist().replace(tzinfo=None).isoformat(timespec="seconds")
        c.db.add_trade({"entry_ts": pos["opened_ts"], "exit_ts": now, "session_date": now[:10], "mode": "live",
                        "side": pos["side"], "strike": pos["strike"], "tsym": pos["tsym"], "lots": 1, "qty": 65,
                        "entry_prem": 150.0, "exit_prem": 160.0, "gross": 650.0, "charges": 70.0, "net": 580.0,
                        "reason": "STOPPED", "algo_id": "og"})
        return stop(*a, **kw)

    sup.stop = selling


def test_flatten_stops_a_program_so_it_sells_and_stays_armed(client, auth):
    c, sup = _program(position=HOLDING)
    _sells_on_its_way_out(c, sup)
    r = client.post("/api/control/flatten", json={"confirm": "FLATTEN", "algo_id": "og"}, headers=auth)
    assert r.status_code == 200, r.text
    assert "held NIFTY10NOV2624500CE and its sale is in the blotter" in r.json()["detail"]
    assert r.json()["open_trade"] is None
    assert sup.calls and sup.calls[0][0] == "stop" and "flatten from Controls" in sup.calls[0][1]
    assert sup.state.manual_override is True, "the scheduler must not bring it back today"
    assert c.db.algo("og")["enabled"] == 1, "still armed for the next session"
    assert any("FLATTEN requested for ganesh_kavach_og_real (3)" in e["message"] for e in c.db.events(limit=20))


@pytest.mark.parametrize("path,body", [("/api/control/flatten", {"confirm": "FLATTEN", "algo_id": "og"}),
                                       ("/api/algos/og/stop", None)], ids=["flatten", "stop"])
def test_a_stop_that_booked_no_sale_does_not_claim_one(client, auth, monkeypatch, path, body):
    """Flatten answered "it held X and sold it on its way out" whatever had happened: a program that died inside
    its sale, or was ended before it, left the trade open behind a message saying it was gone."""
    from app import trade_watch

    monkeypatch.setattr(trade_watch, "SALE_WAIT_SEC", 0.2)
    _, sup = _program(position=HOLDING)
    r = client.post(path, json=body, headers=auth)
    assert r.status_code == 200, r.text
    assert sup.calls and sup.calls[0][0] == "stop"
    said = r.json()["detail"]
    assert r.json()["open_trade"] == "NIFTY10NOV2624500CE"
    assert "No sale of NIFTY10NOV2624500CE" in said and "Angel One app" in said and "sold it" not in said


@pytest.mark.parametrize("path,body", [("/api/control/flatten", {"confirm": "FLATTEN", "algo_id": "og"}),
                                       ("/api/algos/og/stop", None)], ids=["flatten", "stop"])
def test_a_paper_trade_is_never_to_be_sold_at_angel(client, auth, monkeypatch, path, body):
    from app import trade_watch
    from shared.db import snapshot_key

    monkeypatch.setattr(trade_watch, "SALE_WAIT_SEC", 0.2)
    c, sup = _program(position=HOLDING)
    sup.state.mode = "paper"
    snap = c.db.kv_get(snapshot_key("og"))
    c.db.kv_set(snapshot_key("og"), {**snap, "engine": {**snap["engine"], "mode": "paper"}})
    said = client.post(path, json=body, headers=auth).json()["detail"]
    assert "No sale of NIFTY10NOV2624500CE" in said and "nothing of it is at Angel" in said
    assert "Angel One app" not in said and "square it off" not in said


@pytest.mark.parametrize("mode", ["live", "paper"])
def test_flatten_that_could_not_stop_the_program(client, auth, mode):
    _, sup = _program(position=HOLDING)
    sup.state.mode = mode
    sup.stop = lambda *a, **kw: {"ok": False, "detail": "it would not stop"}
    r = client.post("/api/control/flatten", json={"confirm": "FLATTEN", "algo_id": "og"}, headers=auth)
    assert r.status_code == 409
    said = r.json()["detail"]
    if mode == "paper":
        assert "nothing of it is at Angel" in said and "Angel One app" not in said
    else:
        assert "if NIFTY10NOV2624500CE is still there, square it off" in said


def test_flatten_says_when_it_does_not_know_what_was_held(client, auth):
    _program(status_ts="2026-01-05T10:00:00", position=None)
    r = client.post("/api/control/flatten", json={"confirm": "FLATTEN", "algo_id": "og"}, headers=auth)
    assert "unknown" in r.json()["detail"] and "Angel One app" in r.json()["detail"]


def test_flatten_on_a_program_still_needs_the_phrase(client, auth):
    _, sup = _program(position=HOLDING)
    assert client.post("/api/control/flatten", json={"algo_id": "og"}, headers=auth).status_code == 400
    assert not sup.calls


def test_halt_stops_a_program_only_when_it_is_flat(client, auth):
    _, sup = _program(position=None)
    r = client.post("/api/control/halt", json={"algo_id": "og"}, headers=auth)
    assert r.status_code == 200, r.text
    assert "stopped while flat" in r.json()["detail"]
    assert sup.calls[0][0] == "stop" and "halt from Controls" in sup.calls[0][1]


def test_halt_refuses_a_program_holding_a_position(client, auth):
    _, sup = _program(position=HOLDING)
    r = client.post("/api/control/halt", json={"algo_id": "og"}, headers=auth)
    assert r.status_code == 409
    assert "holds NIFTY10NOV2624500CE" in r.json()["detail"] and "Flatten" in r.json()["detail"]
    assert not sup.calls, "a halt must never sell"


def test_halt_refuses_when_the_programs_status_is_stale(client, auth):
    _, sup = _program(status_ts="2026-11-06T09:30:00", position=None)
    r = client.post("/api/control/halt", json={"algo_id": "og"}, headers=auth)
    assert r.status_code == 409 and "cannot confirm" in r.json()["detail"]
    assert not sup.calls


def test_a_programs_weekly_kill_cannot_be_cleared_and_resume_means_start(client, auth):
    _, sup = _program()
    r = client.post("/api/control/resume", json={"week": True, "algo_id": "og"}, headers=auth)
    assert r.status_code == 409 and "not available" in r.json()["detail"]
    r = client.post("/api/control/resume", json={"algo_id": "og"}, headers=auth)
    assert r.status_code == 409 and "paper or real money" in r.json()["detail"]
    assert not sup.calls


def test_a_limit_never_splits_a_days_angel_charges(client, auth):
    """Two trades in one session, Angel's balance says Rs 120 of charges for the day.
    Asking for only the newest trade must give it its share of the whole day's
    charges, not the whole Rs 120 (the limit used to reconcile only what it kept)."""
    from app.deps import ctx

    db = ctx().db
    algo = "gk-limit"
    db.add_equity_sample("2026-10-12", 50000.0, 0.0, 50000.0, 0.0, algo_id=algo)
    db.add_equity_sample("2026-10-13", 50880.0, 0.0, 50880.0, 0.0, algo_id=algo)   # gross 1000 - charges 120
    for hh, gross in (("10", 400.0), ("13", 600.0)):
        db.add_trade({"entry_ts": f"2026-10-12T{hh}:30", "exit_ts": f"2026-10-12 {hh}:50", "session_date": "2026-10-12",
                      "mode": "live", "gross": gross, "charges": 50.0, "net": gross - 50.0, "qty": 65,
                      "entry_prem": 100.0, "exit_prem": 110.0, "algo_id": algo})
    both = client.get("/api/trades", params={"limit": 2}, headers=auth).json()["trades"]
    newest = client.get("/api/trades", params={"limit": 1}, headers=auth).json()["trades"]
    assert sum(t["charges_angel"] for t in both) == pytest.approx(120.0)
    from app import ledger

    # Recorded charges were 50 a trade; only the whole day's balance gives Angel's 60.
    assert len(newest) == 1 and newest[0]["charges_angel"] == pytest.approx(60.0)
    assert newest[0]["reconciled"] == ledger.LEDGER
    assert newest[0]["charges_angel"] == next(t["charges_angel"] for t in both if t["id"] == newest[0]["id"])
