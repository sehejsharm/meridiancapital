"""The risk register's early signs of trouble, read by the desk, and the program judged by its own trades (S12).

Before, both were left to memory: the register names what would show first for each way of losing the account, and no
screen showed it; and "Live against the backtest" counted trades a person had closed, about which a backtest says
nothing. On a record where hand-closed winners cover the program's own losses, it read "inside the band".
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

from app import close_check, early_signs, metrics_core, quarterly, trade_watch, upkeep
from shared.db import snapshot_key
from tests.test_desk import auth, client  # noqa: F401 - the API fixtures

ALGO, NOW = "og", datetime(2026, 12, 22, 16, 0)          # a trading Tuesday, after the close


def vix(*closes):
    """Yahoo's answer, the last close on 22 Dec 2026."""
    first = datetime(2026, 12, 22, 9, 15) - timedelta(days=len(closes) - 1)
    stamps = [int((first + timedelta(days=i) - datetime(1970, 1, 1)).total_seconds()) - 19_800 for i in range(len(closes))]
    return lambda url: json.dumps({"chart": {"result": [{"timestamp": stamps, "indicators": {"quote": [{"close": list(closes)}]}}]}}).encode()


def trades(db, *nets, reason="TRAIL", start=date(2026, 9, 1), algo=ALGO, mode="live"):
    for i, net in enumerate(nets):
        day = (start + timedelta(days=i)).isoformat()
        db.add_trade({"entry_ts": f"{day}T10:30:00", "exit_ts": f"{day}T13:00:00", "session_date": day, "mode": mode, "side": "CE",
                      "strike": 25500, "expiry": "2026-12-29", "tsym": "NIFTY29DEC2625500CE", "lots": 1, "qty": 65,
                      "entry_prem": 150.0, "exit_prem": 151.0, "gross": net + 70, "charges": 70.0, "net": net, "reason": reason,
                      "algo_id": algo})


def line(db, day, message, *, level="error", source="program", algo=ALGO):
    i = db.add_event(level, message, source=source, algo_id=algo)
    with db.conn() as c:
        c.execute("UPDATE events SET ts = ? WHERE id = ?", (f"{day}T11:00:00", i))


def ran(db, day, start="09:05:00", stop="15:25:00", code=0, reason="stopped on request (scheduler); process exited"):
    i = db.start_run(4242, "live", "scheduler", algo_id=ALGO)
    with db.conn() as c:
        c.execute("UPDATE engine_runs SET started_ts=?, stopped_ts=?, exit_code=?, reason=? WHERE id=?",
                  (f"{day}T{start}", f"{day}T{stop}", code, reason, i))


def test_a_mismatch_a_program_prints_is_filed_where_the_sign_looks():
    """The sign reads warnings and worse only."""
    from app.program_output import classify
    assert classify("MISMATCH: Angel shows 260, this program holds 130") in ("warn", "error", "critical")


def sign(db, key, now=NOW, fetch=None):
    return next(s for s in early_signs.report(db, now, fetch or vix(15.2, 14.8))["signs"] if s["id"] == key)


# ── who closed a trade ───────────────────────────────────────────────────────
def test_only_the_programs_own_exits_count_as_its_own():
    own = ("STOP", "TRAIL", "EOD", "SL@EXCH", "TP@EXCH", "FAILED_BRK", "", None)
    assert all(metrics_core.closed_by_program({"reason": r}) for r in own)
    assert not any(metrics_core.closed_by_program({"reason": r}) for r in ("MANUAL", "STOPPED", "OUTSIDE", " manual "))


def test_a_trade_closed_by_hand_is_not_held_against_the_backtest(client, auth):  # noqa: F811
    """Ten losers of the program's, and three winners a person closed: together inside the band, alone below it."""
    from app.deps import ctx
    db = ctx().db
    trades(db, *[-1500.0] * 10)
    trades(db, 6000.0, 6000.0, 6000.0, reason="MANUAL", start=date(2026, 10, 1))
    client.post("/api/research/expectation", headers=auth, json={"mean": 300, "sd": 2000, "since": "2026-09-01"})
    view = client.get("/api/research/expectation", headers=auth).json()
    assert len(view["trades"]) == 10 and sum(t["net"] for t in view["trades"]) == -15_000
    assert view["by_hand"] == {"trades": 3, "net": 18_000.0}
    b = quarterly.band(db, quarterly.period_trades(db, "2026-09-01", "2026-12-31"))
    # 10 trades: expected 3,000, luck +-2 x 2,000 x sqrt(10) = +-12,649, so the band ends at -9,649.
    assert (b["trades"], b["by_hand"], b["actual"], round(b["low"])) == (10, 3, -15_000, -9_649)
    assert b["verdict"] == "BELOW the band"
    text = quarterly.study_text(db, "2026-09-01", "2026-12-31")
    assert "10 trade(s) closed by the program; 3 closed by hand left out" in text


# ── each sign ────────────────────────────────────────────────────────────────
def test_the_average_trade_is_judged_from_sixty_of_the_programs_own(tmp_db):
    assert sign(tmp_db, "edge")["state"] == "early"
    trades(tmp_db, *[-100.0] * 59)
    trades(tmp_db, *[9000.0] * 5, reason="MANUAL", start=date(2026, 11, 15))
    s = sign(tmp_db, "edge")
    assert s["state"] == "early" and s["now"] == "59 trades, −₹100 each on average: 60 are needed"
    trades(tmp_db, -100.0, start=date(2026, 12, 1))
    assert sign(tmp_db, "edge")["state"] == "on"
    trades(tmp_db, 7000.0, start=date(2026, 12, 2))
    assert sign(tmp_db, "edge")["state"] == "clear"


def test_the_average_counts_from_the_date_on_record(tmp_db):
    trades(tmp_db, *[-100.0] * 60)
    trades(tmp_db, 500.0, 700.0, start=date(2026, 12, 1))
    tmp_db.kv_set("research:expectation", {"mean": 290, "sd": 3000, "since": "2026-12-01"})
    s = sign(tmp_db, "edge")
    assert s["state"] == "early" and s["now"].startswith("2 trades since 1 Dec, +₹600 each")


@pytest.mark.parametrize(("close", "state"), [(12.0, "on"), (11.4, "on"), (12.01, "clear")])
def test_a_quiet_market_is_india_vix_at_twelve_or_lower(tmp_db, close, state):
    s = sign(tmp_db, "quiet", fetch=vix(14.0, close))
    assert s["state"] == state and s["now"] == f"India VIX {close:.2f} on 22 Dec"


def test_a_vix_that_cannot_be_read_is_not_called_clear(tmp_db):
    def down(url):
        raise OSError("unreachable")

    assert sign(tmp_db, "quiet", fetch=down)["state"] == "unknown"


def test_a_difference_with_angel_is_a_sign_for_thirty_days(tmp_db):
    trades(tmp_db, 100.0)
    assert sign(tmp_db, "mismatch")["state"] == "clear"
    line(tmp_db, "2026-11-20", "MISMATCH: Angel shows 260, this program holds 130")          # 32 days ago
    line(tmp_db, "2026-12-20", "MISMATCH: Angel shows 260, this program holds 130", algo="paper-one")
    line(tmp_db, "2026-12-20", "IP MISMATCH: orders will be refused")                         # another matter
    tmp_db.kv_set(close_check.key("2026-12-15"), {"findings": [{"kind": "price", "level": "warn", "text": "50 paise off"}]})
    assert sign(tmp_db, "mismatch")["state"] == "clear"
    tmp_db.kv_set(close_check.key("2026-12-16"), {"findings": [{"kind": "quantity", "level": "critical", "text": "recorded 130, Angel has 260"}]})
    s = sign(tmp_db, "mismatch")
    assert s["state"] == "on" and s["level"] == "critical" and "1 day in the last 30, the latest 16 Dec: recorded 130" in s["now"]
    line(tmp_db, "2026-12-21", "MISMATCH: Angel shows 260, this program holds 130")
    assert "2 days in the last 30, the latest 21 Dec" in sign(tmp_db, "mismatch")["now"]


@pytest.mark.parametrize(("equity", "state"), [(160_200.0, "clear"), (160_000.0, "on"), (200_000.0, "clear")])
def test_the_fall_from_the_highest_balance(tmp_db, equity, state):
    trades(tmp_db, 100.0)
    tmp_db.kv_set(snapshot_key(ALGO), {"ts": "2026-12-22T15:20:00", "engine": {"mode": "live"}, "guards": {"drawdown_stop": 0.3},
                                       "account": {"equity": equity, "peak_equity": 200_000.0}})
    s = sign(tmp_db, "drawdown")
    assert s["state"] == state and s["now"].endswith("% below it on 22 Dec; the program takes no new trade from 30%")


def test_a_paper_balance_is_not_the_accounts(tmp_db):
    trades(tmp_db, 100.0)
    tmp_db.kv_set(snapshot_key(ALGO), {"ts": "2026-12-22T15:20:00", "engine": {"mode": "paper"},
                                       "account": {"equity": 100.0, "peak_equity": 200_000.0}})
    assert sign(tmp_db, "drawdown")["state"] == "unknown"


def test_an_open_trade_the_desk_had_to_warn_about_is_a_sign_for_a_week(tmp_db):
    trades(tmp_db, 100.0)
    said = f"{trade_watch.TITLES['no_stop']} · Og (real money): no stop order for 30 seconds"
    line(tmp_db, "2026-12-15", said, level="critical", source="api")
    line(tmp_db, "2026-12-21", "WARNING: something else", level="warn", source="api")
    line(tmp_db, "2026-12-21", said, level="critical", source="program")        # a program cannot say it for the desk
    assert sign(tmp_db, "watch")["state"] == "clear"
    line(tmp_db, "2026-12-16", said, level="critical", source="api")
    line(tmp_db, "2026-12-18", f"{trade_watch.TITLES['login']} · Og (real money): logged out", level="critical", source="api")
    s = sign(tmp_db, "watch")
    assert s["state"] == "on" and s["now"] == "2 alerts in the last 7 days: ANGEL LOGIN LOST, NO STOP AT THE EXCHANGE"


@pytest.mark.parametrize(("worse", "fills", "state"), [(1.2, 9, "early"), (1.2, 10, "on"), (1.0, 10, "clear"), (-0.5, 10, "clear")])
def test_slippage_above_a_rupee_a_unit(tmp_db, worse, fills, state):
    trades(tmp_db, 100.0)
    for i in range(fills):
        line(tmp_db, f"2026-12-{i + 1:02d}", f"SLIPPAGE exit EOD NIFTY29DEC2625500CE: decision LTP 200.00, fill {200 - worse:.2f}, "
                                             "worse by Rs 1 a unit (Rs 65.00 on 65 qty)", level="info")
    s = sign(tmp_db, "slippage")
    assert s["state"] == state and f"last {fills} fills: ₹{abs(worse):.2f} a unit {'worse' if worse > 0 else 'better'}" in s["now"]


def test_the_programs_own_loss_is_not_hidden_by_trades_closed_by_hand(tmp_db):
    trades(tmp_db, *[-200.0] * 9)
    trades(tmp_db, 5000.0, reason="STOPPED", start=date(2026, 10, 1))
    assert sign(tmp_db, "own")["state"] == "early"
    trades(tmp_db, -200.0, start=date(2026, 11, 1))
    s = sign(tmp_db, "own")
    assert s["state"] == "on" and s["now"] == "10 trades closed by the program: −₹2,000; 1 closed by hand: +₹5,000"


def test_a_trading_day_without_a_run_is_missed(tmp_db):
    trades(tmp_db, 100.0)
    assert sign(tmp_db, "missed")["state"] == "unknown"
    for day in ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"):
        ran(tmp_db, day)
    s = sign(tmp_db, "missed")
    assert s["state"] == "clear" and s["now"] == "up 100.0% of market hours", "a weekend is no missed day"
    with tmp_db.conn() as c:
        c.execute("DELETE FROM engine_runs WHERE started_ts LIKE '2026-12-17%'")
    s = sign(tmp_db, "missed")
    assert s["state"] == "on" and "1 trading day without a run, the latest 17 Dec" in s["now"]
    tmp_db.add_holiday("2026-12-17", "a holiday")
    assert sign(tmp_db, "missed")["state"] == "clear"


def test_time_down_after_a_crash_counts_and_a_stop_that_was_asked_for_does_not(tmp_db):
    trades(tmp_db, 100.0)
    ran(tmp_db, "2026-12-21", stop="11:00:00", reason="stopped on request (operator); process exited")
    assert sign(tmp_db, "missed")["state"] == "clear"
    ran(tmp_db, "2026-12-22", stop="11:00:00", code=1, reason="process exited")
    assert sign(tmp_db, "missed")["state"] == "on"


def test_one_sign_that_cannot_be_read_does_not_hide_the_others(tmp_db, monkeypatch):
    trades(tmp_db, 100.0)
    monkeypatch.setattr(early_signs, "slipped", lambda *a: 1 / 0)
    found = early_signs.report(tmp_db, NOW, vix(11.0))
    assert [s["id"] for s in found["signs"]] == ["edge", "quiet", "mismatch", "drawdown", "watch", "slippage", "own", "missed"]
    by = {s["id"]: s for s in found["signs"]}
    assert by["slippage"]["state"] == "unknown" and "ZeroDivisionError" in by["slippage"]["now"]
    assert by["quiet"]["state"] == "on" and found["on"] == 1


# ── said once ────────────────────────────────────────────────────────────────
def found(day, **states):
    return {"as_of": f"{day}T16:00:00", "signs": [{"id": k, "state": v} for k, v in states.items()]}


def test_a_sign_is_said_once_until_it_has_been_off_for_a_week(tmp_db):
    def new(day, **states):
        return [s["id"] for s in early_signs.turned_on(tmp_db, found(day, **states))]

    assert new("2026-12-01", quiet="on", edge="early") == ["quiet"]
    assert new("2026-12-02", quiet="on") == []
    assert new("2026-12-03", quiet="clear") == []
    assert new("2026-12-04", quiet="on", own="on") == ["own"], "off for a day and on again is the same news"
    assert new("2026-12-11", quiet="unknown") == [] and new("2026-12-18", quiet="on") == [], "not read is not over"
    assert new("2026-12-29", quiet="on") == ["quiet"]


class Outbox(list):
    def __call__(self, title, text, kind="info", level="info"):
        self.append((kind, level, title, text))
        return {"telegram": True}


def test_the_desk_says_it_after_the_close_once_a_day(tmp_db, monkeypatch):
    monkeypatch.setattr("app.desk_metrics._fetch", vix(11.8))
    out = Outbox()
    u = upkeep.Upkeep(tmp_db, sender=out, angel=lambda db, day: {"ok": False, "reason": "no"})
    trades(tmp_db, *[-200.0] * 10)
    assert u.early_signs(datetime(2026, 12, 22, 15, 39)) is None
    assert u.early_signs(datetime(2026, 12, 22, 15, 45)) is None, "the after-close check comes first: its findings count"
    u.after_close(datetime(2026, 12, 22, 15, 45))
    assert [s["id"] for s in u.early_signs(datetime(2026, 12, 22, 15, 45))] == ["quiet", "own"]
    assert u.early_signs(datetime(2026, 12, 22, 15, 46)) is None
    [(kind, level, title, text)] = [m for m in out if m[0] == "early_sign"]
    assert level == "warn" and "India VIX 11.80" in text and "10 trades closed by the program: −₹2,000" in text
    assert any(e["message"].startswith("early signs of trouble: A quiet market") for e in tmp_db.events(limit=20))
    assert u.early_signs(datetime(2026, 12, 23, 16, 50)) == [], "on again the next day is not said again"
    assert u.early_signs(datetime(2026, 12, 26, 16, 50)) is None, "a Saturday"


def test_the_weekly_message_names_the_signs_that_are_on_and_goes_out_without_them(tmp_db, monkeypatch):
    monkeypatch.setattr("app.desk_metrics._fetch", vix(11.8))
    out = Outbox()
    upkeep.Upkeep(tmp_db, sender=out).weekly_summary(datetime(2026, 12, 18, 16, 0))
    assert "Early signs of trouble: A quiet market (see Reliability)" in out[0][3]
    monkeypatch.setattr(early_signs, "report", lambda *a, **k: 1 / 0)
    upkeep.Upkeep(tmp_db, sender=out).weekly_summary(datetime(2026, 12, 25, 16, 0))
    assert out[1][0] == "weekly" and "Early signs" not in out[1][3]


def test_the_page_can_ask_and_a_stranger_cannot(client, auth):  # noqa: F811
    got = client.get("/api/reliability/early-signs", headers=auth)
    assert got.status_code == 200 and len(got.json()["signs"]) == 8 and len(got.json()["not_read"]) == 2
    assert client.get("/api/reliability/early-signs").status_code == 401
