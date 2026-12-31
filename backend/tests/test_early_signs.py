"""Early signs that the strategy is going wrong, and the program's own results apart from hand-closed trades.

Figures are worked by hand in the comments.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pytest

from app import close_check, desk_metrics, early_signs, metrics_core, quarterly, trade_watch, upkeep
from shared.db import snapshot_key
from tests.test_desk import auth, client  # noqa: F401 - the API fixtures


def t(net, reason="TRAIL", lots=1, mode="live", day="2026-11-10"):
    return {"mode": mode, "net": net, "reason": reason, "lots": lots, "session_date": day,
            "entry_ts": f"{day}T11:02:00", "exit_ts": f"{day}T13:40:00"}


def state(signs, key):
    return next(s["state"] for s in signs if s["key"] == key)


def test_a_trade_a_person_closed_is_counted_apart():
    c = early_signs.closers([t(1000), t(-600, "SL@EXCH"), t(400, "EOD", lots=2), t(900, "STOPPED"), t(50, "MANUAL"),
                             t(-200, "OUTSIDE"), t(9999, mode="paper")])
    # Program: 1000 - 600 + 400 = 800 over three; per lot (1000 - 600 + 200) / 3 = 200; PF 1400 / 600.
    assert (c["program"]["trades"], c["program"]["net"], c["program"]["average_per_lot"]) == (3, 800.0, 200.0)
    assert c["program"]["profit_factor"] == pytest.approx(2.3333, abs=1e-4)
    # By hand: 900 + 50 - 200 = 750 over three, 250 each.
    assert (c["hand"]["trades"], c["hand"]["net"], c["hand"]["average_per_lot"]) == (3, 750.0, 250.0)


@pytest.mark.parametrize("trades, wanted", [
    ([t(-10)] * 59, "waiting"),                              # not enough to say anything
    ([t(-10)] * 60, "watch"),
    ([t(-100)] * 40 + [t(10)] * 60, "ok"),                   # only the last sixty count
    ([t(-10, lots=2)] * 30 + [t(6)] * 30, "ok"),             # a lot: 30 x -5 + 30 x 6 = +30, not 30 x -10 + 180
])
def test_the_average_of_the_last_sixty_trades(trades, wanted):
    assert state(early_signs.signs(trades, None, None, []), "average") == wanted


@pytest.mark.parametrize("dd, vix, per_unit, wanted", [
    (19.9, 12.1, -0.99, ("ok", "ok", "ok")),
    (20.0, 12.0, -1.0, ("watch", "watch", "watch")),
    (-25.0, 9.5, -3.0, ("watch", "watch", "watch")),         # a drawdown is one whatever its sign
    (None, None, None, ("waiting", "waiting", "waiting")),
])
def test_drawdown_quiet_market_and_slippage(dd, vix, per_unit, wanted):
    fills = [{"per_unit": per_unit}] * 6 if per_unit is not None else [{"per_unit": -9.0}] * 4
    signs = early_signs.signs([], dd, vix, fills)
    assert tuple(state(signs, k) for k in ("drawdown", "quiet", "slippage")) == wanted


@pytest.fixture
def quiet(monkeypatch):
    """India VIX as Yahoo would give it, without asking Yahoo."""
    vix = {"2026-11-10": 11.4}
    monkeypatch.setattr(desk_metrics, "daily_closes", lambda sym="", fetch=None, ttl=0, wait=None: dict(vix))
    return vix


def test_a_sign_is_sent_when_it_appears_and_not_every_day(tmp_db, quiet):
    sent = []
    u = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a) or {})
    assert u.early_signs(datetime(2026, 11, 10, 15, 30)) is None, "before the close"
    assert u.early_signs(datetime(2026, 11, 10, 15, 40)) == ["quiet"]
    assert u.early_signs(datetime(2026, 11, 10, 15, 50)) is None, "once a day"
    assert u.early_signs(datetime(2026, 11, 11, 15, 40)) == [], "still there: not said again"
    quiet["2026-11-12"] = 13.0
    assert u.early_signs(datetime(2026, 11, 12, 15, 40)) == []
    quiet["2026-11-13"] = 11.9
    assert u.early_signs(datetime(2026, 11, 13, 15, 40)) == [], "it came and went within days"
    quiet["2026-11-16"] = 14.0
    assert u.early_signs(datetime(2026, 11, 16, 15, 40)) == []
    quiet["2026-11-26"] = 11.0
    assert u.early_signs(datetime(2026, 11, 26, 15, 40)) == ["quiet"], "back after a real absence"
    assert [a[2:] for a in sent] == [("early_sign", "warn")] * 2 and "Nothing was changed." in sent[0][1]
    assert u.early_signs(datetime(2026, 11, 28, 15, 40)) is None, "a Saturday"


def test_the_page_is_served_from_what_is_recorded(client, auth, quiet):  # noqa: F811
    from app.deps import ctx
    from tests.test_upkeep import trade

    db = ctx().db
    db.upsert_algo("og", "ganesh kavach")
    trade(db)                                                # 150 -> 180 on 65, 70 charges: +1,880
    db.kv_set(snapshot_key("og"), {"account": {"drawdown_pct": 21.5}})
    body = client.get("/api/desk/early-signs", headers=auth).json()
    assert state(body["signs"], "drawdown") == "watch" and state(body["signs"], "average") == "waiting"
    assert body["closers"]["program"]["trades"] == 1 and body["closers"]["program"]["net"] == 1880.0
    db.kv_set(snapshot_key("og"), {"engine": {"mode": "paper"}, "account": {"drawdown_pct": 21.5}})
    on_paper = client.get("/api/desk/early-signs", headers=auth).json()
    assert state(on_paper["signs"], "drawdown") != "watch", "started on paper since: a paper account's fall is no sign"
    assert client.get("/api/desk/early-signs").status_code == 401


# ── who closed a trade, everywhere the program is judged (S12) ───────────────
NOW = datetime(2026, 12, 22, 16, 0)          # a trading Tuesday, after the close


def trades(db, *nets, reason="TRAIL", start=date(2026, 9, 1), algo="og", mode="live"):
    for i, net in enumerate(nets):
        day = (start + timedelta(days=i)).isoformat()
        db.add_trade({"entry_ts": f"{day}T10:30:00", "exit_ts": f"{day}T13:00:00", "session_date": day, "mode": mode, "side": "CE",
                      "strike": 25500, "expiry": "2026-12-29", "tsym": "NIFTY29DEC2625500CE", "lots": 1, "qty": 65,
                      "entry_prem": 150.0, "exit_prem": 151.0, "gross": net + 70, "charges": 70.0, "net": net, "reason": reason,
                      "algo_id": algo})


def line(db, day, message, *, level="error", source="program", algo="og"):
    i = db.add_event(level, message, source=source, algo_id=algo)
    with db.conn() as c:
        c.execute("UPDATE events SET ts = ? WHERE id = ?", (f"{day}T11:00:00", i))


def ran(db, day, stop="15:25:00", code=0, reason="stopped on request (scheduler); process exited"):
    i = db.start_run(4242, "live", "scheduler", algo_id="og")
    with db.conn() as c:
        c.execute("UPDATE engine_runs SET started_ts=?, stopped_ts=?, exit_code=?, reason=? WHERE id=?",
                  (f"{day}T09:05:00", f"{day}T{stop}", code, reason, i))


def sign(db, key):
    return next(s for s in early_signs.build(db, now=NOW)["signs"] if s["key"] == key)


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


# ── the signs read from what the desk has seen ───────────────────────────────
def test_the_programs_own_loss_is_not_hidden_by_trades_closed_by_hand(tmp_db, quiet):
    trades(tmp_db, *[-200.0] * 9)
    trades(tmp_db, 5000.0, reason="STOPPED", start=date(2026, 10, 1))
    assert sign(tmp_db, "own")["state"] == "waiting"
    trades(tmp_db, -200.0, start=date(2026, 11, 1))
    s = sign(tmp_db, "own")
    assert s["state"] == "watch" and "The 10 real-money trades the program closed itself come to Rs -2,000" in s["text"]


def test_a_difference_with_angel_is_a_sign_for_thirty_days(tmp_db, quiet):
    trades(tmp_db, 100.0)
    differs = "MISMATCH: Angel shows 260, this program holds 130"
    assert sign(tmp_db, "position")["state"] == "ok"
    line(tmp_db, "2026-11-20", differs)                                                    # 32 days ago
    line(tmp_db, "2026-12-20", differs, algo="paper-one")
    line(tmp_db, "2026-12-20", " IP MISMATCH — orders will be rejected by Angel (AG7002)")    # another matter
    tmp_db.kv_set(close_check.key("2026-12-15"), {"findings": [{"kind": "price", "level": "warn", "text": "50 paise off"}]})
    assert sign(tmp_db, "position")["state"] == "ok"
    tmp_db.kv_set(close_check.key("2026-12-16"), {"findings": [{"kind": "quantity", "level": "critical", "text": "130, Angel has 260"}]})
    s = sign(tmp_db, "position")
    assert s["state"] == "watch" and "on 1 day of the last 30, last on 2026-12-16" in s["text"]
    line(tmp_db, "2026-12-21", differs)
    assert "on 2 days of the last 30, last on 2026-12-21" in sign(tmp_db, "position")["text"]


def test_an_open_trade_left_alone_is_a_sign_for_a_week(tmp_db, quiet):
    trades(tmp_db, 100.0)
    said = f"{trade_watch.TITLES['no_stop']} · Og (real money): no stop order for 30 seconds"
    line(tmp_db, "2026-12-15", said, level="critical", source="api")
    line(tmp_db, "2026-12-21", "WARNING: something else", level="warn", source="api")
    line(tmp_db, "2026-12-21", said, level="critical", source="program")          # a program cannot say it for the desk
    assert sign(tmp_db, "open_trade")["state"] == "ok"
    line(tmp_db, "2026-12-16", said, level="critical", source="api")
    line(tmp_db, "2026-12-18", "ANGEL LOGIN LOST and logging in again failed")     # what v23 says itself
    s = sign(tmp_db, "open_trade")
    assert s["state"] == "watch" and s["text"].startswith("2 alerts in the last 7 days")


def test_a_trading_day_without_a_run_is_a_day_missed(tmp_db, quiet):
    trades(tmp_db, 100.0)
    assert sign(tmp_db, "running")["state"] == "waiting"
    for day in ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17", "2026-12-18", "2026-12-21", "2026-12-22"):
        ran(tmp_db, day)
    s = sign(tmp_db, "running")
    assert s["state"] == "ok" and "up for 100.0% of market hours" in s["text"], "a weekend is no missed day"
    with tmp_db.conn() as c:
        c.execute("DELETE FROM engine_runs WHERE started_ts LIKE '2026-12-17%'")
    s = sign(tmp_db, "running")
    assert s["state"] == "watch" and "1 day of trading passed without a run" in s["text"]
    tmp_db.add_holiday("2026-12-17", "a holiday")
    assert sign(tmp_db, "running")["state"] == "ok"


def test_time_down_after_a_crash_counts_and_a_stop_that_was_asked_for_does_not(tmp_db, quiet):
    trades(tmp_db, 100.0)
    ran(tmp_db, "2026-12-21", stop="11:00:00", reason="stopped on request (operator); process exited")
    assert sign(tmp_db, "running")["state"] == "ok"
    ran(tmp_db, "2026-12-22", stop="11:00:00", code=1, reason="process exited")
    assert sign(tmp_db, "running")["state"] == "watch"


def test_one_sign_that_cannot_be_read_does_not_hide_the_others(tmp_db, quiet, monkeypatch):
    trades(tmp_db, 100.0)
    monkeypatch.setattr(early_signs, "open_trade_sign", lambda *a: 1 / 0)
    signs = early_signs.build(tmp_db, now=NOW)["signs"]
    assert [s["key"] for s in signs] == ["average", "drawdown", "quiet", "slippage", "own", "position", "open_trade", "running"]
    assert sign(tmp_db, "open_trade")["state"] == "waiting" and "ZeroDivisionError" in sign(tmp_db, "open_trade")["text"]
    assert sign(tmp_db, "quiet")["state"] == "watch"


def test_what_was_said_when_it_happened_is_not_sent_again_after_the_close(tmp_db, quiet):
    sent = []
    trades(tmp_db, 100.0)
    line(tmp_db, "2026-12-22", "MISMATCH: Angel shows 260, this program holds 130")
    quiet.clear()
    quiet["2026-12-22"] = 15.0
    u = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a) or {})
    assert sign(tmp_db, "position")["state"] == "watch"
    assert u.early_signs(datetime(2026, 12, 22, 15, 45)) == [] and sent == []
