"""Critical alerts stay open until acknowledged: reminders, escalation to a second channel, stop on ack."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app import escalation, notify
from tests.test_api import auth, client  # noqa: F401  (the API fixtures)

T0 = datetime(2026, 11, 20, 10, 0, 0)


class Outbox:
    def __init__(self):
        self.sent: list[tuple] = []

    def __call__(self, title, text, kind="info", level="info"):
        self.sent.append((title, text, kind, level))
        return {"webhook": True}


@pytest.fixture(autouse=True)
def _policy(monkeypatch):
    for k in ("MERIDIAN_ALERT_RENOTIFY_MIN", "MERIDIAN_ALERT_ESCALATE_AFTER", "MERIDIAN_ALERT_MAX_RENOTIFY",
              "MERIDIAN_ALERT_EXPIRE_HOURS", "MERIDIAN_ESCALATION_TELEGRAM_CHAT_ID", "MERIDIAN_ALERT_ESCALATION_WEBHOOK",
              "MERIDIAN_TELEGRAM_BOT_TOKEN", "MERIDIAN_TELEGRAM_CHAT_ID", "MERIDIAN_ALERT_WEBHOOK"):
        monkeypatch.delenv(k, raising=False)
    yield
    escalation.attach(None)


def test_the_default_policy_reminds_every_15_minutes_and_escalates_at_the_second_reminder():
    pol = escalation.policy()
    assert (pol["renotify_min"], pol["escalate_after"], pol["max_renotify"], pol["expire_hours"]) == (15, 2, 8, 12)
    assert pol["second_channel"] == {"telegram": False, "webhook": False}


def test_only_critical_alerts_are_kept_open(tmp_db):
    assert escalation.record("entry", "info", "Trade entered", "x", db=tmp_db, now=T0) is None
    assert escalation.record("kill_streak", "warn", "Losing-streak halt", "x", db=tmp_db, now=T0) is None
    assert escalation.record("test", "critical", "Test alert", "x", db=tmp_db, now=T0) is None
    aid = escalation.record("kill_daily", "critical", "Daily kill switch", "og · DAILY KILL", db=tmp_db, now=T0)
    assert aid and aid.startswith("al-")
    assert [a["id"] for a in escalation.open_alerts(tmp_db)] == [aid]


def test_an_unacknowledged_alert_is_repeated_then_escalated_then_stops_on_ack(tmp_db, monkeypatch):
    monkeypatch.setenv("MERIDIAN_ALERT_ESCALATION_WEBHOOK", "https://second.example/hook")
    primary, second = Outbox(), Outbox()
    aid = escalation.record("exit_failed", "critical", "EXIT FAILED", "og · EXIT COULD NOT BE PLACED", db=tmp_db, now=T0)

    assert escalation.tick(tmp_db, primary, second, now=T0 + timedelta(minutes=14)) == []
    acts = escalation.tick(tmp_db, primary, second, now=T0 + timedelta(minutes=15))
    assert [a["action"] for a in acts] == ["renotify"]
    assert primary.sent[-1][0] == "REMINDER 1: EXIT FAILED" and second.sent == []
    assert escalation.tick(tmp_db, primary, second, now=T0 + timedelta(minutes=20)) == []   # not twice

    acts = escalation.tick(tmp_db, primary, second, now=T0 + timedelta(minutes=30))
    assert [a["action"] for a in acts] == ["escalate"]
    assert primary.sent[-1][0] == "ESCALATED: EXIT FAILED" and second.sent[-1][0] == "ESCALATED: EXIT FAILED"
    assert "Not acknowledged for 30 min" in second.sent[-1][1] and second.sent[-1][3] == "critical"

    escalation.tick(tmp_db, primary, second, now=T0 + timedelta(minutes=45))
    assert len(second.sent) == 2                   # after escalation every reminder goes to both

    assert escalation.acknowledge(tmp_db, aid, "owner", now=T0 + timedelta(minutes=50)) == [aid]
    before = (len(primary.sent), len(second.sent))
    assert escalation.tick(tmp_db, primary, second, now=T0 + timedelta(hours=2)) == []
    assert (len(primary.sent), len(second.sent)) == before
    closed = escalation.alerts(tmp_db)[0]
    assert closed["state"] == "acknowledged" and closed["acked_by"] == "owner" and closed["escalated"] is True


def test_escalation_without_a_second_channel_says_so_on_the_primary(tmp_db):
    primary, second = Outbox(), Outbox()
    escalation.record("crash", "critical", "Engine crashed", "og · engine stopped", db=tmp_db, now=T0)
    escalation.tick(tmp_db, primary, second, now=T0 + timedelta(minutes=15))
    escalation.tick(tmp_db, primary, second, now=T0 + timedelta(minutes=30))
    assert second.sent == []
    assert "no second channel is configured" in primary.sent[-1][1]


def test_reminders_stop_at_the_cap_and_old_alerts_expire(tmp_db, monkeypatch):
    monkeypatch.setenv("MERIDIAN_ALERT_MAX_RENOTIFY", "2")
    primary = Outbox()
    escalation.record("crash", "critical", "Engine crashed", "x", db=tmp_db, now=T0)
    for minutes in (15, 30, 45, 60, 120):
        escalation.tick(tmp_db, primary, None, now=T0 + timedelta(minutes=minutes))
    assert len(primary.sent) == 2
    acts = escalation.tick(tmp_db, primary, None, now=T0 + timedelta(hours=12))
    assert acts == [{"id": escalation.alerts(tmp_db)[0]["id"], "action": "expire"}]
    assert escalation.open_alerts(tmp_db) == []


def test_renotify_zero_turns_reminders_off_but_keeps_the_alert_open(tmp_db, monkeypatch):
    monkeypatch.setenv("MERIDIAN_ALERT_RENOTIFY_MIN", "0")
    primary = Outbox()
    escalation.record("crash", "critical", "Engine crashed", "x", db=tmp_db, now=T0)
    escalation.tick(tmp_db, primary, None, now=T0 + timedelta(hours=3))
    assert primary.sent == [] and len(escalation.open_alerts(tmp_db)) == 1


def test_data_back_resolves_the_no_data_alert_for_that_program_only(tmp_db):
    escalation.record("no_data", "critical", "NO DATA", "Kavach (real money): no status for 40 s.", db=tmp_db, now=T0)
    escalation.record("no_data", "critical", "NO DATA", "Other (real money): no status for 40 s.", db=tmp_db, now=T0)
    escalation.record("data_back", "info", "Data back", "Kavach is writing its status again.", db=tmp_db, now=T0)
    still = escalation.open_alerts(tmp_db)
    assert len(still) == 1 and still[0]["text"].startswith("Other")
    assert escalation.alerts(tmp_db, 5)[-1]["state"] == "resolved"


def test_a_crash_loop_banner_ack_stops_the_crash_loop_reminders(tmp_db):
    escalation.record("crash_loop", "critical", "CRASH LOOP", "og exited abnormally 3 times", db=tmp_db, now=T0)
    escalation.record("kill_daily", "critical", "Daily kill switch", "x", db=tmp_db, now=T0)
    acked = escalation.acknowledge(tmp_db, "og|2026-11-20T09:05:00", "owner")
    assert len(acked) == 1
    assert [a["kind"] for a in escalation.open_alerts(tmp_db)] == ["kill_daily"]


def test_send_records_critical_alerts_once_attached(tmp_db):
    notify.send("Daily kill switch", "og · DAILY KILL", "kill_daily", "critical")   # not attached: nothing kept
    assert escalation.open_alerts(tmp_db) == []
    escalation.attach(tmp_db)
    notify.send("Daily kill switch", "og · DAILY KILL", "kill_daily", "critical")
    notify.send("Trade entered", "og · ENTER", "entry", "info")
    assert [a["kind"] for a in escalation.open_alerts(tmp_db)] == ["kill_daily"]


def test_the_state_shows_the_next_reminder(tmp_db):
    escalation.record("crash", "critical", "Engine crashed", "x", db=tmp_db, now=T0)
    st = escalation.state(tmp_db)
    assert st["open"][0]["next_reminder_ts"] == "2026-11-20T10:15:00" and st["recent"] == []
    assert "MERIDIAN" not in str(st["policy"])          # no setting value, let alone a secret


# ── through the API ──────────────────────────────────────────────────────────

def test_the_api_lists_open_alerts_and_acknowledges_one(client, auth):  # noqa: F811
    from app.deps import ctx

    aid = escalation.record("kill_daily", "critical", "Daily kill switch", "og · DAILY KILL", db=ctx().db)
    body = client.get("/api/reliability/alerts", headers=auth).json()
    # (The test machine's own disk may raise a real "Server needs attention" beside it.)
    assert aid in [a["id"] for a in body["escalation"]["open"]]
    assert body["escalation"]["policy"]["renotify_min"] == 15
    rep = client.get("/api/reliability?days=7", headers=auth).json()
    assert aid in [a["id"] for a in rep["escalation"]["open"]]

    r = client.post("/api/reliability/ack", json={"key": aid}, headers=auth)
    assert r.status_code == 200 and r.json()["acknowledged"] == [aid]
    assert aid not in [a["id"] for a in r.json()["escalation"]["open"]]
    with ctx().db.conn() as c:
        row = c.execute("SELECT action, detail FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
    assert (row[0], row[1]) == ("reliability.ack", aid)


def test_acknowledging_needs_a_session(client):  # noqa: F811
    assert client.post("/api/reliability/ack", json={"key": "all"}).status_code == 401
