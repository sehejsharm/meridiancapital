"""A trade whose lots are bought at two prices: Ganesh Kavach v25 buys 1 lot, and 3 more when it is up 18%.

The status file's `entry` is then the average paid, so the open P&L is right, while the program's rules go on counting
from the first price (`rule_entry`). Read with the average alone, the exit card put the stop and every step at the wrong
price, the NIFTY exits were worked out from a premium nobody paid in the entry minute, both buys lost their trade in the
slippage report (and a paper buy was counted as a real one), and a bought-at-the-average trade was replayed from the
entry minute on."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app import exit_rules, notify, program_config, program_status, research, slippage, trade_greeks
from shared import event_types
from tests.test_program_config import V21_BLOCK, V21_LADDER_LINE, V21_SOURCE, register

DAY = "2026-12-22"
TSYM = "NIFTY29DEC2625500CE"
ENTER = ("[11:20:03] ENTER BUY CE 25500 (ITM) x1 lot (65 qty, lot 65) @ 200.00 fill (LTP 199.80)  spot 25610  "
         "exp 2026-12-29  channel [25480..25600]")
ADDED = (f"[11:48:03] ADDED 3 lots (195 qty) to {TSYM} @ 236.00 fill (LTP 235.70)  now 4 lots, average 227.00, "
         "stop for all of them 213.50")
SLIP_FIRST = (f"[11:20:03] SLIPPAGE entry {TSYM}: LTP before the order 199.80, fill 200.00, worse by Rs 0.20 a unit "
              "(Rs 13.00 on 65 qty), 0.6s after that price was read")
SLIP_ADDED = (f"[11:48:03] SLIPPAGE entry ADD {TSYM}: LTP before the order 235.70, fill 236.00, worse by Rs 0.30 a unit "
              "(Rs 58.50 on 195 qty), 0.7s after that price was read")
SLIP_EXIT = (f"[12:31:40] SLIPPAGE exit SL@EXCH {TSYM}: stop trigger 213.50, fill 213.20, worse by Rs 0.30 a unit "
             "(Rs 78.00 on 260 qty)")
# v25's own lines, as it prints them at the start.
LADDER = ("[09:05:21]   lot ladder : v25: 2 lots per Rs 100,000 of balance in all (at least 2), 1 in 4 of them first | "
          "strike 2 in the money")
ADD_LINE = ("[09:05:21]   added lots : v25: at +18% before 14:00 the other lots are bought at the next minute; the stop for "
            "all is then at least 37.5% of the way from the first price to the added one")
V25 = {"STOP_FRAC": 0.30, "BE_TRIGGER": 0.18, "TRAIL_FRAC": 0.20, "TRAIL_START": 0.275, "TRAIL_NARROW_MIN": 180,
       "LATE_TP_AFTER_MIN": 180, "LATE_TP_FRAC": 0.40, "RUNNER_AT": 0.90, "RUNNER_FRAC": 0.10, "FAILED_BRK_K": 1.0}


def raw(**pos):
    """v25's status while it holds 1 + 3 lots: bought at 200 and 236, 227 on average."""
    return {"ts": f"{DAY}T12:00:00", "pid": 1, "spot": 25700.0, "position": {**{
        "right": "CE", "strike": 25500, "expiry": "2026-12-29", "tsym": TSYM, "lots": 4, "qty": 260, "entry": 227.0,
        "live_premium": 250.0, "peak_pct": 14.5, "spot": 25610.0, "opened_ts": f"{DAY}T11:20:00", "rule_entry": 200.0,
        "rule_peak_pct": 30.0, "added": {"planned": 3, "at": 236.0, "lots": 3, "px": 236.0, "stop": 213.5, "by": "14:00",
                                         "state": "bought", "why": None},
        "exchange_orders": {"sl": {"oid": "1", "qty": 260, "trig": 213.5, "px": 202.8, "status": "trigger pending"}}}, **pos}}


def snapshot(**pos):
    return program_status.program_snapshot(raw(**pos), name="p", mode="live", pid=1)


# ── the open trade ───────────────────────────────────────────────────────────

def test_the_desk_reads_the_average_the_first_price_and_the_added_lots():
    p = snapshot()["position"]
    assert (p["entry_premium"], p["lots"], p["qty"]) == (227.0, 4, 260)
    assert p["unrealised"] == (250.0 - 227.0) * 260 and p["gain_pct"] == round(100 * (250 / 227 - 1), 2)   # on what was paid
    assert (p["rule_entry"], p["rule_peak_pct"], p["peak_pct"]) == (200.0, 30.0, 14.5)
    assert p["added"] == {"state": "bought", "planned": 3, "lots": 3, "at_price": 236.0, "price": 236.0, "stop": 213.5,
                          "until": "14:00", "why": None}


def test_before_the_added_lots_are_in_the_first_price_is_the_entry():
    wait = {"planned": 3, "at": 236.0, "lots": 0, "px": None, "stop": None, "by": "14:00", "state": "waiting", "why": None}
    p = snapshot(entry=200.0, lots=1, qty=65, added=wait)["position"]
    assert p["rule_entry"] is None and p["rule_peak_pct"] is None        # one price: nothing to tell apart
    assert (p["added"]["state"], p["added"]["at_price"], p["added"]["lots"]) == ("waiting", 236.0, 0)


@pytest.mark.parametrize("added", [None, [], "3 lots", {"state": "soon", "planned": 3}, {"planned": 3}, {"state": "none", "planned": 0}])
def test_a_program_without_such_a_plan_shows_none(added):
    p = snapshot(entry=200.0, rule_entry=None, added=added)["position"]
    assert p["added"] is None and p["rule_entry"] is None


def test_what_it_says_about_the_added_lots_is_blanked_and_kept_short():
    p = snapshot(added={"state": "none", "planned": 3, "by": "2 pm", "why": "Angel refused it " + "x" * 400})["position"]
    assert p["added"]["until"] is None and len(p["added"]["why"]) <= 160


def test_the_exit_plan_counts_from_the_first_price_and_says_what_it_means_for_what_was_paid():
    rs = exit_rules.from_config(V25)
    p = exit_rules.plan(rs, 200.0, 0.19, 30.0, paid=227.0, floor=213.5)
    assert p["stop_price"] == 213.5 and p["stage"] == "stop for all lots"        # not the break-even at 200 it would be alone
    assert p["stop_gain"] == round(213.5 / 227 - 1, 4) < 0 and p["locked_in"] == 0.0      # a small loss, not "+7% locked in"
    assert p["next"]["key"] == "trail" and p["next"]["at_price"] == 240.0       # 20% above the FIRST price
    assert p["late_tp"]["at_price"] == 280.0 and p["first_price"] == 200.0
    # Further up the trail takes over from that stop, and it is above the average: a profit.
    far = exit_rules.plan(rs, 200.0, 0.60, 30.0, paid=227.0, floor=213.5)
    level = 0.60 - rs.width(30.0)
    assert far["stop_price"] == round(200 * (1 + level), 2) and far["stage"] == "trailing"
    assert far["locked_in"] == far["stop_gain"] == round(200 * (1 + level) / 227 - 1, 4) > 0
    assert far["peak_gain"] == round(200 * 1.6 / 227 - 1, 4)


def test_a_trade_bought_at_one_price_reads_as_before():
    rs = exit_rules.from_config(V25)
    p = exit_rules.plan(rs, 200.0, 0.35, 30.0)
    assert p["first_price"] is None and p["stop_gain"] == round(rs.level(0.35, 30.0), 4) and p["peak_gain"] == 0.35
    assert p["stop_price"] == round(200 * (1 + rs.level(0.35, 30.0)), 2)


def test_the_card_and_the_nifty_lines_use_the_first_price(tmp_db):
    from app.program_output import ProgramOutput

    out = ProgramOutput(tmp_db, fleet=None)
    tmp_db.upsert_algo("v25", "ganesh kavach")
    for line in ("PROFIT LADDER (per trade):", "  late TP    : from 180 min after entry, sell at +40% or better",
                 "  break-even : at +18% premium gain, stop jumps to entry",
                 "  trail      : past +20% gain, stop rides 20% behind peak (locks profit); v18: 27.5% at entry, narrowing to 20% by 180 min held",
                 "  hard stop  : -30% of premium initially, tightens only, never loosens",
                 "  failed brk : v19: sell when NIFTY closes back past the channel's far edge, or 1 x IV-sigma x sqrt(min held) "
                 "against the breakout level", ENTER):
        tmp_db.add_event("info", line, source="program", algo_id="v25")
    day = tmp_db.events(limit=1, algo_id="v25")[0]["ts"][:10]
    when = {"opened_ts": f"{day}T11:20:03", "expiry": (date.fromisoformat(day) + timedelta(days=5)).isoformat()}
    both = snapshot(**when, rule_peak_pct=19.0)
    one = snapshot(**when, entry=200.0, lots=1, qty=65, peak_pct=19.0, added=None)
    for s in (both, one):
        s["position"]["hold_min"] = 40.0
        out._attach_exit_plan(tmp_db.algo("v25"), 1, s)
    a, b = both["position"]["exit_plan"], one["position"]["exit_plan"]
    assert (a["stop_price"], b["stop_price"]) == (213.5, 200.0)            # the one stop for all the lots, and the plain break-even
    assert a["next"]["at_price"] == b["next"]["at_price"] == 240.0 and a["late_tp"]["at_price"] == b["late_tp"]["at_price"] == 280.0
    # The volatility behind the failed-breakout line is that of the first price, so the NIFTY lines do not move with the add.
    assert a["nifty"]["entry_iv"] == b["nifty"]["entry_iv"] is not None and a["nifty"]["lines"] == b["nifty"]["lines"]


# ── what it is running with ──────────────────────────────────────────────────

V25_SOURCE = V21_SOURCE.replace("BE_TRIGGER   = 0.20", "BE_TRIGGER   = 0.18") + (
    "ADD_ON         = True\nADD_AT         = 0.18\nADD_CUTOFF     = (14, 0)\nADD_STOP_SHARE = 0.375\nPLAN_LOTS      = 2\n"
    "FIRST_PART     = 4\n")
V25_BLOCK = [LADDER if x == V21_LADDER_LINE else x.replace("at +20% premium gain", "at +18% premium gain") for x in V21_BLOCK]
V25_BLOCK.insert(3, ADD_LINE)
ADDED_SETTINGS = {"PLAN_LOTS": 2, "RS_PER_LOT": 100000, "FIRST_PART": 4, "ADD_AT": 0.18, "ADD_CUTOFF": "14:00", "ADD_STOP_SHARE": 0.375}


def test_the_added_lots_settings_are_read_from_the_log_and_from_the_code(tmp_db):
    assert program_config.parse_startup_block([LADDER]) == {k: ADDED_SETTINGS[k] for k in ("PLAN_LOTS", "RS_PER_LOT", "FIRST_PART")}
    assert program_config.parse_startup_block([ADD_LINE]) == {k: ADDED_SETTINGS[k] for k in ("ADD_AT", "ADD_CUTOFF", "ADD_STOP_SHARE")}
    report = program_config.config_report(tmp_db, register(tmp_db, source=V25_SOURCE, block=V25_BLOCK))
    rows = {r["key"]: r for r in report["rows"]}
    assert {k: (rows[k]["running"], rows[k]["code"]) for k in ADDED_SETTINGS} == {k: (v, v) for k, v in ADDED_SETTINGS.items()}
    assert report["drift"] == [] and rows["BE_TRIGGER"]["running"] == 0.18
    keys = [r["key"] for r in report["rows"]]
    assert keys.index("ADD_AT") == keys.index("BE_TRIGGER") + 1, "shown beside the break-even"


def test_an_older_program_still_running_under_v25s_code_is_named(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, source=V25_SOURCE, block=V21_BLOCK))
    assert sorted(report["drift"]) == ["ADD_AT", "ADD_CUTOFF", "ADD_STOP_SHARE", "BE_TRIGGER", "FIRST_PART", "PLAN_LOTS"]


# ── the two buys in the journal, on the phone and in the slippage report ─────

def test_the_added_lots_are_filed_as_a_trade_entry_and_reach_the_phone():
    assert event_types.classify_line(ADDED) == "trade.entry"
    assert event_types.fingerprint("trade.entry", ADDED) is None         # never folded into a "×N"
    assert notify.classify({"source": "program", "message": ADDED}) == ("added", "info")
    assert notify.TITLES["added"] == "More lots bought"
    no = f"[11:50:05] NO MORE LOTS of {TSYM}: it was up 18% only at 14:20, and lots are added before 14:00. The trade goes on with 65 qty"
    assert event_types.classify_line(no) == "signal.skipped" and notify.classify({"source": "program", "message": no}) is None


def ev(message, ts):
    return {"message": message, "ts": f"{DAY}T{ts}", "algo_id": "v25", "source": "program"}


def trade(mode="live", **k):
    return {**{"id": 9, "session_date": DAY, "algo_id": "v25", "mode": mode, "tsym": TSYM, "side": "CE", "strike": 25500,
               "qty": 260, "entry_ts": f"{DAY}T11:20:00", "exit_ts": f"{DAY} 12:31:40", "entry_prem": 227.0, "exit_prem": 213.2}, **k}


def test_both_buys_belong_to_the_trade_they_made():
    rows = slippage.rows_from([ev(SLIP_EXIT, "12:31:41"), ev(SLIP_ADDED, "11:48:04"), ev(ENTER, "11:20:04"), ev(SLIP_FIRST, "11:20:04")],
                              [trade()])
    assert [(r["type"], r["reason"], r["fill"], r["trade_id"]) for r in rows] == \
        [("exchange", "SL@EXCH", 213.2, 9), ("entry", "ADD", 236.0, 9), ("entry", None, 200.0, 9)]
    assert slippage.summarise(rows)["entry"]["fills"] == 2


def test_a_paper_trades_first_buy_is_not_counted_as_a_real_fill():
    # On paper the program writes no SLIPPAGE line, only ENTER BUY: at 200, while the trade's price is the average, 227.
    assert slippage.rows_from([ev(ENTER, "11:20:04")], [trade("paper")]) == []


@pytest.mark.parametrize("t", [
    trade("paper", qty=65),                                               # the whole trade: its price has to fit
    trade("paper", entry_ts=f"{DAY}T12:05:00"),                           # bought before this trade began
    trade("paper", strike=25600, tsym="NIFTY29DEC2625600CE"),
    trade("paper", algo_id="another"),
])
def test_a_fill_is_not_given_to_a_trade_it_was_no_part_of(t):
    assert [r["trade_id"] for r in slippage.rows_from([ev(ENTER, "11:20:04")], [t])] == [None]


# ── the closed trade ─────────────────────────────────────────────────────────

def closed(db, *, added=True):
    """One closed trade with its recorded path: 1 lot at 200, and (if added) 3 more at 236."""
    rec, t = research.TickRecorder(db), 0.0
    for hhmm, prem, avg in (("11:20:05", 200.5, 200.0), ("11:30:05", 215.0, 200.0), ("11:47:30", 237.0, 200.0),
                            ("11:48:05", 236.0, 227.0), ("12:10:05", 241.0, 227.0), ("12:31:30", 213.6, 227.0)):
        t += 60.0
        rec.record("v25", {"ts": f"{DAY}T{hhmm}", "signal": {"spot": 25650.0}, "position": {
            "tsym": TSYM, "side": "CE", "strike": 25500, "expiry": "2026-12-29", "opened_ts": f"{DAY}T11:20:00",
            "entry_premium": avg if added else 200.0, "live_premium": prem, "peak_pct": 0.0, "stop_price": 140.0, "qty": 65}}, "live", t)
    entry, qty = (227.0, 260) if added else (200.0, 65)
    tid = db.add_trade({"entry_ts": f"{DAY} 11:20:00", "exit_ts": f"{DAY} 12:31:40", "session_date": DAY, "mode": "live", "side": "CE",
                        "strike": 25500, "expiry": "2026-12-29", "tsym": TSYM, "lots": qty // 65, "qty": qty, "entry_prem": entry,
                        "exit_prem": 213.2, "spot_entry": 25610.0, "spot_exit": 25600.0, "gross": (213.2 - entry) * qty, "charges": 200.0,
                        "net": (213.2 - entry) * qty - 200.0, "reason": "SL@EXCH", "algo_id": "v25"})
    return db.trade_by_id(tid)


def test_the_first_price_of_a_trade_with_added_lots_is_known(tmp_db):
    t = closed(tmp_db)
    assert research.first_price(tmp_db, t) == 200.0
    assert research.first_price(tmp_db, t) == 200.0                       # remembered
    assert research.first_price(tmp_db, {**t, "entry_ts": "2026-12-21 11:20:00"}) is None      # nothing recorded


def test_an_ordinary_trade_has_no_other_first_price(tmp_db):
    t = closed(tmp_db, added=False)
    assert research.first_price(tmp_db, t) is None
    assert research.first_price(tmp_db, {**t, "entry_prem": 200.15}) is None        # a fill corrected by a few paise


def test_the_rule_sets_are_not_replayed_on_a_trade_with_added_lots(tmp_db):
    t = closed(tmp_db)
    out = research.rules_on_trade(tmp_db, t)
    assert out["first_price"] == 200.0 and out["rules"] == {} and out["path"]["minutes"] > 0
    report = research.rules_report(tmp_db, [t])
    assert report["comparable_trades"] == 0 and report["trades"] == 1


def test_the_rule_sets_are_still_replayed_on_an_ordinary_one(tmp_db):
    out = research.rules_on_trade(tmp_db, closed(tmp_db, added=False))
    assert out["first_price"] is None and out["rules"]


def test_the_average_is_not_held_against_the_entry_minutes_close(tmp_db):
    # 26 a unit "worse than that minute's close" on 260 units, for a trade whose first buy was 0.50 better than it.
    minutes = (("11:20", "12:31"), [200.5, 213.0])
    for added, want in ((True, None), (False, 0.5)):
        t = closed(tmp_db, added=added)
        e = research.execution(tmp_db, t, day=minutes)
        assert e["entry_vs_minute_close"] == want and e["exit_fill"] == 213.2
        research._FIRST.clear()
        with tmp_db.conn() as c:
            c.execute("DELETE FROM position_ticks")
            c.execute("DELETE FROM trades")


def test_the_greeks_at_entry_are_those_of_the_first_price_and_nothing_is_split(tmp_db):
    g = trade_greeks.for_trade(tmp_db, closed(tmp_db))
    alone = trade_greeks.at(200.0, 25610.0, 25500, "2026-12-29", "CE", trade_greeks._ts(f"{DAY} 11:20:00"), None)
    assert g["entry"] == alone and g["entry"]["theta_position"] is None and g["split"] is None and g["exit"] is not None
