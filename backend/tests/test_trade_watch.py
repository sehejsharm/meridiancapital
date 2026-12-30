"""Is an open trade being looked after? What the desk says when it is not (app/trade_watch.py).

The figures are made up; the program lines are in the programs' own wording. A clock the test moves by hand
stands in for the time between passes.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from app import escalation, notify, trade_watch
from app.program_status import program_snapshot
from shared.db import snapshot_key
from shared.event_types import classify_line

DAY = "2026-12-22"                      # a trading Tuesday
CE = "NIFTY29DEC2625500CE"
STOP = {"sl": {"oid": "1", "qty": 130, "trig": 84.0, "px": 80.0, "status": "trigger pending"}}


class Outbox:
    """The real sender's two halves: what the phone gets, and what stays open until acknowledged."""

    def __init__(self, db):
        self.db, self.sent = db, []

    def __call__(self, title, text, kind="info", level="info"):
        self.sent.append(SimpleNamespace(title=title, text=text, kind=kind, level=level))
        escalation.record(kind, level, title, text, db=self.db)
        return {}

    def kinds(self):
        return [m.kind for m in self.sent]


class Desk:
    """One program, its status and its lines, and the watch over it."""

    def __init__(self, db, mode="live", name="ganesh (21)"):
        self.db, self.mode = db, mode
        db.upsert_algo("og", name)
        self.sup = SimpleNamespace(state=SimpleNamespace(running=True, mode=mode, pid=4242, started_ts=None),
                                   restart_due=lambda: False)
        self.out = Outbox(db)
        self.t = 0.0
        self.at = datetime.fromisoformat(f"{DAY}T11:00:00")
        self.price = 150.0
        self.start_watch()

    def start_watch(self):
        """What an API restart does: a new watch over the same database."""
        self.watch = trade_watch.TradeWatch(self.db, self, self.out, clock=lambda: self.t)
        self.watch.tick(self.at)

    def all(self):
        return {"og": self.sup}

    def status(self, position=None, pid=None, **over):
        """The program writes its status now."""
        pos = None if position is None else {
            "tsym": CE, "right": "CE", "strike": 25500, "qty": 130, "lots": 2, "entry": 140.0,
            "opened_ts": f"{DAY}T10:31:00", "live_premium": self.price, "stop_price": 84.0,
            "exchange_orders": STOP, **position}
        raw = {"ts": self.at.isoformat(), "pid": pid or 4242, "equity": 200000.0, "cash": 200000.0, "day_pnl": 0.0,
               "position": pos, **over}
        self.db.kv_set(snapshot_key("og"), program_snapshot(raw, name="og", mode=self.mode, pid=pid or 4242))

    def run(self, seconds, position=None, moving=True, silent=False, step=5, **over):
        """Time passes: the program writes a status before each pass, unless it is ``silent``."""
        for _ in range(int(seconds / step)):
            self.t += step
            self.at += timedelta(seconds=step)
            if moving:
                self.price = round(self.price + 0.05, 2)
            if not silent:
                self.status(position, **over)
            self.watch.tick(self.at)

    def says(self, message, level="info"):
        self.db.add_event(level, f"[{self.at:%H:%M:%S}] {message}", source="program", algo_id="og")

    def stop(self):
        self.sup.state.running, self.sup.state.pid = False, None

    def book_sale(self):
        self.db.add_trade({
            "entry_ts": f"{DAY}T10:31:04", "exit_ts": self.at.isoformat(), "session_date": DAY, "mode": self.mode,
            "side": "CE", "strike": 25500, "expiry": "2026-12-29", "tsym": CE, "lots": 2, "qty": 130, "entry_prem": 140.0,
            "exit_prem": 150.0, "gross": 1300.0, "charges": 90.0, "net": 1210.0, "reason": "MANUAL", "algo_id": "og"})

    def open_now(self):
        return [a["kind"] for a in escalation.open_alerts(self.db)]


@pytest.fixture
def desk(tmp_db):
    return Desk(tmp_db)


# ── a healthy session says nothing ───────────────────────────────────────────
def test_a_normal_trade_raises_nothing(desk):
    desk.run(60)
    desk.run(1800, {}, step=15)
    desk.book_sale()
    desk.run(900, step=15, equity=201210.0)
    desk.stop()
    desk.run(120, silent=True)
    assert desk.out.sent == []


# ── the trade is left with nobody managing it ────────────────────────────────
def test_a_program_that_stops_with_a_trade_open_is_said_once_and_until_the_sale_is_booked(desk):
    desk.run(60, {})
    desk.stop()
    desk.run(15, silent=True)
    assert desk.out.sent == [], "a sale takes a few seconds to be booked"
    desk.run(300, silent=True)
    said, = desk.out.sent
    assert (said.kind, said.level) == ("unmanaged", "critical")
    assert CE in said.text and "130 qty" in said.text and "Angel One app" in said.text
    assert "ganesh (21) (real money)" in said.text
    assert desk.open_now() == ["unmanaged"]

    desk.start_watch()                                     # the API restarts: known already
    desk.run(120, silent=True)
    assert len(desk.out.sent) == 1

    desk.book_sale()                                       # the trade log turns up late
    desk.run(10, silent=True)
    assert desk.out.kinds() == ["unmanaged", "unmanaged_over"]
    assert desk.open_now() == [], "the reminders stop with it"
    desk.run(120, silent=True)
    assert len(desk.out.sent) == 2


def test_with_the_disk_full_it_is_said_all_the_same_and_once(desk, tmp_db, monkeypatch):
    """The alert was saved before it was sent, so with the server's disk full it never went out."""
    from app import late
    from tests.test_cannot_write import held

    monkeypatch.setattr(late, "WAIT_SEC", 0.1)
    desk.run(60, {})
    desk.stop()
    with held(tmp_db):
        desk.run(300, silent=True, step=30)
        assert desk.out.kinds() == ["unmanaged"]
    desk.run(10, silent=True)                              # there is room again
    late.flush(tmp_db)
    said, = [e for e in tmp_db.events(20) if "TRADE LEFT OPEN" in e["message"]]
    assert said["level"] == "critical" and "could not be written then" in said["message"]
    desk.start_watch()                                     # the API restarts: it knows
    desk.run(120, silent=True)
    assert desk.out.kinds() == ["unmanaged"]

    with held(tmp_db):
        monkeypatch.setattr(trade_watch, "_sale_booked", lambda *_: True)
        desk.run(60, silent=True, step=30)
        assert desk.out.kinds() == ["unmanaged", "unmanaged_over"]
    desk.run(60, silent=True)
    assert len(desk.out.sent) == 2


def test_a_crash_that_is_about_to_be_restarted_is_not_said_to_be_left_open(desk, tmp_db):
    """The scheduler starts a crashed program again after 30 to 60 s. "Square it off in the app" after 20 s sent the
    operator to sell by hand just as the program took the trade up again. The crash itself is an alert of its own."""
    tmp_db.set_algo_fields("og", enabled=1)
    due = {"back": True}
    desk.sup.restart_due = lambda: due["back"]
    desk.run(60, {})
    desk.stop()
    desk.run(45, silent=True)
    assert desk.out.sent == []
    due["back"] = False                                    # overdue, or its budget is used up: nobody is coming
    desk.run(5, silent=True)
    said, = desk.out.sent
    assert (said.kind, said.level) == ("unmanaged", "critical") and "Angel One app" in said.text


def test_a_crash_after_stop_was_pressed_is_left_open_at_once(desk):
    """Not armed: no restart follows, whatever the supervisor still has noted."""
    desk.sup.restart_due = lambda: True
    desk.run(60, {})
    desk.stop()
    desk.run(25, silent=True)
    assert desk.out.kinds() == ["unmanaged"]


def test_midnight_is_not_a_sale(desk):
    """The status is yesterday's the next morning. That is no word on the trade, so nothing is closed or said."""
    desk.run(30, {})
    desk.stop()
    desk.run(60, silent=True)
    desk.at = datetime.fromisoformat("2026-12-23T08:00:00")
    desk.run(60, silent=True)
    assert desk.out.kinds() == ["unmanaged"] and desk.open_now() == ["unmanaged"]


def test_on_paper_it_is_a_warning(tmp_db):
    desk = Desk(tmp_db, mode="paper")
    desk.run(30, {})
    desk.stop()
    desk.run(60, silent=True)
    assert [(m.kind, m.level) for m in desk.out.sent] == [("unmanaged", "warn")]
    said = desk.out.sent[0].text
    assert "(paper)" in said and "(real money)" not in said and desk.open_now() == []
    # A shadow takes the live program's own contract: told to sell it, the owner would sell the real trade.
    assert "nothing of it is at Angel, so sell nothing there" in said and "square it" not in said


def test_no_paper_trade_is_ever_sent_to_angel(tmp_db):
    """Every alert about a trade, on a paper program."""
    desk = Desk(tmp_db, mode="paper")
    desk.run(60, {})
    desk.run(60, {"live_premium": None})
    _crash_and_back(desk, down=60)
    kinds = desk.out.kinds()
    assert {"no_price", "unmanaged", "forgotten"} <= set(kinds)
    for m in desk.out.sent:
        assert trade_watch.APP not in m.text and "(paper)" in m.text, m.text
        assert m.level != "critical", m.text


def test_a_paper_run_after_a_real_money_trade_left_open(desk):
    """The trade left behind is the real one. The paper run after it stops with a trade of its own."""
    desk.run(60, {})
    desk.stop()
    desk.run(30, silent=True)
    desk.sup.state.running, desk.sup.state.pid, desk.sup.state.mode, desk.mode = True, 5151, "paper", "paper"
    desk.run(60, {"strike": 25600, "tsym": "NIFTY29DEC2625600CE", "opened_ts": "2026-12-22T11:20:00"}, pid=5151)
    lost = desk.out.sent[-1]
    assert (lost.kind, lost.level) == ("forgotten", "critical") and "this run is on paper" in lost.text
    assert "square it off" in lost.text and "bought twice" not in lost.text
    desk.stop()
    desk.run(60, silent=True)
    said = desk.out.sent[-1]
    assert (said.kind, said.level) == ("unmanaged", "critical") and "(real money)" in said.text
    simulated, real = said.text.split("Before that it held a trade with real money.")
    assert CE in real and "square it off" in real, "the real one is to be looked for at Angel"
    assert "NIFTY29DEC2625600CE" in simulated and "It is a paper trade" in simulated and "square it" not in simulated


def test_a_restart_with_the_trade_open_asks_for_a_look(desk):
    """The scheduler has a crashed program back within 15 seconds: not left alone, but worth checking."""
    desk.run(30, {})
    desk.stop()
    desk.run(10, silent=True)
    desk.sup.state.running, desk.sup.state.pid = True, 5151
    desk.run(5, silent=True)
    assert desk.out.kinds() == ["resumed"] and "position and its stop" in desk.out.sent[0].text
    desk.run(120, {}, pid=5151)
    assert desk.out.kinds() == ["resumed"], "once the new run shows the trade, there is nothing to add"


# ── the option's price ───────────────────────────────────────────────────────
def test_a_missing_price_is_said_after_30_seconds_and_closed_when_it_is_back(desk):
    desk.run(60, {})
    desk.run(25, {"live_premium": None})
    assert desk.out.sent == []
    desk.run(60, {"live_premium": None})
    assert [(m.kind, m.level) for m in desk.out.sent] == [("no_price", "critical")]
    assert CE in desk.out.sent[0].text and "15:10" in desk.out.sent[0].text
    desk.run(60, {})
    assert desk.out.kinds() == ["no_price", "no_price_over"] and desk.open_now() == []


def test_a_price_that_comes_and_goes_is_one_alert(desk):
    desk.run(60, {"live_premium": None})
    for _ in range(6):
        desk.run(10, {})
        desk.run(40, {"live_premium": None})
    assert desk.out.kinds() == ["no_price"]


def test_a_frozen_price_is_a_missing_price(desk):
    desk.run(60, {})
    desk.run(170, {}, moving=False)
    assert desk.out.sent == []
    desk.run(30, {}, moving=False)
    assert desk.out.kinds() == ["no_price"] and "has not moved" in desk.out.sent[0].text


def test_a_price_that_stood_still_before_the_open_is_not_frozen_at_the_open(desk):
    """30 Dec 2026: "has not moved for 3 minutes" at 09:15:04, four seconds into the session."""
    desk.at = datetime.fromisoformat(f"{DAY}T09:05:00")
    desk.run(600 + 170, {}, moving=False)
    assert desk.out.sent == []
    desk.run(30, {}, moving=False)
    assert desk.out.kinds() == ["no_price"]


BOOKS = [{"tsym": "10 holdings"}, {"tsym": "BOOK", "overnight": True}]


@pytest.mark.parametrize("book", BOOKS, ids=["Trishul as it is", "the field"])
def test_a_paper_book_of_shares_kept_overnight_is_no_trade_left_open(tmp_db, book):
    desk = Desk(tmp_db, mode="paper")
    desk.run(600, book, moving=False)
    desk.stop()
    desk.run(300, silent=True)
    assert desk.out.sent == []


@pytest.mark.parametrize("book", BOOKS, ids=["Trishul as it is", "the field"])
def test_a_book_with_a_dead_feed_or_with_real_money_is_still_said(tmp_db, book):
    desk = Desk(tmp_db)
    desk.run(1830, book, moving=False, step=15)
    assert "no_price" in desk.out.kinds() and "30 minutes" in desk.out.sent[-1].text
    desk.stop()
    desk.run(60, silent=True)
    assert "unmanaged" in desk.out.kinds()


@pytest.mark.parametrize("at", [f"{DAY}T15:31:00", f"{DAY}T09:05:00", "2026-12-20T11:00:00", "2026-12-25T11:00:00"],
                         ids=["after the close", "before the open", "a Sunday", "Christmas, a listed holiday"])
def test_no_price_is_expected_while_the_market_is_shut(desk, at):
    desk.db.add_holiday("2026-12-25", "Christmas")
    desk.at = datetime.fromisoformat(at)
    desk.run(600, {"live_premium": None}, step=20)
    assert "no_price" not in desk.out.kinds() and "no_stop" not in desk.out.kinds()


# ── the stop at the exchange ─────────────────────────────────────────────────
def test_a_trade_with_no_stop_at_the_exchange_is_said(desk):
    desk.run(25, {"exchange_orders": {}})
    assert desk.out.sent == [], "placing one after a buy takes seconds"
    desk.run(30, {"exchange_orders": {}})
    assert [(m.kind, m.level) for m in desk.out.sent] == [("no_stop", "critical")]
    desk.run(60, {})
    assert desk.out.kinds() == ["no_stop", "no_stop_over"] and desk.open_now() == []


def test_a_refused_stop_order_is_no_stop(desk):
    refused = {"sl": {**STOP["sl"], "status": "rejected"}}
    desk.run(60, {"exchange_orders": refused})
    assert desk.out.kinds() == ["no_stop"]


@pytest.mark.parametrize("mode,orders", [("live", None), ("paper", {})], ids=["does not say", "paper"])
def test_a_program_that_reports_no_exchange_orders_is_not_accused(tmp_db, mode, orders):
    desk = Desk(tmp_db, mode=mode)
    desk.run(120, {"exchange_orders": orders})
    assert desk.out.sent == []


# ── what the program says about its broker ───────────────────────────────────
@pytest.mark.parametrize("line", [
    "order book: {'status': False, 'message': 'Invalid Token', 'errorcode': 'AG8001', 'data': None}",
    "positions failed: Token Expired AG8002",
    "rmsLimit: AB1010 session expired",
    "login failed: Invalid totp",
])
def test_a_dead_login_is_its_own_type_and_is_said_while_a_trade_is_open(desk, line):
    assert classify_line(f"[11:00:00] {line}") == "broker.session"
    desk.run(30, {})
    desk.says(line, "error")
    desk.run(10, {})
    assert desk.out.sent == [], "one that logs straight back in is no emergency"
    desk.run(20, {})
    assert [(m.kind, m.level) for m in desk.out.sent] == [("login", "critical")]
    assert "cannot sell" in desk.out.sent[0].text and CE in desk.out.sent[0].text
    desk.says("price stream connected")
    desk.run(10, {})
    assert desk.open_now() == ["login"], "the price stream is not the login"
    desk.says("logged in to Angel")
    desk.run(10, {})
    assert desk.out.kinds() == ["login", "login_over"] and desk.open_now() == []


def test_a_program_that_logs_back_in_at_once_is_left_alone(desk):
    desk.run(30, {})
    desk.says("Invalid Token AG8001", "error")
    desk.run(5, {})
    desk.says("login ok")
    desk.run(60, {})
    assert desk.out.sent == []


def test_a_dead_login_with_nothing_held_is_a_warning(desk):
    desk.run(30)
    desk.says("Invalid Token AG8001", "error")
    desk.run(600)
    assert [(m.kind, m.level) for m in desk.out.sent] == [("login", "warn")]


def test_once_the_trade_is_gone_a_dead_login_is_no_longer_urgent(desk):
    """The exchange's own stop sold it: the reminders to sell by hand must end, though the login is still dead."""
    desk.run(30, {})
    desk.says("Invalid Token AG8001", "error")
    desk.run(30, {})
    assert desk.open_now() == ["login"]
    desk.run(600)
    assert [(m.kind, m.level) for m in desk.out.sent] == [("login", "critical"), ("login", "warn")]
    assert desk.open_now() == []


def test_failing_requests_matter_while_a_trade_is_open(desk):
    line = "Error occurred while making a POST request to rmsLimit: Read timed out. (read timeout=7)"
    desk.run(30)
    for _ in range(5):
        desk.says(line, "error")
    desk.run(30)
    assert desk.out.sent == [], "flat: the reliability page counts these"
    desk.run(30, {})
    for _ in range(2):
        desk.says(line, "error")
    desk.run(10, {})
    assert desk.out.sent == [], "two in five minutes is a normal day"
    desk.says(line, "error")
    desk.run(120, {})
    assert [(m.kind, m.level) for m in desk.out.sent] == [("api_errors", "warn")]


# ── told once: the program's own line, or what the desk sees ─────────────────
class Both(Desk):
    """The whole notifier: the programs' lines and the watch, in one pass."""

    def start_watch(self):
        self.n = notify.Notifier(self.db, sender=self.out, fleet=self)
        self.n.watch.clock = lambda: self.t
        self.watch = SimpleNamespace(tick=lambda at: self.n.watch.tick(at) + self.lines())
        self.watch.tick(self.at)

    def lines(self):
        real, self.n.watch = self.n.watch, SimpleNamespace(tick=lambda: 0, has_said=self.n.watch.has_said)
        try:
            return self.n.tick()
        finally:
            self.n.watch = real


@pytest.fixture
def both(tmp_db, monkeypatch):
    monkeypatch.setattr(notify.Notifier, "_holidays", lambda self: 0)
    monkeypatch.setattr(notify.Notifier, "_no_data", lambda self, names: 0)
    return Both(tmp_db)


NO_PRICE = f"NO PRICE from Angel for {CE} for 31s — the bot cannot check its own exits. The stop order at Angel still protects it"
NO_STOP = f"NO STOP IS RESTING AT ANGEL for {CE}: this program is watching the price itself"


def test_a_program_that_says_it_itself_is_not_said_twice(both):
    both.run(20, {})
    both.says(NO_PRICE, "error")
    both.run(120, {}, live_premium=None)
    both.run(60, {"live_premium": None})
    assert both.out.kinds() == ["no_price"]
    both.says(f"the price of {CE} is readable again: 151.20")
    both.run(120, {})
    assert both.out.kinds() == ["no_price", "price_back"] and both.open_now() == []


def test_what_the_desk_saw_first_is_not_said_again_by_the_program(both):
    both.run(20, {})
    both.run(40, {"exchange_orders": {}})
    both.says(NO_STOP, "error")
    both.run(20, {"exchange_orders": {}})
    assert both.out.kinds() == ["no_stop"]
    both.says("SERVER STOPPING with 130 open: left under its stop", "error")        # news all the same
    both.run(10, {"exchange_orders": {}})
    assert both.out.kinds() == ["no_stop", "unprotected"]


def test_v21_says_none_of_it_and_is_watched_all_the_same(both):
    """The lines came with v23. The version before it goes quiet in the same trouble."""
    both.run(20, {})
    both.run(60, {"live_premium": None, "exchange_orders": {}})
    assert sorted(both.out.kinds()) == ["no_price", "no_stop"]


@pytest.mark.parametrize("line", [
    "MISMATCH: Angel shows 260, this program holds 130: check the Angel One app now",
    f"ANGEL STILL SHOWS 65 of {CE} after the exit",
    f"ANGEL SHOWS {CE} SHORT 130 — BUY IT BACK IN THE ANGEL APP NOW. New entries halted for the day.",
    f"ENTRY UNVERIFIED for {CE}: no answer. New entries halted today — check the Angel app",
])
def test_a_position_that_does_not_match_is_critical(both, line):
    both.run(10, {})
    both.says(line, "error")
    both.run(30, {})
    assert [(m.kind, m.level) for m in both.out.sent] == [("holding", "critical")]


def test_a_program_that_refused_to_start_from_this_address_is_heard_after_it_has_gone(both):
    both.stop()
    for _ in range(2):              # the scheduler tries it again all morning
        both.says(" IP MISMATCH — orders will be rejected by Angel (AG7002)", "error")
        both.run(10, silent=True)
    assert [(m.kind, m.level) for m in both.out.sent] == [("ip_changed", "critical")]


# ── the balance moves while it holds nothing ─────────────────────────────────
def test_a_balance_that_moves_with_nothing_held_is_said_once_a_day(desk):
    desk.run(700, step=10)
    desk.run(400, step=10, equity=190900.0)
    assert [(m.kind, m.level) for m in desk.out.sent] == [("balance", "warn")]
    assert "-9,100.00" in desk.out.sent[0].text and "does not know of" in desk.out.sent[0].text
    desk.run(400, step=10, equity=200000.0)
    assert len(desk.out.sent) == 1


def test_a_trades_own_money_settling_is_not_a_moved_balance(desk):
    desk.run(120, {}, step=10)
    desk.book_sale()
    for equity in (201300.0, 201210.0, 201212.5):           # the sale, then Angel's charges, then their correction
        desk.run(200, step=10, equity=equity)
    desk.run(1200, step=20, equity=201212.5)
    assert desk.out.sent == []


def test_a_balance_misread_once_is_not_a_moved_balance(desk):
    desk.run(700, step=10)
    desk.run(60, step=10, equity=150000.0)
    desk.run(600, step=10)
    assert desk.out.sent == []


# ── the watch only watches ───────────────────────────────────────────────────
def test_it_starts_stops_and_orders_nothing(desk):
    desk.run(60, {"live_premium": None, "exchange_orders": {}})
    desk.stop()
    desk.run(60, silent=True)
    assert desk.out.sent and desk.db.recent_commands() == []
    src = open(trade_watch.__file__, encoding="utf-8").read()
    for word in (".start(", ".stop(", "enqueue_command", "set_algo_fields", "set_mode", "SmartConnect", "placeOrder"):
        assert word not in src, word


def test_the_notifier_runs_it_with_no_phone_set_up(tmp_db, monkeypatch):
    """The alert centre must have it either way. A failure of the watch is said, once a day."""
    for k in ("MERIDIAN_TELEGRAM_BOT_TOKEN", "MERIDIAN_TELEGRAM_CHAT_ID", "MERIDIAN_ALERT_WEBHOOK"):
        monkeypatch.delenv(k, raising=False)
    desk = Desk(tmp_db)
    desk.run(5, {})
    desk.stop()
    tmp_db.add_event("critical", "TRADE LEFT OPEN · the journal copy", source="api", algo_id="og")
    from app import alert_centre

    assert not any("journal copy" in a["title"] for a in alert_centre.collect(tmp_db)), "listed by its reminder alone"

    n = notify.Notifier(tmp_db, fleet=desk)
    seen = []
    monkeypatch.setattr(n.watch, "tick", lambda: seen.append(1) or 0)
    n.tick()
    assert seen == [1]
    monkeypatch.setattr(n.watch, "tick", lambda: 1 / 0)
    n.tick()
    n.tick()
    assert sum("open-trade watch failed" in e["message"] for e in tmp_db.events(limit=50)) == 1


def test_the_alert_centre_says_which_trade_and_what_to_do(desk, monkeypatch):
    from app import alert_centre

    desk.run(30, {})
    desk.stop()
    desk.run(60, silent=True)
    row = next(a for a in alert_centre.collect(desk.db) if a["source"] == "reminders")
    assert row["title"] == "TRADE LEFT OPEN"
    assert CE in row["detail"] and "Angel One app" in row["detail"] and "re-sent 0 times" in row["detail"]


def test_resolving_is_by_the_whole_name(tmp_db):
    for name in ("ganesh", "ganesh (21)", "ganesh (21) (real money)"):
        escalation.record("no_stop", "critical", "NO STOP", f"{name}: no stop", db=tmp_db)
    escalation.record("login", "critical", "LOGIN", "ganesh: gone", db=tmp_db)
    assert len(escalation.resolve(tmp_db, "no_stop", "ganesh")) == 1
    assert {a["text"] for a in escalation.open_alerts(tmp_db)} == {
        "ganesh (21): no stop", "ganesh (21) (real money): no stop", "ganesh: gone"}
    assert len(escalation.resolve(tmp_db, "no_stop", "ganesh (21)")) == 2


# ── after a stop: sold, or only stopped ──────────────────────────────────────
def test_waiting_for_the_sale(desk, monkeypatch):
    monkeypatch.setattr(trade_watch, "SALE_WAIT_SEC", 0.3)
    monkeypatch.setattr(trade_watch, "now_ist", lambda: desk.at)
    assert trade_watch.wait_for_sale(desk.db, "og") is None, "no status, nothing to wait for"
    desk.status({})
    left = trade_watch.wait_for_sale(desk.db, "og")
    assert left["tsym"] == CE and left["real"] and CE in trade_watch.left_open_text(left, True)
    desk.book_sale()
    assert trade_watch.wait_for_sale(desk.db, "og") is None


# ── a program that comes back without its trade (F4, F7) ─────────────────────
def _crash_and_back(desk, position=None, down=10, pid=4343, **over):
    """It dies with a trade open and is started again as a new process, whose status shows ``position``."""
    desk.stop()
    desk.run(down, silent=True)
    desk.sup.state.running, desk.sup.state.pid = True, pid
    desk.run(10, silent=True)                              # it signs in: the last status is still the old run's
    desk.run(60, position, pid=pid, **over)


def test_a_program_that_comes_back_without_its_trade_is_not_all_clear(desk):
    """Its state file was damaged by the crash. It says it holds nothing, the position is still at Angel, and it
    can buy again. The alert about the trade used to be closed with "its status shows no position"."""
    desk.run(60, {})
    _crash_and_back(desk, down=60)
    assert "unmanaged_over" not in desk.out.kinds(), "nothing has been sold: this is no all-clear"
    said = desk.out.sent[-1]
    assert (said.kind, said.level) == ("forgotten", "critical")
    assert CE in said.text and "130 qty" in said.text and "no sale" in said.text and "press Stop" in said.text
    assert desk.open_now() == ["forgotten"], "one reminder for one trade"
    desk.run(600, None, pid=4343)
    assert desk.out.kinds().count("forgotten") == 1

    desk.book_sale()
    desk.run(10, None, pid=4343)
    assert desk.out.kinds()[-1] == "forgotten_over" and desk.open_now() == []


def test_a_quick_restart_is_seen_too(desk):
    """Back within seconds, before the watch had said that the trade was left open."""
    desk.run(60, {})
    _crash_and_back(desk, down=5)
    assert desk.out.kinds()[-1] == "forgotten"


def test_a_program_that_buys_again_after_a_crash_is_said(desk):
    desk.run(60, {})
    _crash_and_back(desk, {"opened_ts": f"{DAY}T11:02:00", "entry": 150.0}, down=5)
    said = desk.out.sent[-1]
    assert (said.kind, said.level) == ("forgotten", "critical")
    assert "more than 130" in said.text and "opened at 11:02" in said.text
    assert desk.open_now() == ["forgotten"]


def test_the_same_trade_shown_again_is_what_should_happen(desk):
    desk.run(60, {})
    _crash_and_back(desk, {}, down=60)
    assert desk.out.kinds() == ["unmanaged", "resumed", "unmanaged_over"]
    assert desk.open_now() == []


def test_a_first_status_written_before_the_state_is_read_is_no_alarm(desk):
    desk.run(60, {})
    desk.stop()
    desk.run(5, silent=True)
    desk.sup.state.running, desk.sup.state.pid = True, 4343
    desk.run(10, None, pid=4343)
    desk.run(120, {}, pid=4343)
    assert [k for k in desk.out.kinds() if k.startswith("forgotten")] == []


def test_a_stop_that_sold_while_it_was_down_is_no_alarm(desk):
    """It comes back, finds its trade sold by the exchange's stop, books it and says it holds nothing."""
    desk.run(60, {})
    desk.stop()
    desk.run(10, silent=True)
    desk.book_sale()
    desk.sup.state.running, desk.sup.state.pid = True, 4343
    desk.run(120, None, pid=4343)
    assert "forgotten" not in desk.out.kinds() and desk.open_now() == []


def test_a_trade_the_same_run_sold_is_never_called_forgotten(desk):
    """The run that held it says it is flat; a sale that never reached the trade log is another matter."""
    desk.run(60, {})
    desk.run(60, None)
    desk.stop()
    desk.run(10, silent=True)
    desk.sup.state.running, desk.sup.state.pid = True, 4343
    desk.run(120, None, pid=4343)
    assert "forgotten" not in desk.out.kinds()


def test_it_is_known_over_a_restart_of_the_server(desk):
    """The program and the desk go down together: that is when a state file is cut off."""
    desk.run(60, {})
    desk.sup.state.running, desk.sup.state.pid = True, 4343
    desk.status(None, pid=4343)                            # it is back, and has said so, before the watch is
    desk.start_watch()
    desk.run(60, None, pid=4343)
    assert desk.out.kinds() == ["forgotten"]


def test_yesterdays_unsold_trade_is_said_the_next_morning_as_a_warning_once(desk):
    desk.run(60, {})
    desk.stop()
    desk.run(60, silent=True)
    assert desk.out.kinds() == ["unmanaged"]
    desk.at = datetime.fromisoformat("2026-12-23T09:05:00")
    desk.sup.state.running, desk.sup.state.pid = True, 5151
    desk.run(120, None, pid=5151)
    said = desk.out.sent[-1]
    assert (said.kind, said.level) == ("forgotten", "warn") and "22 Dec" in said.text
    assert "unmanaged_over" not in desk.out.kinds() and desk.open_now() == []
    desk.stop()
    desk.run(10, silent=True)
    desk.at = datetime.fromisoformat("2026-12-24T09:05:00")
    desk.sup.state.running, desk.sup.state.pid = True, 6161
    desk.run(120, None, pid=6161)
    assert desk.out.kinds().count("forgotten") == 1


def test_todays_trade_is_followed_after_yesterdays_was_said(desk):
    desk.run(60, {})
    desk.stop()
    desk.run(60, silent=True)
    desk.at = datetime.fromisoformat("2026-12-23T10:40:00")
    desk.sup.state.running, desk.sup.state.pid = True, 5151
    desk.run(60, None, pid=5151)
    today = {"opened_ts": "2026-12-23T10:45:00"}
    desk.run(60, today, pid=5151)
    desk.stop()
    desk.run(5, silent=True)
    desk.sup.state.running, desk.sup.state.pid = True, 6161
    desk.run(60, None, pid=6161)
    said = desk.out.sent[-1]
    assert (said.kind, said.level) == ("forgotten", "critical") and "22 Dec" not in said.text


def test_on_paper_a_forgotten_trade_is_a_warning(tmp_db):
    desk = Desk(tmp_db, mode="paper")
    desk.run(60, {})
    _crash_and_back(desk, down=5)
    assert (desk.out.sent[-1].kind, desk.out.sent[-1].level) == ("forgotten", "warn")


def test_a_crash_loop_that_forgot_its_trade_does_not_close_the_alert(desk):
    """Back for ten seconds, holding "nothing", and gone again: "nothing" was taken for a sale on record. The time
    the trade has been missing adds up over the runs, so the second one that does not know of it is enough."""
    desk.run(60, {})
    desk.stop()
    desk.run(60, silent=True)
    assert desk.out.kinds() == ["unmanaged"]
    for pid in (4343, 4344, 4345):
        desk.sup.state.running, desk.sup.state.pid = True, pid
        desk.run(5, silent=True)
        desk.run(10, None, pid=pid)
        desk.stop()
        desk.run(60, silent=True)
    assert desk.out.kinds() == ["unmanaged", "resumed", "forgotten"], "no all-clear, and each thing said once"
    assert desk.open_now() == ["forgotten"]


def test_a_quick_crash_loop_that_forgot_its_trade_is_said(desk):
    desk.run(60, {})
    for pid in (4343, 4344):
        desk.stop()
        desk.run(5, silent=True)
        desk.sup.state.running, desk.sup.state.pid = True, pid
        desk.run(10, None, pid=pid)
    desk.stop()
    desk.run(60, silent=True)
    assert desk.out.kinds() == ["forgotten"] and desk.open_now() == ["forgotten"]


def test_one_short_run_that_forgot_its_trade_leaves_it_open(desk):
    desk.run(60, {})
    desk.stop()
    desk.run(5, silent=True)
    desk.sup.state.running, desk.sup.state.pid = True, 4343
    desk.run(10, None, pid=4343)
    desk.stop()
    desk.run(60, silent=True)
    said = desk.out.sent[-1]
    assert (said.kind, said.level) == ("unmanaged", "critical") and CE in said.text and desk.open_now() == ["unmanaged"]


def test_pressing_stop_as_told_raises_nothing_more(desk):
    desk.run(60, {})
    _crash_and_back(desk, down=5)
    n = len(desk.out.sent)
    desk.stop()
    desk.run(120, silent=True)
    assert len(desk.out.sent) == n and desk.open_now() == ["forgotten"]


def test_dying_after_a_second_buy_names_both_trades(desk):
    other = {"tsym": "NIFTY29DEC2625600CE", "strike": 25600, "opened_ts": f"{DAY}T11:02:00", "qty": 65}
    desk.run(60, {})
    desk.stop()
    desk.run(5, silent=True)
    desk.sup.state.running, desk.sup.state.pid = True, 4343
    desk.run(10, other, pid=4343)
    desk.stop()
    desk.run(60, silent=True)
    said = desk.out.sent[-1]
    assert (said.kind, said.level) == ("unmanaged", "critical")
    assert "NIFTY29DEC2625600CE (65 qty)" in said.text and f"{CE} (130 qty)" in said.text


@pytest.mark.parametrize(("was", "now", "level"), [("paper", "live", None), ("live", "paper", "critical")])
def test_a_trade_left_behind_by_a_change_between_paper_and_real_money(tmp_db, was, now, level):
    """The two keep separate records. A paper trade left behind is no real position; a real one still is."""
    desk = Desk(tmp_db, mode=was)
    desk.run(60, {})
    desk.stop()
    desk.run(5, silent=True)
    desk.mode = desk.sup.state.mode = now
    desk.sup.state.running, desk.sup.state.pid = True, 4343
    desk.run(120, None, pid=4343)
    said = [(m.kind, m.level) for m in desk.out.sent if m.kind == "forgotten"]
    assert said == ([("forgotten", level)] if level else [])
