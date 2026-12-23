"""The desk's tools (app/routers/desk_tools.py): saved views per operator, trade notes and the
post-trade review, the alert centre with acknowledgement, the pre-market checklist and the
week-ahead planner. All of them annotations: a trade's figures, the kill switches and the
programs are exactly as they were."""

from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.security import hash_password
from tests.auth_helpers import approve, device_headers, owner_name

OWNER_PIN = "owner-test-pin-4242"
PW = "operator-pass-123"


@pytest.fixture
def client(monkeypatch, tmp_path):
    from app import alert_centre, deps, operators, reliability
    from app.config import settings
    from tests.test_algos import FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "tools.db")
    monkeypatch.setattr(settings, "password_hash", hash_password(OWNER_PIN, rounds=1000))
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)
    monkeypatch.setattr(operators, "hash_password", lambda p: hash_password(p, rounds=1000))
    # The machine the tests run on is not the VM: no disk or memory warning leaks in.
    from app import health

    monkeypatch.setattr(health, "machine_warnings", lambda db: [])
    # The desk's own jobs start with the server and run on their own clock. In the middle of a test one would
    # send a reminder about an alert the test has just made up, or save its bookkeeping: nobody's request did that.
    from app.notify import Notifier
    from app.upkeep import Upkeep

    monkeypatch.setattr(Upkeep, "tick", lambda self, now=None: None)
    monkeypatch.setattr(Notifier, "tick", lambda self: 0)
    alert_centre.clear_cache()
    reliability.clear_cache()
    from app.main import app

    with TestClient(app) as c:
        yield c
    alert_centre.clear_cache()


def _login(client, body):
    approve()
    r = client.post("/api/auth/login", json=body, headers=device_headers())
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture
def owner(client):
    return _login(client, {"operator": owner_name(), "password": OWNER_PIN})


def _operator(client, owner, name):
    r = client.post("/api/operators", json={"name": name, "password": PW}, headers=owner)
    assert r.status_code == 200, r.text
    return _login(client, {"operator": name.lower(), "password": PW})


@pytest.fixture
def asha(client, owner):
    return _operator(client, owner, "Asha")


@pytest.fixture
def ravi(client, owner):
    return _operator(client, owner, "Ravi")


def _db():
    from app.deps import ctx

    return ctx().db


def _trade(closed=True, **kw) -> int:
    t = {"entry_ts": "2026-11-20T09:31:00", "exit_ts": "2026-11-20T10:02:00" if closed else None,
         "session_date": "2026-11-20", "mode": "live", "side": "CE", "strike": 24000, "tsym": "NIFTY24000CE",
         "lots": 1, "qty": 75, "entry_prem": 101.5, "exit_prem": 120.25, "gross": 1406.25, "charges": 61.2,
         "net": 1345.05, "reason": "trail", "hold_min": 31.0, "algo_id": "og", **kw}
    return _db().add_trade(t)


def _trade_row(tid: int) -> dict:
    with _db().conn() as c:
        return dict(c.execute("SELECT * FROM trades WHERE id = ?", (tid,)).fetchone())


def _audit(action: str) -> list[dict]:
    return [a for a in _db().audit_tail(500) if a["action"] == action]


# ── saved views ──────────────────────────────────────────────────────────────
def test_views_are_saved_per_operator_and_replaced_by_name(client, owner, asha, ravi):
    r = client.post("/api/views", json={"page": "blotter", "name": "Losers  this month",
                                        "filters": {"result": "loss", "from": "2026-11-01", "tags": ["fomo"]}},
                    headers=asha)
    assert r.status_code == 200, r.text
    v = r.json()["view"]
    assert v["name"] == "Losers this month" and v["operator"].lower() == "asha"
    # Same name again: the filters are replaced, not a second view.
    client.post("/api/views", json={"page": "blotter", "name": "Losers this month", "filters": {"result": "loss"}},
                headers=asha)
    mine = client.get("/api/views?page=blotter", headers=asha).json()["views"]
    assert [(x["name"], x["filters"]) for x in mine] == [("Losers this month", {"result": "loss"})]
    # Ravi sees none of Asha's, and cannot remove hers (it reads as absent).
    assert client.get("/api/views", headers=ravi).json()["views"] == []
    assert client.delete(f"/api/views/{v['id']}", headers=ravi).status_code == 404
    # The owner sees their own by default, everyone's on request, and may remove any.
    assert client.get("/api/views", headers=owner).json()["views"] == []
    assert len(client.get("/api/views?scope=all", headers=owner).json()["views"]) == 1
    # An operator asking for everyone's still gets only their own.
    assert client.get("/api/views?scope=all", headers=ravi).json()["views"] == []
    assert client.delete(f"/api/views/{v['id']}", headers=owner).status_code == 200
    assert client.get("/api/views", headers=asha).json()["views"] == []
    assert _audit("view.save") and _audit("view.delete")


@pytest.mark.parametrize("body", [
    {"page": "controls", "name": "x", "filters": {}},
    {"page": "journal", "name": "x", "filters": {"Bad-Key": "1"}},
    {"page": "journal", "name": "x", "filters": {"q": "y" * 500}},
    {"page": "journal", "name": "x", "filters": {"types": [1, 2]}},
    {"page": "journal", "name": "x", "filters": {"nested": {"a": 1}}},
])
def test_a_bad_view_is_refused(client, asha, body):
    assert client.post("/api/views", json=body, headers=asha).status_code == 400


# ── trade notes, tags and review ─────────────────────────────────────────────
def test_a_review_is_audited_editable_by_its_author_and_the_owner_and_never_changes_the_trade(
        client, owner, asha, ravi):
    tid = _trade()
    before = _trade_row(tid)
    r = client.post(f"/api/trades/{tid}/review", headers=asha, json={
        "note": "Entered on the retest as planned.", "tags": ["Breakout", "breakout", "good entry"],
        "followed_plan": True, "exit_per_rules": False, "mistakes": ["early-exit"]})
    assert r.status_code == 200, r.text
    rv = r.json()["review"]
    assert rv["tags"] == ["breakout", "good-entry"] and rv["mistakes"] == ["early-exit"]
    assert rv["author"].lower() == "asha" and rv["version"] == 1
    assert rv["followed_plan"] is True and rv["exit_per_rules"] is False

    # Someone else's review: refused, and it says whose it is.
    r = client.post(f"/api/trades/{tid}/review", headers=ravi, json={"note": "mine now"})
    assert r.status_code == 403 and "asha" in r.json()["detail"].lower()
    got = client.get(f"/api/trades/{tid}/review", headers=ravi).json()
    assert got["can_edit"] is False and got["review"]["note"].startswith("Entered")

    # A stale version is refused rather than overwriting.
    r = client.post(f"/api/trades/{tid}/review", headers=owner, json={"note": "x", "version": 0})
    assert r.status_code == 409
    # The owner can edit anyone's; the author stays, who changed it is recorded.
    r = client.post(f"/api/trades/{tid}/review", headers=owner,
                   json={"note": "Exit was early: rule says trail.", "tags": ["breakout"], "version": 1})
    assert r.status_code == 200, r.text
    rv = r.json()["review"]
    assert rv["author"].lower() == "asha" and rv["version"] == 2
    from app.config import settings

    assert rv["updated_by"] == settings.operator
    hist = r.json()["history"]
    assert [h["version"] for h in hist] == [2, 1] and hist[1]["actor"].lower() == "asha"
    assert len(_audit("trade.review")) == 2

    # Annotations only: the trade's row is exactly what it was.
    assert _trade_row(tid) == before

    # The Blotter's list carries the review and the tags in use.
    lst = client.get("/api/trade-reviews", headers=ravi).json()
    assert lst["reviews"][str(tid)]["note"].startswith("Exit was early")
    assert lst["tags"] == [{"tag": "breakout", "n": 1}] and "early-exit" in lst["mistakes"]


def test_an_open_or_missing_trade_cannot_be_reviewed(client, asha):
    tid = _trade(closed=False)
    assert client.post(f"/api/trades/{tid}/review", headers=asha, json={"note": "x"}).status_code == 409
    assert client.post("/api/trades/99999/review", headers=asha, json={"note": "x"}).status_code == 404
    assert client.get(f"/api/trades/{tid}/review", headers=asha).json()["can_edit"] is False


@pytest.mark.parametrize("body", [
    {"tags": ["has space!"]},
    {"tags": [f"t{i}" for i in range(11)]},
    {"tags": ["x" * 30]},
    {"note": "n" * 2001},
])
def test_bad_review_input_is_refused(client, asha, body):
    tid = _trade()
    assert client.post(f"/api/trades/{tid}/review", headers=asha, json=body).status_code == 400


# ── the alert centre ─────────────────────────────────────────────────────────
def _event(ts: str, level: str, message: str, source: str = "program", algo: str = "og") -> int:
    db = _db()
    eid = db.add_event(level, message, source=source, algo_id=algo)
    with db.conn() as c:
        c.execute("UPDATE events SET ts = ? WHERE id = ?", (ts, eid))
    return eid


def _crash_loop(day: str):
    db = _db()
    for i in range(4):
        with db.conn() as c:
            c.execute("INSERT INTO engine_runs(started_ts, stopped_ts, pid, mode, trigger, algo_id, exit_code, reason) "
                      "VALUES(?,?,?,?,?,?,?,?)",
                      (f"{day}T09:0{i}:00", f"{day}T09:0{i}:30", 100 + i, "live", "manual", "og", 1, "exited"))


# What the desk's own loops write, at their own moment, whatever anyone asks for: the status, how far the alerts have
# read, the day's chores. Compared as well, a test failed whenever one of them came in between.
_BY_THE_LOOPS = ("feed:", "notify:", "upkeep:", "closecheck:latest")


def _kv_and_commands() -> tuple:
    """Settings, halts and commands."""
    with _db().conn() as c:
        kv = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM kv") if not r["key"].startswith(_BY_THE_LOOPS)}
        cmds = [tuple(r) for r in c.execute("SELECT * FROM commands")]
    return kv, cmds


def _today() -> str:
    from engine.clock import now_ist

    return now_ist().date().isoformat()


def test_the_alert_centre_lists_every_source_and_an_ack_records_who_and_changes_nothing_else(
        client, owner, asha, monkeypatch):
    from app import alert_centre, backups, close_check

    day = _today()
    _event(f"{day}T09:40:00", "critical", "exit order could not be placed for NIFTY24000CE")
    _event(f"{day}T09:41:00", "info", "heartbeat")      # not an alert
    _event(f"{day}T09:42:00", "warn", "machine: 6% of the disk is free", source="api", algo="system")
    _db().kv_set(close_check.key(day), {"day": day, "ran_at": f"{day}T15:35:10", "status": "problem", "findings": [
        {"level": "critical", "kind": "quantity", "text": "NIFTY24000CE: desk 75 qty, Angel 150"}]})
    _crash_loop(day)
    monkeypatch.setattr(backups, "alerts",
                        lambda db, now=None: [{"kind": "backup_stale", "level": "critical", "text": "old backup"}])
    alert_centre.clear_cache()
    got = client.get("/api/alerts", headers=asha).json()
    sources = {a["source"] for a in got["alerts"]}
    assert sources == {"journal", "reconciliation", "reliability", "upkeep"} < set(alert_centre.SOURCES), got
    journal = [a for a in got["alerts"] if a["source"] == "journal"]
    # Error and critical only; the upkeep's own daily copy is left to the upkeep source.
    assert len(journal) == 1 and "exit order" in journal[0]["title"] and journal[0]["level"] == "critical"
    assert got["counts"]["open"] == len(got["alerts"])

    kv0, cmds0 = _kv_and_commands()
    alert_centre.clear_cache()
    n0 = client.get("/api/alerts/count", headers=asha).json()["open"]
    r = client.post("/api/alerts/ack", headers=asha, json={"key": journal[0]["key"], "note": "checked at Angel"})
    assert r.status_code == 200, r.text
    assert r.json()["count"]["open"] == n0 - 1
    acked = client.get("/api/alerts?state=acked", headers=asha).json()["alerts"]
    assert len(acked) == 1 and acked[0]["ack"]["by"].lower() == "asha" and acked[0]["ack"]["note"] == "checked at Angel"
    # A note for people: no setting, command, halt or kill switch changed.
    assert _kv_and_commands() == (kv0, cmds0)
    assert _audit("alert.ack")

    # A failed order is never collapsed: a second one is a new alert of its own, open.
    _event(f"{day}T09:50:00", "critical", "exit order could not be placed for NIFTY24000CE")
    again = [a for a in client.get("/api/alerts", headers=asha).json()["alerts"] if a["source"] == "journal"]
    assert again[0]["ack"] is None and again[0]["key"] != journal[0]["key"]
    # Repeats that are collapsed (Angel timeouts) are one alert; a repeat after the ack opens it again.
    _event(f"{day}T10:00:00", "error", "Read timed out (read timeout=10)")
    group = next(a for a in client.get("/api/alerts", headers=asha).json()["alerts"] if "timed out" in a["title"])
    client.post("/api/alerts/ack", headers=asha, json={"key": group["key"]})
    _event(f"{day}T10:01:00", "error", "Read timed out (read timeout=10)")
    group2 = next(a for a in client.get("/api/alerts", headers=asha).json()["alerts"] if "timed out" in a["title"])
    assert group2["key"] == group["key"] and group2["ack"] is None and group2.get("reopened") is True
    assert group2["detail"].startswith("2 lines")

    # A crash loop acknowledged here comes off the banner too, as the banner's own button does.
    from app import reliability

    loop = next(a for a in got["alerts"] if a["kind"] == "crash_loop")
    assert client.post("/api/alerts/ack", headers=owner, json={"key": loop["key"]}).status_code == 200
    assert loop["key"].split(":", 1)[1] in reliability.acks(_db())

    assert client.post("/api/alerts/ack", headers=asha, json={"key": "journal:nope"}).status_code == 404


def test_an_ack_on_the_banner_shows_in_the_alert_centre_with_who(client, ravi):
    _crash_loop(_today())
    loop = next(a for a in client.get("/api/alerts", headers=ravi).json()["alerts"] if a["kind"] == "crash_loop")
    banner_key = loop["key"].split(":", 1)[1]
    assert client.post("/api/reliability/ack", headers=ravi, json={"key": banner_key}).status_code == 200
    acked = [a for a in client.get("/api/alerts?state=acked", headers=ravi).json()["alerts"] if a["key"] == loop["key"]]
    assert acked and acked[0]["ack"]["by"].lower() == "ravi"


def test_alert_filters(client, asha):
    day = _today()
    _event(f"{day}T10:00:00", "error", "Read timed out")
    _event(f"{day}T10:05:00", "critical", "position left open")
    got = client.get("/api/alerts?source=journal&level=critical", headers=asha).json()["alerts"]
    assert [a["title"] for a in got] == ["position left open"]
    assert client.get("/api/alerts?source=nope", headers=asha).status_code == 422


# ── pre-market checklist and week ahead ──────────────────────────────────────
def test_the_checklist_is_kept_per_day_with_who_ticked_and_past_days_are_the_record(client, asha):
    got = client.get("/api/premarket", headers=asha).json()
    assert [i["id"] for i in got["items"]] == ["vm_healthy", "program", "feed", "calendar", "expiry", "margin"]
    assert got["done"] == 0 and all(i["hint"] for i in got["items"])
    assert isinstance(got["trading_day"], bool)
    r = client.post("/api/premarket/tick", headers=asha, json={"item": "margin", "checked": True, "note": "noted"})
    assert r.status_code == 200, r.text
    m = next(i for i in r.json()["items"] if i["id"] == "margin")
    assert m["checked"] and m["by"].lower() == "asha" and m["note"] == "noted" and r.json()["done"] == 1
    assert client.post("/api/premarket/tick", headers=asha,
                       json={"day": "2020-01-01", "item": "margin", "checked": True}).status_code == 400
    assert client.post("/api/premarket/tick", headers=asha, json={"item": "start_algo", "checked": True}).status_code == 400
    assert _audit("premarket.tick")


def test_a_tick_after_the_open_is_kept_and_marked_late(tmp_db):
    from datetime import timezone

    from app import premarket

    now = datetime(2026, 12, 1, 8, 30)
    premarket.tick(tmp_db, "2026-12-01", "feed", True, "asha", now=now)
    premarket.tick(tmp_db, "2026-12-01", "margin", True, "asha", now=now)

    def at_ist(hh, mm):   # an IST wall-clock time on 1 Dec as the epoch the row stores
        return datetime(2026, 12, 1, hh, mm, tzinfo=timezone.utc).timestamp() - 5.5 * 3600

    with tmp_db.conn() as c:
        c.execute("UPDATE premarket_checks SET ts = ? WHERE item = 'feed'", (at_ist(9, 0),))
        c.execute("UPDATE premarket_checks SET ts = ? WHERE item = 'margin'", (at_ist(10, 5),))
    out = premarket.checklist(tmp_db, "2026-12-01", now=datetime(2026, 12, 1, 10, 30))
    assert out["trading_day"] is True
    tmp_db.add_holiday("2026-12-25", "Christmas")
    assert premarket.checklist(tmp_db, "2026-12-25", now=datetime(2026, 12, 1, 10, 30))["trading_day"] is False
    assert premarket.checklist(tmp_db, "2026-12-05", now=datetime(2026, 12, 1, 10, 30))["trading_day"] is False
    items = {i["id"]: i for i in out["items"]}
    assert items["feed"]["checked"] and items["feed"]["late"] is False
    assert items["margin"]["checked"] and items["margin"]["late"] is True
    assert out["before_open"] is False and out["done"] == 2


def test_the_week_ahead_shows_holidays_special_sessions_expiries_and_notes(client, asha):
    from app import special_sessions

    db = _db()
    db.add_holiday("2026-12-25", "Christmas")
    special_sessions.put(db, "2026-12-27", "18:00", "19:00", "Test session")
    r = client.get("/api/planner/week?start=2026-12-21", headers=asha).json()
    days = {d["day"]: d for d in r["days"]}
    assert len(r["days"]) == 7
    assert days["2026-12-25"]["holiday"] == "Christmas" and days["2026-12-25"]["trading"] is False
    assert days["2026-12-27"]["special"]["label"] == "Test session" and days["2026-12-27"]["trading"] is True
    assert days["2026-12-26"]["weekend"] and not days["2026-12-26"]["trading"]
    # Weekly expiry: Tuesday 22 Dec.
    assert days["2026-12-22"]["expiry"] is True and days["2026-12-23"]["expiry"] is False
    today = _today()
    assert client.post("/api/planner/notes", headers=asha, json={"day": today, "note": "RBI policy 10:00"}).status_code == 200
    wk = client.get(f"/api/planner/week?start={today}", headers=asha).json()
    assert wk["days"][0]["note"]["text"] == "RBI policy 10:00" and wk["days"][0]["note"]["by"].lower() == "asha"
    assert client.post("/api/planner/notes", headers=asha, json={"day": "2020-01-01", "note": "x"}).status_code == 400


def test_holiday_expiry_moves_back_a_day(tmp_db):
    from app import premarket

    tmp_db.add_holiday("2026-12-22", "Test holiday")
    wk = premarket.week(tmp_db, "2026-12-21", now=datetime(2026, 12, 20, 8, 0))
    days = {d["day"]: d for d in wk["days"]}
    assert days["2026-12-21"]["expiry"] is True and days["2026-12-22"]["expiry"] is False


TOOLS = ("app/premarket.py", "app/alert_centre.py", "app/trade_reviews.py", "app/saved_views.py",
         "app/routers/desk_tools.py")
FORBIDDEN = ("app.fleet", "app.supervisor", "app.scheduler", "app.programs", "app.program_control",
             "app.exit_settings", "app.tuning", "engine.runner", "engine.broker", "engine.strategy")


@pytest.mark.parametrize("path", TOOLS)
def test_the_tools_cannot_reach_trading(path):
    """Read-only with respect to trading: none of these modules imports process control, the
    control file, risk settings or the broker, so none of them can start, stop or configure a program."""
    tree = ast.parse((Path(__file__).resolve().parent.parent / path).read_text())
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
            names |= {f"{node.module}.{a.name}" for a in node.names}
    bad = sorted(n for n in names if any(n == f or n.startswith(f + ".") for f in FORBIDDEN))
    assert bad == [], bad
    src = (Path(__file__).resolve().parent.parent / path).read_text()
    for word in ("ctx().fleet", "ctx().sup", "ctx().sched", ".fleet.", "UPDATE trades", "DELETE FROM trades",
                 "INSERT INTO trades", "INSERT INTO commands"):
        assert word not in src, word


def test_a_reminded_critical_alert_shows_in_the_alert_centre_and_an_ack_there_stops_its_reminders(client, asha):
    from app import escalation

    db = _db()
    alert_id = escalation.record("security", "critical", "Encryption key problem", "made-up text", db=db)
    assert alert_id in [a["id"] for a in escalation.open_alerts(db)]
    got = client.get("/api/alerts?source=reminders", headers=asha).json()["alerts"]
    mine = [a for a in got if a["key"] == f"reminder:{alert_id}"]
    assert mine and "escalation_id" not in mine[0]
    r = client.post("/api/alerts/ack", headers=asha, json={"key": f"reminder:{alert_id}", "note": "seen"})
    assert r.status_code == 200, r.text
    assert alert_id not in [a["id"] for a in escalation.open_alerts(db)]
    keys = [a["key"] for a in client.get("/api/alerts?source=reminders", headers=asha).json()["alerts"]]
    assert f"reminder:{alert_id}" not in keys


def test_acknowledging_a_crash_loop_in_the_alert_centre_stops_its_reminders(client, asha):
    from app import escalation

    db = _db()
    _crash_loop(_today())
    alert_id = escalation.record("crash_loop", "critical", "check exited 3 times", "made-up text", db=db)
    loop = next(a for a in client.get("/api/alerts", headers=asha).json()["alerts"] if a["kind"] == "crash_loop")
    assert client.post("/api/alerts/ack", headers=asha, json={"key": loop["key"]}).status_code == 200
    assert alert_id not in [a["id"] for a in escalation.open_alerts(db)]
