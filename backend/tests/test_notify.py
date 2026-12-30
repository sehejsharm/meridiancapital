"""Alerts reach the operator's phone: entries, exits, kill switches, crashes, automation, holidays.

Each line below is the program's or the desk's own wording.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from app import notify, reliability
from shared.nse_holidays import NSE_HOLIDAYS


@pytest.mark.parametrize("message,source,kind", [
    ("[12:14:03] ENTER BUY CE 24500 (ITM) x1 lot (65 qty, lot 65) @ 150.00", "program", "entry"),
    ("[13:16:40] EXIT TRAIL  CE 24500 x65  150.00->210.96  P&L Rs 3962.250", "program", "exit"),
    ("[14:43:05] EXIT SL@EXCH  CE 22700 x65  202.70->111.45  P&L Rs -5931.250", "program", "stop_hit"),
    ("[11:20:12] EXIT STOP  PE 24100 x65  180.00->99.00  P&L Rs -5352.000", "program", "stop_hit"),
    ("[15:10:00] EXIT EOD  PE 24100 x65  180.00->199.00  P&L Rs 1180.000", "program", "exit"),
    ("[11:02:00] DAILY KILL — realised -Rs 12,400 today. Done for the day.", "program", "kill_daily"),
    ("[11:02:00] WEEKLY KILL — realised -Rs 25,100 this week. Done for the week.", "program", "kill_weekly"),
    ("[11:02:00] 4 losses in a row — pausing new entries for the day.", "program", "kill_streak"),
    ("[11:02:00] MAX DRAWDOWN -45.2% breached. Halting all new entries.", "program", "kill_drawdown"),
    ("[11:02:00] PROFIT LOCK — up Rs 20,300 today. Banking it, done for the day.", "program", "profit_lock"),
    ("[15:10:02] EXIT COULD NOT BE PLACED for NIFTY... : timeout. Square it off in the Angel app.", "program", "exit_failed"),
    ("[11:04:11] NO PRICE from Angel for NIFTY... for 54s — the bot cannot check its own exits meanwhile. NO STOP IS "
     "RESTING AT ANGEL: watch it in the Angel app.", "program", "no_price"),
    ("[11:04:55] the price of NIFTY... is readable again: 112.75", "program", "price_back"),
    ("[11:02:06] ANGEL LOGIN LOST and logging in again failed (timeout) — trying again in 31s.", "program", "login_lost"),
    ("[11:02:06] CANNOT LOG IN TO ANGEL with a trade open (timeout) — trying again in 31s", "program", "login_lost"),
    ("[11:02:37] logged in to Angel again", "program", "login_back"),
    ("[11:05:00] ANGEL HAS REFUSED THE STOP 5 TIMES. NO STOP IS RESTING AT ANGEL for NIFTY...", "program", "unprotected"),
    ("[11:03:23] SERVER STOPPING with NIFTY... open — left as it is under Angel's own stop at 131.50", "program",
     "unprotected"),
    ("[11:00:24] ENTRY UNVERIFIED for NIFTY...: timeout. Angel has not said whether the BUY went through", "program",
     "holding"),
    ("[11:09:00] ANGEL STILL SHOWS 65 of NIFTY... held after the exit — selling the rest", "program", "holding"),
    ("[11:09:00] ANGEL SHOWS NIFTY... SHORT -130. BUY IT BACK IN THE ANGEL APP NOW.", "program", "holding"),
    ("[11:00:08] UNTRACKED NIFTY OPTION at Angel: NIFTY... qty 65 — the bot does NOT manage it", "program", "untracked"),
    ("[15:10:40] STOP EXIT FAILED for NIFTY...: Angel has not confirmed a sale in 55s", "program", "exit_failed"),
    ("[09:05:00] THE STATE FILE COULD NOT BE READ, nor the copy saved with it", "program", "state_file"),
    (" IP MISMATCH — orders will be rejected by Angel (AG7002)", "program", "ip_changed"),
    ("engine stopped (pid 4242, exit 1): process exited — last output: KeyError", "supervisor", "crash"),
    ("auto start/stop DISARMED by sehej", "api", "automation"),
])
def test_the_moments_worth_an_alert_are_recognised(message, source, kind):
    assert notify.classify({"message": message, "source": source})[0] == kind


@pytest.mark.parametrize("message,source", [
    ("[13:16:40] EXIT ORDER FAILED (timeout) — retry 1", "program"),          # a retry, not an exit
    ("engine stopped (pid 4242, exit 0): process exited", "supervisor"),      # a clean stop
    ("engine stopped (pid 4242, exit -2): stopped on request (operator stop); process exited", "supervisor"),
    ("ENTER BUY CE 24500", "api"),                                             # the desk cannot fake a trade
    ("auto start/stop ARMED by sehej", "program"),                             # nor a program the desk's switch
    ("[09:06:41]   daily kill : stop the day at Rs 12,000 realised loss", "program"),  # the startup block
])
def test_ordinary_lines_are_not_alerts(message, source):
    assert notify.classify({"message": message, "source": source}) is None


class Outbox:
    def __init__(self):
        self.sent = []

    def __call__(self, title, text, kind="info", level="info"):
        self.sent.append((title, kind, level, text))
        return {"test": True}


def test_each_alert_goes_out_once(tmp_db, monkeypatch):
    monkeypatch.setattr(reliability, "_now", lambda: datetime(2026, 11, 6, 9, 0))
    reliability.clear_cache()
    tmp_db.upsert_algo("og", "ganesh_kavach_og_real (3)")
    out = Outbox()
    n = notify.Notifier(tmp_db, sender=out)
    n.tick()                                  # takes the cursor at the head: no backlog
    tmp_db.add_event("info", "[12:14:03] ENTER BUY CE 24500 (ITM) x1 lot", source="program", algo_id="og")
    tmp_db.add_event("info", "[12:20:00] waiting for the stop", source="program", algo_id="og")
    tmp_db.add_event("ok", "[13:16:40] EXIT TRAIL  CE 24500 x65  150.00->210.96", source="program", algo_id="og")
    assert n.tick() == 2
    assert [(t, k) for t, k, _, _ in out.sent] == [("Trade entered", "entry"), ("Trade exited", "exit")]
    assert "ganesh_kavach_og_real (3)" in out.sent[0][3]
    assert n.tick() == 0, "nothing twice"


def test_a_message_says_when_the_trade_is_on_paper(tmp_db, monkeypatch):
    """"Trade exited ... +Rs 1,24,665" read like money made, for a program that only practises."""
    monkeypatch.setattr(reliability, "_now", lambda: datetime(2026, 11, 6, 9, 0))
    reliability.clear_cache()
    for algo_id, mode in (("real", "live"), ("practice", "paper")):
        tmp_db.upsert_algo(algo_id, algo_id.title())
        tmp_db.start_run(100, mode, "check", algo_id=algo_id)
    out = Outbox()
    n = notify.Notifier(tmp_db, sender=out)
    n.tick()
    for algo_id in ("real", "practice"):
        tmp_db.add_event("ok", "[13:16:40] EXIT TRAIL  CE 24500 x65  150.00->210.96", source="program", algo_id=algo_id)
    assert n.tick() == 2
    assert [text.split(" · ")[0] for *_, text in out.sent] == ["Real", "Practice (paper)"]


def _say(db, *lines, algo_id="og"):
    for line in lines:
        db.add_event("info", line, source="program", algo_id=algo_id)


def test_a_trouble_that_lasts_is_said_once_and_its_end_once(tmp_db, monkeypatch):
    """The program repeats "NO PRICE" every minute; the phone must not."""
    monkeypatch.setattr(reliability, "_now", lambda: datetime(2026, 11, 6, 9, 0))
    reliability.clear_cache()
    out = Outbox()
    n = notify.Notifier(tmp_db, sender=out)
    n.tick()
    _say(tmp_db, "[11:04:11] NO PRICE from Angel for NIFTY17NOV2625500CE for 54s — the bot cannot check its own exits",
         "[11:05:11] NO PRICE from Angel for NIFTY17NOV2625500CE for 114s — the bot cannot check its own exits",
         "[11:05:12] UNTRACKED NIFTY OPTION at Angel: NIFTY17NOV2625500PE qty 65 — the bot does NOT manage it")
    assert n.tick() == 2 and [k for _, k, _, _ in out.sent] == ["no_price", "untracked"]
    _say(tmp_db, "[11:06:00] the price of NIFTY17NOV2625500CE is readable again: 112.75")
    assert n.tick() == 1 and out.sent[-1][1] == "price_back"
    _say(tmp_db, "[12:00:00] NO PRICE from Angel for NIFTY17NOV2625500CE for 35s — the bot cannot check its own exits")
    assert n.tick() == 1, "a new outage after the first one ended is a new alert"


def test_an_ordinary_re_login_is_not_announced(tmp_db, monkeypatch):
    """Angel ends the login once a day; being back a second later is news only if its loss was."""
    monkeypatch.setattr(reliability, "_now", lambda: datetime(2026, 11, 6, 9, 0))
    reliability.clear_cache()
    n = notify.Notifier(tmp_db, sender=Outbox())
    n.tick()
    _say(tmp_db, "[11:02:06] Angel ended this login — logging in again", "[11:02:07] logged in to Angel again")
    assert n.tick() == 0


def test_the_end_of_a_trouble_closes_its_reminders(tmp_db):
    from app import escalation

    text = "Ganesh Kavach · 11:04:11 IST\n[11:04:11] NO PRICE from Angel for X for 54s"
    escalation.record("no_price", "critical", "NO PRICE", text, db=tmp_db)
    escalation.record("no_price", "critical", "NO PRICE", text.replace("Ganesh Kavach", "Trishul"), db=tmp_db)
    escalation.record("price_back", "info", "Price back", "Ganesh Kavach · 12:31:00 IST\nreadable again", db=tmp_db)
    assert [a["text"].split(" · ")[0] for a in escalation.open_alerts(tmp_db)] == ["Trishul"]
    escalation.record("price_back", "info", "Price back", "Trishul (paper) · 12:32:00 IST\nreadable again", db=tmp_db)
    assert escalation.open_alerts(tmp_db) == []


def test_with_no_channel_nothing_is_sent_and_no_backlog_builds(tmp_db, monkeypatch):
    for k in ("MERIDIAN_TELEGRAM_BOT_TOKEN", "MERIDIAN_TELEGRAM_CHAT_ID", "MERIDIAN_ALERT_WEBHOOK"):
        monkeypatch.delenv(k, raising=False)
    tmp_db.add_event("info", "[12:14:03] ENTER BUY CE 24500", source="program", algo_id="og")
    n = notify.Notifier(tmp_db)                # the real sender, unconfigured
    assert n.tick() == 0
    assert tmp_db.kv_get(notify.CURSOR_KEY, None) == max(e["id"] for e in tmp_db.events(limit=1))
    assert notify.test_message(tmp_db)["ok"] is False


def test_a_crash_loop_is_alerted_once(tmp_db, monkeypatch):
    monkeypatch.setattr(reliability, "_now", lambda: datetime(2026, 10, 21, 10, 0))
    reliability.clear_cache()
    for i in range(4):
        rid = tmp_db.start_run(1, "live", "scheduler", algo_id="og")
        with tmp_db.conn() as c:
            c.execute("UPDATE engine_runs SET started_ts=?, stopped_ts=?, exit_code=1, reason='process exited' "
                      "WHERE id=?", (f"2026-10-21T09:0{i}:00", f"2026-10-21T09:0{i}:30", rid))
    out = Outbox()
    n = notify.Notifier(tmp_db, sender=out)
    n.tick()
    n.tick()
    loops = [x for x in out.sent if x[1] == "crash_loop"]
    assert len(loops) == 1 and loops[0][2] == "critical" and "real money" in loops[0][3]


def test_the_holiday_ahead_is_announced_the_evening_before(tmp_db, monkeypatch):
    monkeypatch.setattr(notify, "now_ist", lambda: datetime(2026, 11, 9, 15, 30))
    monkeypatch.setattr(reliability, "_now", lambda: datetime(2026, 11, 9, 15, 30))
    reliability.clear_cache()
    for day, label in NSE_HOLIDAYS.items():
        tmp_db.add_holiday(day, label)
    tmp_db.add_holiday("2026-11-10", "Guru Nanak Jayanti")
    out = Outbox()
    n = notify.Notifier(tmp_db, sender=out)
    n.tick()
    n.tick()
    assert [x[1] for x in out.sent] == ["holiday"]
    assert "2026-11-10" in out.sent[0][3]


def test_secrets_never_leave_in_a_report(monkeypatch):
    monkeypatch.setenv("MERIDIAN_TELEGRAM_BOT_TOKEN", "123:secret")
    monkeypatch.setenv("MERIDIAN_TELEGRAM_CHAT_ID", "42")
    assert notify.channels() == {"telegram": True, "webhook": False}


class _Sup:
    def __init__(self, running=True, mode="live", started=0.0):
        from types import SimpleNamespace
        self.state = SimpleNamespace(running=running, mode=mode, started_ts=started)


class _Fleet:
    def __init__(self, sups):
        self.sups = sups

    def all(self):
        return self.sups


def test_a_program_that_goes_quiet_in_market_hours_is_reported_once_and_again_when_it_is_back(tmp_path):
    import time

    from shared.db import Database, snapshot_key

    db = Database(tmp_path / "n.db")
    got = []
    sup = _Sup(started=time.time() - 600)
    n = notify.Notifier(db, sender=lambda *a: got.append(a), fleet=_Fleet({"gk": sup}))
    now = datetime(2026, 11, 17, 11, 0, 0)                      # a Tuesday, market open
    db.kv_set(snapshot_key("gk"), {"ts": "2026-11-17T10:59:50"})
    assert n._no_data({"gk": "Ganesh"}, now) == 0               # 10 s old: fine
    db.kv_set(snapshot_key("gk"), {"ts": "2026-11-17T10:59:20"})
    assert n._no_data({"gk": "Ganesh"}, now) == 1               # 40 s old: one alert
    assert got[-1][0] == "NO DATA from the program" and got[-1][3] == "critical" and "40 s" in got[-1][1]
    assert n._no_data({"gk": "Ganesh"}, now) == 0               # not repeated while it stays quiet
    db.kv_set(snapshot_key("gk"), {"ts": "2026-11-17T10:59:58"})
    assert n._no_data({"gk": "Ganesh"}, now) == 1 and got[-1][0] == "Data back"
    db.kv_set(snapshot_key("gk"), {"ts": "2026-11-17T10:00:00"})
    assert n._no_data({"gk": "Ganesh"}, datetime(2026, 11, 17, 16, 0)) == 0          # after the close: nothing
    assert n._no_data({"gk": "Ganesh"}, datetime(2026, 11, 15, 11, 0)) == 0          # Sunday: nothing
    fresh = notify.Notifier(db, sender=lambda *a: got.append(a), fleet=_Fleet({"gk": _Sup(started=time.time() - 30)}))
    assert fresh._no_data({"gk": "Ganesh"}, now) == 0           # just started: still logging in
    stopped = notify.Notifier(db, sender=lambda *a: got.append(a), fleet=_Fleet({"gk": _Sup(running=False)}))
    assert stopped._no_data({"gk": "Ganesh"}, now) == 0
