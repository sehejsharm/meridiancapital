"""The research recorder: ticks from the program's own status, execution quality,
the exit rule sets on recorded trades, and the trade page's payload."""

from __future__ import annotations

import gzip
import json

import pytest

from app import exit_rules, research
from tests.test_desk import auth, client  # noqa: F401  (fixtures)

DAY = "2026-11-11"
TSYM = "NIFTY17NOV2625500CE"


def snap(ts, premium, peak=0.0, stop=82.5, opened=f"{DAY}T10:30:00", spot=25510.0):
    return {"ts": ts, "signal": {"spot": spot}, "position": {
        "tsym": TSYM, "side": "CE", "strike": 25500, "expiry": "2026-11-17", "opened_ts": opened,
        "entry_premium": 150.0, "live_premium": premium, "peak_pct": peak, "stop_price": stop, "qty": 65}}


def add_trade(db, *, exit_prem=158.0, exit_ts=f"{DAY}T10:34:20", mode="live", reason="TRAIL"):
    return db.add_trade({
        "entry_ts": f"{DAY}T10:30:00", "exit_ts": exit_ts, "session_date": DAY, "mode": mode, "side": "CE",
        "strike": 25500, "expiry": "2026-11-17", "tsym": TSYM, "lots": 1, "qty": 65, "entry_prem": 150.0,
        "exit_prem": exit_prem, "gross": (exit_prem - 150.0) * 65, "charges": 70.0,
        "net": (exit_prem - 150.0) * 65 - 70.0, "reason": reason, "algo_id": "og"})


def record_path(db):
    rec = research.TickRecorder(db)
    # Bought at 150. Up to 190 by 10:33 (+26.7%, so the stop trails to 160), then 159 at 10:34:15:
    # through the stop, and the program sells (filled at 158.00 at 10:34:20).
    feed = [("10:30:05", 150.5, 0.3, 82.5), ("10:30:10", 151.0, 0.7, 82.5), ("10:31:02", 158.0, 5.3, 82.5),
            ("10:32:30", 181.0, 20.7, 151.0), ("10:33:10", 190.0, 26.7, 160.0), ("10:34:15", 159.0, 26.7, 160.0)]
    t = 1000.0
    for hms, prem, peak, stop in feed:
        t += 40.0
        assert rec.record("og", snap(f"{DAY}T{hms}", prem, peak, stop), "live", t)
    return rec


def keep_candles(db, bars, traded=True):
    folder = research.folder(db)
    folder.mkdir(parents=True, exist_ok=True)
    with gzip.open(folder / f"candles-{DAY}.json.gz", "wt") as fh:
        json.dump({"day": DAY, "index": [["10:30", 25500, 25520, 25490, 25510]],
                   "contracts": [{"tsym": TSYM, "token": "1", "expiry": "2026-11-17", "strike": 25500,
                                  "right": "CE", "dte": 6, "traded": traded, "bars": bars}]}, fh)


# ── recording ────────────────────────────────────────────────────────────────

def test_ticks_are_kept_while_a_position_is_open_and_not_more_often_than_needed(tmp_db):
    rec = research.TickRecorder(tmp_db)
    assert rec.record("og", {"ts": f"{DAY}T10:29:00", "position": None}, "live", 0.0) is False
    assert rec.record("og", snap(f"{DAY}T10:30:05", 150.5), "live", 100.0) is True
    assert rec.record("og", snap(f"{DAY}T10:30:10", 150.6), "live", 105.0) is False     # 5 s later, nothing new
    assert rec.record("og", snap(f"{DAY}T10:30:20", 150.7), "live", 116.0) is True      # 15 s gone
    assert rec.record("og", snap(f"{DAY}T10:30:25", 153.0, peak=2.0), "live", 121.0) is True   # a new best price
    assert rec.record("og", snap(f"{DAY}T10:30:30", 153.0, peak=2.0, stop=150.0), "live", 126.0) is True  # the stop moved
    assert rec.record("og", snap(f"{DAY}T10:31:00", 153.0, peak=2.0, stop=150.0), "live", 131.0) is True  # a new minute
    assert rec.record("og", snap(f"{DAY}T10:31:00", 153.0, peak=2.0, stop=150.0), "live", 200.0) is False  # same status again
    rows = tmp_db.ticks("og", f"{DAY}T10:30:00")
    assert [r["premium"] for r in rows] == [150.5, 150.7, 153.0, 153.0, 153.0]
    assert rows[0]["mode"] == "live" and rows[0]["entry"] == 150.0 and rows[0]["spot"] == 25510.0
    assert rows[0]["session_date"] == DAY and rows[0]["tsym"] == TSYM


def test_the_minute_close_is_the_last_reading_of_the_minute(tmp_db):
    record_path(tmp_db)
    ticks = tmp_db.ticks("og", f"{DAY}T10:30:00")
    assert research.minute_closes(ticks) == [("10:30", 151.0), ("10:31", 158.0), ("10:32", 181.0),
                                             ("10:33", 190.0), ("10:34", 159.0)]


# ── execution quality ────────────────────────────────────────────────────────

def test_the_exit_fill_is_measured_against_the_last_price_seen(tmp_db):
    record_path(tmp_db)
    add_trade(tmp_db)
    trade = tmp_db.trades(limit=1)[0]
    e = research.execution(tmp_db, trade)
    # Last reading before the 10:34:20 sale was 159.00 at 10:34:15; sold at 158.00: 1.00 x 65 = Rs 65 worse.
    assert (e["last_seen"], e["last_seen_time"], e["stop_then"]) == (159.0, "10:34:15", 160.0)
    assert (e["vs_last_seen"], e["vs_last_seen_rs"]) == (-1.0, -65.0)
    assert e["minute_close"] is None and e["vs_minute_close_rs"] is None     # no candles kept that day


def test_with_candles_kept_the_fill_is_also_measured_against_the_minutes_close(tmp_db):
    record_path(tmp_db)
    add_trade(tmp_db)
    keep_candles(tmp_db, [["10:30", 149, 152, 148, 150.4, 900], ["10:34", 189, 190, 156, 157.2, 1200]])
    e = research.execution(tmp_db, tmp_db.trades(limit=1)[0])
    assert e["minute_close"] == 157.2
    assert (e["vs_minute_close"], e["vs_minute_close_rs"]) == (0.8, 52.0)      # sold 0.80 above the 10:34 close
    # Bought at 150.00 in a minute that closed at 150.40: 0.40 x 65 = Rs 26 better than the close.
    assert (e["entry_minute_close"], e["entry_vs_minute_close_rs"]) == (150.4, 26.0)


def test_the_execution_report_totals_only_what_was_recorded(tmp_db):
    record_path(tmp_db)
    add_trade(tmp_db)
    tmp_db.add_trade({"entry_ts": "2026-10-01T11:00:00", "exit_ts": "2026-10-01T12:00:00", "session_date": "2026-10-01",
                      "mode": "live", "tsym": "NIFTY06OCT2625000PE", "qty": 65, "entry_prem": 100.0,
                      "exit_prem": 120.0, "net": 1230.0, "reason": "EOD", "algo_id": "og"})   # before recording began
    rep = research.execution_report(tmp_db, tmp_db.trades(limit=10))
    assert rep["exit_vs_last_seen"] == {"trades": 1, "total_rs": -65.0, "average_rs": -65.0}
    assert rep["trades_without_a_path"] == 1
    assert rep["by_reason"] == [{"reason": "TRAIL", "trades": 1, "average_rs": -65.0, "total_rs": -65.0}]


# ── the rule sets on recorded trades ─────────────────────────────────────────

def full_day():
    """Entry 150 at 10:30. Up to 190 by 10:33 (+26.7%: the stop trails to 160), 157.20 at the 10:34
    close (through it), then on to 215 by 13:35 and 300 by 14:30, closing 280 at 15:09."""
    bars = [["10:30", 149, 152, 148, 150.4, 0], ["10:31", 0, 0, 0, 158.0, 0], ["10:32", 0, 0, 0, 181.0, 0],
            ["10:33", 0, 0, 0, 190.0, 0], ["10:34", 0, 0, 0, 157.2, 0], ["13:35", 0, 0, 0, 215.0, 0],
            ["14:30", 0, 0, 0, 300.0, 0], ["15:09", 0, 0, 0, 280.0, 0], ["15:20", 0, 0, 0, 275.0, 0]]
    return bars


def test_a_path_that_stops_at_the_live_exit_cannot_judge_a_rule_still_holding(tmp_db):
    record_path(tmp_db)
    add_trade(tmp_db)
    r = research.rules_on_trade(tmp_db, tmp_db.trades(limit=1)[0])
    assert r["path"] == {"source": "the program's own readings", "complete": False, "minutes": 4}
    # Every rule set here sells at 10:34 (stop at 160 after the 190 peak, 159 is through it): decided.
    for name in ("v8", "v9", "v10"):
        assert (r["rules"][name]["exit_time"], r["rules"][name]["exit"], r["rules"][name]["decided"]) == ("10:34", 159.0, True)
    # A rule set still holding when the recorded path ends has no answer yet.
    wide = exit_rules.RuleSet("wide", stop=0.45, arm=0.60, trail_from=0.60, trail=0.20)
    undecided = research.rules_on_trade(tmp_db, tmp_db.trades(limit=1)[0], rulesets=(wide,))["rules"]["wide"]
    assert undecided["reason"] == "EOD" and undecided["decided"] is False


def test_with_the_days_candles_every_rule_set_is_replayed_to_its_own_exit(tmp_db):
    add_trade(tmp_db)
    keep_candles(tmp_db, full_day())
    r = research.rules_on_trade(tmp_db, tmp_db.trades(limit=1)[0])
    assert r["path"]["source"] == "Angel one-minute candles" and r["path"]["complete"] is True
    assert r["path"]["minutes"] == 7                                  # after the entry minute, to 15:09
    assert r["rules"]["v10"]["exit_time"] == "10:34" and r["rules"]["v10"]["reason"] == "TRAIL"
    assert r["rules"]["v10"]["exit"] == 157.2
    assert r["actual"] == {"exit": 158.0, "reason": "TRAIL", "exit_time": "10:34", "net": 450.0}
    # With the whole day on record, a rule set that would have held on is replayed to its own exit:
    wide = exit_rules.RuleSet("wide", stop=0.45, arm=0.60, trail_from=0.60, trail=0.20)
    held = research.rules_on_trade(tmp_db, tmp_db.trades(limit=1)[0], rulesets=(wide,))["rules"]["wide"]
    # 300 at 14:30 is +100%: the stop trails to +80% (270); 280 at 15:09 is above it, so it closes there.
    assert (held["exit_time"], held["exit"], held["reason"], held["decided"]) == ("15:09", 280.0, "EOD", True)


def test_rule_sets_are_totalled_on_the_same_trades_only(tmp_db):
    add_trade(tmp_db)
    keep_candles(tmp_db, full_day())
    rep = research.rules_report(tmp_db, tmp_db.trades(limit=10))
    assert rep["rules"] == [rs.name for rs in exit_rules.STANDARD]
    assert rep["comparable_trades"] == 1 and rep["enough"] is False and rep["actual_net"] == 450.0
    # (157.20 - 150) x 65 = 468.00 gross. Charges: 40 brokerage; exchange 19,968 x 0.0003503 = 6.9948;
    # SEBI 0.0200; stamp 0.2925; STT 15.3270; GST 18% of 47.0148 = 8.4627: 71.10. Net 396.90.
    assert rep["totals"]["v9"] == {"net": 396.9, "wins": 1}
    assert rep["totals"]["v8"] == rep["totals"]["v10"] == rep["totals"]["v9"]


def test_a_trade_with_no_path_is_listed_and_not_counted(tmp_db):
    add_trade(tmp_db)
    rep = research.rules_report(tmp_db, tmp_db.trades(limit=10))
    assert rep["trades"] == 1 and rep["recorded_trades"] == 0 and rep["comparable_trades"] == 0
    assert rep["rows"][0]["rules"] == {}


# ── v18's exits against today's ──────────────────────────────────────────────

V18 = exit_rules.V18.name


def sold(db, day, reason, net, *, exit_prem=141.0, qty=65):
    """A trade bought at 150.00 at 10:30 and sold at 10:41."""
    return db.add_trade({
        "entry_ts": f"{day}T10:30:00", "exit_ts": f"{day}T10:41:05", "session_date": day, "mode": "live", "side": "CE",
        "strike": 25500, "expiry": "2026-11-17", "tsym": TSYM, "lots": qty // 65, "qty": qty, "entry_prem": 150.0,
        "exit_prem": exit_prem, "net": net, "reason": reason, "algo_id": "og"})


def recovering_day():
    """140.50 at 10:41 (-6.3%), where a loss-cutting exit sells. Then 186 at 12:00 (+24%) and 215 at 13:30 (+43.3%)."""
    return [["10:30", 0, 0, 0, 150.4, 0], ["10:31", 0, 0, 0, 148.0, 0], ["10:41", 0, 0, 0, 140.5, 0],
            ["12:00", 0, 0, 0, 186.0, 0], ["13:30", 0, 0, 0, 215.0, 0], ["15:09", 0, 0, 0, 190.0, 0]]


def test_a_loss_cutting_exit_is_held_against_holding_on_with_v18(tmp_db):
    keep_candles(tmp_db, recovering_day())
    sold(tmp_db, "2026-11-09", "STOP", -3000.0, exit_prem=105.0)      # before the first of them: not counted
    sold(tmp_db, DAY, "FAILED_BRK", -655.0)
    sold(tmp_db, "2026-11-12", "TRAIL", 900.0, exit_prem=165.0)       # both rule sets sell here: no difference
    sold(tmp_db, "2026-11-13", "MANUAL", 500.0, exit_prem=159.0)      # closed by hand: says nothing about either
    sold(tmp_db, "2026-11-16", "PDAY_LOST", -500.0, exit_prem=143.0)  # no prices kept that day: no answer
    got = research.rules_report(tmp_db, tmp_db.trades(limit=10))["loss_exits"]
    # v18 holds: 140.50 is above its stop (105.00). At 13:30, 180 minutes in, its take-profit switches on and sells at
    # +40%: 210.00. (210 - 150) x 65 = 3,900.00 gross. Charges: 40 brokerage; exchange 23,400 x 0.0003503 = 8.1970;
    # SEBI 0.0234; stamp 0.2925; STT 13,650 x 0.0015 = 20.4750; GST 18% of 48.2204 = 8.6797: 77.67. Net 3,822.33.
    assert got == {"since": DAY, "trades": 2, "sold": 1, "no_path": 1, "as_sold": -655.0, "held_on": 3822.33,
                   "difference": 4477.33, "v18_better": 1, "needed": 280, "enough": False}


def test_holding_on_can_also_be_worse_and_two_lots_count_twice(tmp_db):
    # After the 10:41 sale the price goes on down: v18's own stop, 30% under the 150.00 paid, sells at the 11:15 close.
    keep_candles(tmp_db, [["10:41", 0, 0, 0, 140.5, 0], ["11:15", 0, 0, 0, 104.0, 0], ["15:09", 0, 0, 0, 200.0, 0]])
    sold(tmp_db, DAY, "REVERSE_BRK", -1260.0, qty=130)
    rep = research.rules_report(tmp_db, tmp_db.trades(limit=10))
    held = rep["rows"][0]["rules"][V18]
    assert (held["exit_time"], held["exit"], held["reason"]) == ("11:15", 104.0, "STOP")
    # (104 - 150) x 130 = -5,980.00 gross. Charges: 40 brokerage; exchange 33,020 x 0.0003503 = 11.5669; SEBI 0.0330;
    # stamp 0.5850; STT 13,520 x 0.0015 = 20.2800; GST 18% of 51.5999 = 9.2880: 81.75. Net -6,061.75.
    assert (rep["loss_exits"]["held_on"], rep["loss_exits"]["difference"]) == (-6061.75, -4801.75)
    assert rep["loss_exits"]["v18_better"] == 0


def test_until_one_of_them_sells_there_is_nothing_to_compare(tmp_db):
    add_trade(tmp_db)
    keep_candles(tmp_db, full_day())
    got = research.rules_report(tmp_db, tmp_db.trades(limit=10))["loss_exits"]
    assert (got["since"], got["trades"], got["sold"], got["no_path"], got["difference"]) == (None, 0, 0, 0, 0.0)


def test_v18_does_not_change_which_trades_the_other_rule_sets_are_counted_on(tmp_db):
    # The recorded path stops at the live exit (159.00 after a 190.00 peak). v8 to v10 sell there; v18's wider early
    # trail would still be holding, so it has no answer. The others keep theirs.
    record_path(tmp_db)
    add_trade(tmp_db)
    rep = research.rules_report(tmp_db, tmp_db.trades(limit=10))
    assert rep["rows"][0]["rules"][V18]["decided"] is False
    assert rep["comparable_trades"] == 1 and rep["rules"] == ["v8", "v9", "v10", exit_rules.ARM25.name]


# ── export and the trade page ────────────────────────────────────────────────

def test_the_tick_export_is_one_row_a_reading(tmp_db):
    record_path(tmp_db)
    rows = research.ticks_csv(tmp_db, DAY, DAY).splitlines()
    assert rows[0].split(",") == list(research.TICK_COLUMNS)
    assert len(rows) == 7
    first = dict(zip(research.TICK_COLUMNS, rows[1].split(",")))
    assert first["premium"] == "150.5" and first["gain_pct"] == "0.33" and first["tsym"] == TSYM
    assert research.ticks_csv(tmp_db, "2026-01-01", "2026-01-02").strip() == ",".join(research.TICK_COLUMNS)


def test_the_summary_counts_what_is_on_record(tmp_db):
    assert research.summary(tmp_db)["paths"] == 0
    record_path(tmp_db)
    keep_candles(tmp_db, full_day())
    s = research.summary(tmp_db)
    assert (s["paths"], s["real_money_paths"], s["ticks"], s["candle_days"]) == (1, 1, 6, 1)
    assert s["first_candle_day"] == s["last_candle_day"] == DAY


def test_the_trade_page_has_the_path_the_journal_and_the_order_ids(client, auth):  # noqa: F811
    from app.deps import ctx

    db = ctx().db
    db.upsert_algo("og", "ganesh kavach")
    record_path(db)
    trade_id = add_trade(db)
    keep_candles(db, full_day())
    db.kv_set(f"angel:fills:{DAY}", [
        {"tsym": TSYM, "side": "BUY", "qty": 65, "price": 150.0, "time": "10:30:01", "order_id": "251111000111"},
        {"tsym": "NIFTY17NOV2625400PE", "side": "BUY", "qty": 65, "price": 90.0, "order_id": "999"}])
    eid = db.add_event("ok", "[10:30:01] ENTER BUY CE 25500 x1 lot @ 150.00", source="program", algo_id="og")
    with db.conn() as c:
        c.execute("UPDATE events SET ts = ? WHERE id = ?", (f"{DAY}T10:30:01", eid))
    assert client.get(f"/api/trades/{trade_id}/detail").status_code == 401
    d = client.get(f"/api/trades/{trade_id}/detail", headers=auth).json()
    assert d["trade"]["id"] == trade_id and d["algo_name"] == "ganesh kavach"
    assert d["tick_count"] == 6 and d["ticks"][0]["premium"] == 150.5
    assert d["bars"][0][0] == "10:30" and d["bars_source"].startswith("Angel")
    assert [f["order_id"] for f in d["fills"]] == ["251111000111"]          # this contract's only
    assert [e["message"] for e in d["events"]] == ["[10:30:01] ENTER BUY CE 25500 x1 lot @ 150.00"]
    assert d["execution"]["vs_last_seen_rs"] == -65.0
    assert set(d["rules"]["rules"]) == {rs.name for rs in (*exit_rules.STANDARD, exit_rules.V18)}
    assert client.get("/api/trades/999999/detail", headers=auth).status_code == 404


def test_the_research_endpoints_answer_and_export(client, auth):  # noqa: F811
    from app.deps import ctx

    db = ctx().db
    record_path(db)
    add_trade(db)
    assert client.get("/api/research", headers=auth).json()["paths"] == 1
    assert client.get("/api/research/execution", headers=auth).json()["exit_vs_last_seen"]["trades"] == 1
    assert client.get("/api/research/rules", headers=auth).json()["trades"] == 1
    assert client.get("/api/research/rules?mode=paper", headers=auth).json()["trades"] == 0
    r = client.get(f"/api/research/ticks.csv?from={DAY}&to={DAY}", headers=auth)
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and TSYM in r.text
    assert client.get(f"/api/research/ticks.csv?from={DAY}&to=2026-01-01", headers=auth).status_code == 400
    assert client.get(f"/api/research/candles.csv?day={DAY}", headers=auth).status_code == 404
    keep_candles(db, full_day())
    body = client.get(f"/api/research/candles.csv?day={DAY}", headers=auth).text
    assert body.splitlines()[0].startswith("day,tsym,expiry,strike,right,dte,traded,minute")
    assert f"{DAY},{TSYM},2026-11-17,25500,CE,6,yes,10:31" in body


def test_the_open_position_carries_what_its_exit_will_do_next(tmp_db):
    from app.program_output import ProgramOutput

    out = ProgramOutput(tmp_db, fleet=None)
    tmp_db.upsert_algo("og", "ganesh kavach")
    for line in ("PROFIT LADDER (per trade):", "  take-profit: no all-day target", "  break-even : at +20% gain, stop moves to entry",
                 "  trail      : past +20% gain, stop rides 20% of entry behind the peak",
                 "  late TP    : from 180 min after entry, sell at +40% or better",
                 "  runner lock: past +90% gain, stop rides 10% behind peak", "  hard stop  : -45% of premium"):
        tmp_db.add_event("info", line, source="program", algo_id="og")
    s = {"position": {"entry_premium": 200.0, "peak_pct": 35.0, "hold_min": 200.0}}
    out._attach_exit_plan(tmp_db.algo("og"), 4242, s)
    plan = s["position"]["exit_plan"]
    assert plan["stage"] == "trailing" and plan["stop_price"] == 230.0
    assert plan["next"]["key"] == "runner" and plan["late_tp"]["on"] is True
    # A program whose settings cannot be read gets no plan rather than a guess.
    tmp_db.upsert_algo("other", "other")
    s2 = {"position": {"entry_premium": 200.0, "peak_pct": 35.0, "hold_min": 10.0}}
    out._attach_exit_plan(tmp_db.algo("other"), 1, s2)
    assert "exit_plan" not in s2["position"]


def test_the_open_position_carries_v20s_nifty_lines_from_the_programs_enter_line(tmp_db):
    from app.program_output import ProgramOutput

    out = ProgramOutput(tmp_db, fleet=None)
    tmp_db.upsert_algo("og", "ganesh kavach")
    for line in ("PROFIT LADDER (per trade):", "  break-even : at +20% gain, stop moves to entry",
                 "  trail      : past +20% gain, stop rides 20% of entry behind the peak", "  hard stop  : -30% of premium",
                 "  failed brk : v19: sell when NIFTY closes back past the channel's far edge, or 1 x IV-sigma x sqrt(min held) "
                 "against the breakout level",
                 "  prev day   : v20: sell when NIFTY closes back within 0.2 x the 60-min expected move of the previous "
                 "session's high (call) / low (put) it broke past, from 5 min held",
                 "[10:43:04] ENTER BUY PE 26000 (ITM) x1 lot (65 qty, lot 65) @ 213.00 fill (LTP 212.85)  spot 25908  "
                 "exp 2026-12-15  channel [25914..26037]  prev-day level 25960 (buffer 16pt)"):
        tmp_db.add_event("info", line, source="program", algo_id="og")
    day = tmp_db.events(limit=1, algo_id="og")[0]["ts"][:10]
    pos = {"entry_premium": 213.0, "peak_pct": 5.0, "hold_min": 20.0, "side": "PE", "strike": 26000,
           "expiry": "2026-12-15", "opened_ts": f"{day}T10:43:04", "tsym": "NIFTY15DEC2626000PE",
           "spot_entry": 25908.0, "index_move_pts": 10.0}
    s = {"position": dict(pos)}
    out._attach_exit_plan(tmp_db.algo("og"), 4242, s)
    nifty = s["position"]["exit_plan"]["nifty"]
    lines = {x["key"]: x for x in nifty["lines"]}
    assert nifty["spot"] == 25898.0 and set(lines) == {"reverse_breakout", "failed_breakout", "previous_day"}
    assert lines["previous_day"]["level"] == 25944.0 and lines["previous_day"]["room"] == 46.0
    assert lines["reverse_breakout"]["level"] == 26037.0 and nifty["nearest"] == "previous_day"
    # A trade whose ENTER line is not in the journal shows the premium ladder only.
    s2 = {"position": {**pos, "strike": 25000, "tsym": "OTHER"}}
    out._attach_exit_plan(tmp_db.algo("og"), 4242, s2)
    assert "exit_plan" in s2["position"] and "nifty" not in s2["position"]["exit_plan"]


def test_the_charge_model_has_the_tax_in_force():
    # 150 -> 166 on 65: 40 + 7.1952 + 0.0205 + 0.2925 + 16.1850 (0.15% of 10,790) + 8.4988 = 72.19
    assert pytest.approx(exit_rules.charges(150.0, 166.0), abs=0.005) == 72.19


def test_the_expectation_is_stored_and_returns_the_real_money_trades_since_its_date(client, auth):  # noqa: F811
    from app.deps import ctx

    db = ctx().db
    add_trade(db)                                              # real money, today, +450.00
    add_trade(db, mode="paper", exit_ts=f"{DAY}T10:40:00")     # paper: not counted
    assert client.get("/api/research/expectation", headers=auth).json() == {
        "expectation": None, "trades": [], "by_hand": {"trades": 0, "net": 0.0}}
    bad = client.post("/api/research/expectation", headers=auth, json={"mean": 290, "sd": 10, "since": DAY})
    assert bad.status_code == 422                              # a spread that small is a typing slip
    r = client.post("/api/research/expectation", headers=auth,
                    json={"mean": 290, "sd": 3450, "since": DAY, "label": "v12 backtest"}).json()
    assert r["expectation"]["mean"] == 290 and r["expectation"]["label"] == "v12 backtest"
    assert r["trades"] == [{"day": DAY, "net": 450.0, "lots": 1}]
    assert any(a["action"] == "research.expectation" for a in db.audit_tail(5))
    assert client.post("/api/research/expectation", json={"mean": 1, "sd": 100, "since": DAY}).status_code == 401


def test_the_quarterly_study_reads_and_changes_nothing(client, auth):  # noqa: F811
    from datetime import date

    from app import quarterly
    from app.deps import ctx

    db = ctx().db
    assert quarterly.last_quarter(date(2026, 11, 16)) == ("2026-07-01", "2026-09-30")
    assert quarterly.last_quarter(date(2026, 2, 3)) == ("2025-10-01", "2025-12-31")
    add_trade(db)                                               # real money, +450.00
    client.post("/api/research/expectation", headers=auth, json={"mean": 300, "sd": 3000, "since": DAY, "label": "v12"})
    before = (len(db.trades(limit=100)), len(db.audit_tail(100)))
    text = quarterly.study_text(db, DAY, DAY)
    assert "Trades 1, won 1 (100%), net +Rs 450" in text
    assert "4. Against the backtest" in text and "too few trades to judge" in text
    assert "Live +Rs 450; the backtest expects +Rs 300; luck allows -Rs 5,700 to +Rs 6,300" in text
    assert "No closed trade in this period." in quarterly.study_text(db, "2020-01-01", "2020-03-31")
    assert (len(db.trades(limit=100)), len(db.audit_tail(100))) == before


def test_the_reports_read_a_reduced_path_that_gives_the_same_answers_and_is_kept_for_settled_trades(client, auth):  # noqa: F811
    from app.deps import ctx

    db = ctx().db
    tid = add_trade(db)
    record_path(db)
    t = ledger_row(db, tid)
    full = research.trade_ticks(db, t)
    lean = research.lean_ticks(db, t)
    assert len(lean) <= len(full) and lean
    assert research.path(db, t, ticks=full) == research.path(db, t)
    assert research.execution(db, t, ticks=full) == research.execution(db, t)
    # A trade from an earlier day is settled: its reduced path is served from memory, not the database.
    calls = []
    real = db.tick_path
    db.tick_path = lambda *a: calls.append(a) or real(*a)
    try:
        research.lean_ticks(db, t)
        research.lean_ticks(db, t)
    finally:
        db.tick_path = real
    assert len(calls) <= 1
    # The program's opening time a few seconds off the trade log's entry is still matched, once per report.
    shifted = {**t, "entry_ts": t["entry_ts"][:16] + ":07"}
    assert research.lean_ticks(db, shifted, research.opened_index(db))


def ledger_row(db, tid):
    from app import ledger

    return ledger.reconcile(db, [db.trade_by_id(tid)])[0]


def test_the_recorded_paths_summary_is_kept_until_a_tick_arrives(tmp_db):
    """The grouping over every tick is cached; a new tick (or a removed one) is seen at once."""
    def tick(i, opened):
        tmp_db.add_tick({"ts": f"2026-11-25T10:{20 + i:02d}:00", "session_date": "2026-11-25", "algo_id": "og",
                         "mode": "live", "tsym": "NIFTY01DEC2625700CE", "side": "CE", "strike": 25700,
                         "expiry": "2026-12-01", "opened_ts": opened, "entry": 298.45, "premium": 300.0 + i,
                         "peak_pct": 0.0, "stop_price": 208.9, "spot": 25800.0})
    tick(0, "2026-11-25T10:19:05")
    tick(1, "2026-11-25T10:19:05")
    first = tmp_db.tick_trades(limit=4000)
    assert [r["ticks"] for r in first] == [2]
    first[0]["ticks"] = 999                                     # a caller's change does not leak into the cache
    assert tmp_db.tick_trades(limit=4000)[0]["ticks"] == 2
    tick(2, "2026-11-25T10:19:05")
    tick(3, "2026-11-26T11:00:00")
    again = {r["opened_ts"]: r["ticks"] for r in tmp_db.tick_trades(limit=4000)}
    assert again == {"2026-11-25T10:19:05": 3, "2026-11-26T11:00:00": 1}
    with tmp_db.conn() as c:
        c.execute("DELETE FROM position_ticks WHERE id = (SELECT MIN(id) FROM position_ticks)")
    assert {r["opened_ts"]: r["ticks"] for r in tmp_db.tick_trades(limit=4000)}["2026-11-25T10:19:05"] == 2


def _day(db, contracts, separators=(",", ":"), index=None):
    folder = research.folder(db)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"candles-{DAY}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump({"day": DAY, "index": index or [["10:30", 25500, 25520, 25490, 25510]],
                   "contracts": [{"tsym": t, "token": "1", "traded": t == TSYM, "bars": b} for t, b in contracts]},
                  fh, separators=separators)
    return path


@pytest.mark.parametrize("separators", [(",", ":"), (", ", ": "), (",", " : ")])
def test_one_contract_is_taken_out_of_a_kept_day_exactly_as_the_whole_day_has_it(tmp_db, separators):
    """Written by the after-close job, by a plain json.dump, or in a way nobody has thought of (then read in full)."""
    bars = [["10:30", 150.0, 152.0, 149.0, 151.0, 650], ["10:31", 151.0, 158.5, 150.5, 158.0, 1300]]
    near = [["10:30", 1.0, 1.0, 1.0, 1.0, 65]]
    _day(tmp_db, [(TSYM[:-2] + "PE", near), (TSYM + "X", near), (TSYM, bars), ("EMPTY", [])], separators)
    whole = research.candles(tmp_db, DAY)
    for name in (TSYM, TSYM.lower(), TSYM + "X", TSYM[:-2] + "PE", "EMPTY", "NOT THERE", 'odd"name', None):
        assert research.contract_day(tmp_db, DAY, name) == research.contract_bars(whole, name), name
        kept = research.closes(tmp_db, DAY, name)
        full = research.contract_bars(whole, name)
        assert (list(zip(*kept, strict=True)) if kept else None) == ([(b[0], b[4]) for b in full] if full else None), name
    assert research.index_day(tmp_db, DAY) == whole["index"]
    assert research.closes(tmp_db, "2026-01-01", TSYM) is None and research.index_day(tmp_db, "2026-01-01") == []


def test_a_kept_day_is_read_once_and_again_only_when_its_file_changes(tmp_db, monkeypatch):
    _day(tmp_db, [(TSYM, [["10:31", 1, 1, 1, 158.0, 65]])])
    read = []
    real = research._day_text
    monkeypatch.setattr(research, "_day_text", lambda db, day: read.append(day) or real(db, day))
    for _ in range(3):
        assert list(research.closes(tmp_db, DAY, TSYM)[1]) == [158.0]
        assert research.index_day(tmp_db, DAY)[0][4] == 25510
        assert research.closes(tmp_db, DAY, "NOT THERE") is None
    assert len(read) == 3, "one read for the contract, one for the index, one to see that the third is not in it"
    _day(tmp_db, [(TSYM, [["10:31", 1, 1, 1, 158.0, 65], ["10:32", 1, 1, 1, 160.5, 65]])], index=[["10:30", 1, 1, 1, 2]])
    assert list(research.closes(tmp_db, DAY, TSYM)[1]) == [158.0, 160.5] and research.index_day(tmp_db, DAY)[0][4] == 2


def test_a_damaged_file_of_a_day_is_no_file(tmp_db):
    path = _day(tmp_db, [(TSYM, [["10:31", 1, 1, 1, 158.0 + i, 65] for i in range(400)])])
    good = path.read_bytes()
    for n, bad in enumerate((good[:-20], good[:60] + bytes(40) + good[100:], b"", b"not gzip", gzip.compress(b'{"contracts": [{"tsym"'),
                             gzip.compress(b"[1, 2]"), gzip.compress(b"\xff\xfe"))):
        path.write_bytes(bad)
        assert research.candles(tmp_db, DAY) is None, n
        assert research.contract_day(tmp_db, DAY, TSYM) is None and research.closes(tmp_db, DAY, TSYM) is None, n
        assert research.index_day(tmp_db, DAY) == [], n


def test_a_report_on_many_days_never_holds_a_whole_day_and_replays_a_trade_once(tmp_db, monkeypatch):
    """Every kept day used to be read in full by both Analytics reports and held until they were done: 185 MB for 35
    days, over 1.2 GB for a year, on a server with 1 GB."""
    add_trade(tmp_db)
    mins = [f"{h:02d}:{m:02d}" for h in range(9, 16) for m in range(60) if "09:15" <= f"{h:02d}:{m:02d}" <= "15:29"]
    _day(tmp_db, [(TSYM, [[m, 1, 1, 1, 150.0 + (i % 40), 65] for i, m in enumerate(mins)])])
    monkeypatch.setattr(research, "candles", lambda *_: pytest.fail("read a day in full"))
    replayed = []
    real = exit_rules.replay
    monkeypatch.setattr(exit_rules, "replay", lambda rs, *a: replayed.append(rs.name) or real(rs, *a))
    trades = tmp_db.trades()
    first = research.rules_report(tmp_db, trades)
    once = len(replayed)
    first["rows"][0]["rules"][first["rules"][0]]["net"] = -1.0          # a caller's change does not reach the next one
    again = research.rules_report(tmp_db, trades)
    assert once == len(exit_rules.STANDARD) + 1 and len(replayed) == once
    assert again["rows"][0]["rules"][again["rules"][0]]["net"] != -1.0
    assert research.execution_report(tmp_db, trades)["rows"][0]["minute_close"] is not None
    # One price of the path is another: every rule is played again on it.
    bars = [[m, 1, 1, 1, 150.0 + (i % 40), 65] for i, m in enumerate(mins)]
    bars[77][4] = 400.0                                                  # 10:32, while every rule still holds
    _day(tmp_db, [(TSYM, bars)])
    changed = research.rules_report(tmp_db, trades)
    assert len(replayed) == 2 * once and changed["rows"] != again["rows"]
    for r in changed["rows"][0]["rules"].values():
        assert set(r) >= {"rule", "exit", "exit_time", "reason", "net", "decided"}
