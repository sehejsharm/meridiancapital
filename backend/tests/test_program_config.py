"""The Strategy page and the live program agree, or the desk says where not.

6 Nov 2026: the Strategy page ("every value here was fixed by the backtest")
showed break-even 25%, trail start 35% and a 90-point take-profit. The live
program logged break-even at +20%, a trail riding 20% behind the peak and no
take-profit. Every other value matched.

The page renders the built-in engine's parameters (Config #5 v3); the program
trading real money is an uploaded file with its own constants (Config #5 v4)
that never reads them. The engine was right and the page described a different
engine without saying so. The desk now reads what the program logged at startup
and what its code says, and names every disagreement.
"""

from __future__ import annotations

from app import program_config
from app.algo_store import sha256

# The startup block exactly as the v8 program logs it (colour codes removed).
V8_BLOCK = [
    "[09:06:41] PROFIT LADDER (per trade):",
    "[09:06:41]   take-profit: none — winners run until the trailing stop or 15:10",
    "[09:06:41]   break-even : at +20% premium gain, stop jumps to entry",
    "[09:06:41]   trail      : past +20% gain, stop rides 20% behind peak (locks profit)",
    "[09:06:41] STOP LADDER (per trade):",
    "[09:06:41]   hard stop  : -45% of premium initially, tightens only, never loosens",
    "[09:06:41]   rupee cap  : skip any trade risking more than Rs 9,000 (premium x lots x stop)",
    "[09:06:41] DAY / WEEK KILL SWITCHES (money terms):",
    "[09:06:41]   daily kill : stop the day at Rs 12,000 realised loss",
    "[09:06:41]   weekly kill: stop the week at Rs 25,000 realised loss",
    "[09:06:41]   streak halt: pause the day after 4 losses in a row",
    "[09:06:41]   profit lock: bank the day at +Rs 20,000 and stop",
    "[09:06:41]   trades/day : fixed 1",
    "[09:06:41] PORTFOLIO GUARD (last line):",
    "[09:06:41]   drawdown halt -45% from peak | deploy 40%/trade | position cap 60% | max 10 lots",
    "[09:06:41] entries 10:15–14:00, flat by 15:10. Ctrl-C to stop.",
]

# The v8 program's constants as they sit in its source.
V8_SOURCE = '''
import os
if not os.environ.get("ANGEL_API_KEY", "").strip(): os.environ["ANGEL_API_KEY"] = "not-a-real-key"
STRIKE_OFFSET = -1
DONCHIAN_LB = 90
ENTRY_START, ENTRY_CUTOFF, FORCE_CLOSE = (10, 15), (14, 0), (15, 10)
MIN_DTE, MAX_DTE = 2, 8
TARGET_PTS   = None    # None = no fixed target
BE_TRIGGER   = 0.20
TRAIL_FRAC   = 0.20
STOP_FRAC    = 0.45
DEPLOY_FRACTION      = 0.40
PER_TRADE_EQUITY_CAP = 0.60
PER_TRADE_RISK_RS    = 9_000.0
MAX_LOTS             = 10
MAX_PREMIUM          = 600.0
MAX_TRADES_DAY       = 1
DAILY_LOSS_LIMIT_RS  = 12_000.0
WEEKLY_LOSS_LIMIT_RS = 25_000.0
CONSEC_LOSS_HALT     = 4
DAILY_PROFIT_LOCK_RS = 20_000.0
MIN_CAPITAL          = 0.0
MAX_DRAWDOWN_STOP    = 0.45
raise SystemExit("parsed, never run")
'''


def register(db, source=V8_SOURCE, block=V8_BLOCK):
    db.upsert_algo("og", "ganesh_kavach_og_real (3)")
    vid = db.add_version("og", source, sha256(source), "test")
    db.set_algo_fields("og", active_version=vid, mode="live")
    for line in block:
        db.add_event("info", line, source="program", algo_id="og")
    return db.algo("og")


def test_the_startup_block_reads_back_into_parameters():
    got = program_config.parse_startup_block(V8_BLOCK[1:])
    assert got["TARGET_PTS"] is None
    assert (got["BE_TRIGGER"], got["TRAIL_FRAC"], got["STOP_FRAC"]) == (0.20, 0.20, 0.45)
    assert (got["PER_TRADE_RISK_RS"], got["DAILY_LOSS_LIMIT_RS"], got["WEEKLY_LOSS_LIMIT_RS"]) == (9000, 12000, 25000)
    assert (got["CONSEC_LOSS_HALT"], got["DAILY_PROFIT_LOCK_RS"], got["MAX_TRADES_DAY"]) == (4, 20000, 1)
    assert (got["MAX_DRAWDOWN_STOP"], got["DEPLOY_FRACTION"], got["PER_TRADE_EQUITY_CAP"]) == (0.45, 0.40, 0.60)
    assert got["MAX_LOTS"] == 10
    assert (got["ENTRY_START"], got["ENTRY_CUTOFF"], got["FORCE_CLOSE"]) == ("10:15", "14:00", "15:10")


def test_v9s_late_take_profit_and_a_fixed_target_are_read_too():
    got = program_config.parse_startup_block([
        "  take-profit: FIXED +90 index pts (single hard target, no TP ladder)",
        "  late TP    : from 180 min after entry, sell at +40% or better (bot-enforced)",
        "  expiry     : weekly contract 2-6 days out; no trade on a day without one",
    ])
    assert got["TARGET_PTS"] == 90
    assert (got["LATE_TP_AFTER_MIN"], got["LATE_TP_FRAC"]) == (180, 0.40)
    assert (got["MIN_DTE"], got["MAX_DTE"]) == (2, 6)


def test_the_code_is_parsed_never_run():
    got = program_config.parse_source_constants(V8_SOURCE)
    assert got["TARGET_PTS"] is None and got["BE_TRIGGER"] == 0.20
    assert (got["ENTRY_START"], got["FORCE_CLOSE"]) == ("10:15", "15:10")
    assert (got["MIN_DTE"], got["MAX_DTE"]) == (2, 8)
    assert not any("ANGEL" in k for k in got), "only the strategy's constants are read"


def test_exactly_the_three_values_the_page_showed_differ_from_the_built_in(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db))
    assert sorted(report["differs_from_builtin"]) == ["BE_TRIGGER", "TARGET_PTS", "TRAIL_FRAC"]
    assert report["drift"] == [], "the live program runs what its code says"
    rows = {r["key"]: r for r in report["rows"]}
    assert (rows["BE_TRIGGER"]["running"], rows["BE_TRIGGER"]["builtin"]) == (0.20, 0.25)
    assert (rows["TRAIL_FRAC"]["running"], rows["TRAIL_FRAC"]["builtin"]) == (0.20, 0.35)
    assert (rows["TARGET_PTS"]["running"], rows["TARGET_PTS"]["builtin"]) == (None, 90)
    assert rows["STOP_FRAC"]["differs_from_builtin"] is False


def test_a_process_running_older_code_than_the_upload_is_flagged(tmp_db):
    """The code was changed (or a new version uploaded) and the process was not
    restarted: what is in memory is not what the desk holds."""
    newer = V8_SOURCE.replace("BE_TRIGGER   = 0.20", "BE_TRIGGER   = 0.25")
    report = program_config.config_report(tmp_db, register(tmp_db, source=newer))
    assert report["drift"] == ["BE_TRIGGER"]
    row = next(r for r in report["rows"] if r["key"] == "BE_TRIGGER")
    assert (row["running"], row["code"]) == (0.20, 0.25)


def test_the_latest_startup_is_the_one_read(tmp_db):
    register(tmp_db)
    for line in V8_BLOCK:
        tmp_db.add_event("info", line.replace("+20% premium gain", "+30% premium gain"),
                         source="program", algo_id="og")
    report = program_config.config_report(tmp_db, tmp_db.algo("og"))
    assert next(r for r in report["rows"] if r["key"] == "BE_TRIGGER")["running"] == 0.30


def test_a_program_that_never_started_has_only_its_code(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, block=[]))
    assert report["running"] is None
    assert report["drift"] == []
    assert sorted(report["differs_from_builtin"]) == ["BE_TRIGGER", "TARGET_PTS", "TRAIL_FRAC"]


# 25 Nov 2026: the page showed v18 as "Trail start 20%" with no sign of its 27.5% trail. v18's two trail
# settings are now rows of their own, beside TRAIL_FRAC, read from its code and its startup line.
V18_TRAIL_LINE = ("[09:06:41]   trail      : past +20% gain, stop rides 20% behind peak (locks profit); "
                  "v18: 27.5% at entry, narrowing to 20% by 180 min held")
V18_BLOCK = [V18_TRAIL_LINE if "trail      :" in line else line.replace("-45% of premium", "-30% of premium")
             for line in V8_BLOCK]
V18_SOURCE = V8_SOURCE.replace("STOP_FRAC    = 0.45", "STOP_FRAC    = 0.30").replace(
    "TRAIL_FRAC   = 0.20\n", "TRAIL_FRAC   = 0.20\nTRAIL_START      = 0.275\nTRAIL_NARROW_MIN = 180\n")


def test_v18s_trail_is_read_from_its_startup_line_and_its_code():
    got = program_config.parse_startup_block([V18_TRAIL_LINE])
    assert (got["TRAIL_FRAC"], got["TRAIL_START"], got["TRAIL_NARROW_MIN"]) == (0.20, 0.275, 180)
    code = program_config.parse_source_constants(V18_SOURCE)
    assert (code["TRAIL_START"], code["TRAIL_NARROW_MIN"], code["STOP_FRAC"]) == (0.275, 180, 0.30)


def test_v18s_trail_rows_sit_beside_the_trail_and_say_what_they_are(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, source=V18_SOURCE, block=V18_BLOCK))
    assert report["drift"] == []
    keys = [r["key"] for r in report["rows"]]
    i = keys.index("TRAIL_FRAC")
    assert keys[i + 1:i + 3] == ["TRAIL_START", "TRAIL_NARROW_MIN"]
    rows = {r["key"]: r for r in report["rows"]}
    assert (rows["TRAIL_START"]["running"], rows["TRAIL_START"]["code"]) == (0.275, 0.275)
    assert (rows["TRAIL_NARROW_MIN"]["running"], rows["TRAIL_NARROW_MIN"]["code"]) == (180, 180)
    assert rows["TRAIL_START"]["label"] == "Trail distance at entry (v18)"
    assert rows["TRAIL_FRAC"]["label"] == "Trail switches on at · final distance"   # not "Trail start"


def test_a_v17_process_running_against_v18_code_is_flagged(tmp_db):
    """v17 prints its trail line without the narrowing: it runs a fixed 20% trail, not v18's."""
    v17_block = [line.replace("-45% of premium", "-30% of premium") for line in V8_BLOCK]
    report = program_config.config_report(tmp_db, register(tmp_db, source=V18_SOURCE, block=v17_block))
    assert sorted(report["drift"]) == ["TRAIL_NARROW_MIN", "TRAIL_START"]
    row = next(r for r in report["rows"] if r["key"] == "TRAIL_START")
    assert (row["running"], row["running_known"], row["code"]) == (None, True, 0.275)


def test_a_program_before_v18_shows_no_trail_rows(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db))
    assert not {"TRAIL_START", "TRAIL_NARROW_MIN"} & {r["key"] for r in report["rows"]}


# v19 adds one setting: the failed-breakout exit's sigma multiple, printed on its startup STOP LADDER.
V19_LINE = ("[09:05:21]   failed brk : v19: sell when NIFTY closes back past the channel's far edge, or 1 x "
            "IV-sigma x sqrt(min held) against the breakout level")
V19_BLOCK = V18_BLOCK[:7] + [V19_LINE] + V18_BLOCK[7:]
V19_SOURCE = V18_SOURCE.replace("STOP_FRAC    = 0.30\n", "STOP_FRAC    = 0.30\nFAILED_BRK_ON = True\nFAILED_BRK_K  = 1.0\n")


def test_v19s_failed_breakout_setting_is_read_and_shown(tmp_db):
    assert program_config.parse_startup_block([V19_LINE]) == {"FAILED_BRK_K": 1.0}
    assert program_config.parse_startup_block(["  failed brk : off (v19 exit disabled)"]) == {"FAILED_BRK_K": None}
    report = program_config.config_report(tmp_db, register(tmp_db, source=V19_SOURCE, block=V19_BLOCK))
    assert report["drift"] == []
    row = next(r for r in report["rows"] if r["key"] == "FAILED_BRK_K")
    assert (row["running"], row["code"], row["label"]) == (1.0, 1.0, "Failed-breakout exit, σ multiple (v19)")


def test_a_v18_process_running_against_v19_code_is_flagged(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, source=V19_SOURCE, block=V18_BLOCK))
    assert report["drift"] == ["FAILED_BRK_K"]


def test_a_stopped_program_with_a_newer_upload_is_not_called_drift(tmp_db):
    """26 Nov 2026: v19 uploaded after the close, the program stopped since the morning's v18 run. The deck said
    the running configuration did not match: nothing was running. Drift is for a process that is running."""
    algo = register(tmp_db, source=V19_SOURCE, block=V18_BLOCK)
    stopped = program_config.config_report(tmp_db, algo, running_now=False)
    assert stopped["drift"] == [] and stopped["running_now"] is False
    assert not any(r["drift"] for r in stopped["rows"])
    assert next(r for r in stopped["rows"] if r["key"] == "FAILED_BRK_K")["code"] == 1.0   # still shown
    assert program_config.config_report(tmp_db, algo, running_now=True)["drift"] == ["FAILED_BRK_K"]


# v20 adds the previous-session level exit: a buffer multiple and a minimum hold, on its own startup line.
V20_LINE = ("[09:05:21]   prev day   : v20: sell when NIFTY closes back within 0.2 x the 60-min expected move of the "
            "previous session's high (call) / low (put) it broke past, from 5 min held")
V20_BLOCK = V19_BLOCK[:8] + [V20_LINE] + V19_BLOCK[8:]
V20_SOURCE = V19_SOURCE.replace("FAILED_BRK_K  = 1.0\n", "FAILED_BRK_K  = 1.0\nPDAY_ON       = True\nPDAY_K        = 0.2\n"
                                "PDAY_MIN_HELD = 5\n")


def test_v20s_previous_day_exit_is_read_and_shown(tmp_db):
    assert program_config.parse_startup_block([V20_LINE]) == {"PDAY_K": 0.2, "PDAY_MIN_HELD": 5}
    assert program_config.parse_startup_block(["  prev day   : off (v20 exit disabled)"]) == \
        {"PDAY_K": None, "PDAY_MIN_HELD": None}
    report = program_config.config_report(tmp_db, register(tmp_db, source=V20_SOURCE, block=V20_BLOCK))
    assert report["drift"] == []
    rows = {r["key"]: r for r in report["rows"]}
    assert (rows["PDAY_K"]["running"], rows["PDAY_K"]["code"]) == (0.2, 0.2)
    assert (rows["PDAY_MIN_HELD"]["running"], rows["PDAY_MIN_HELD"]["code"]) == (5, 5)
    assert rows["PDAY_K"]["label"] == "Previous-day level exit, buffer × 60-min move (v20)"
    assert rows["FAILED_BRK_K"]["running"] == 1.0, "v19's line is still read beside v20's"


def test_a_v19_process_running_against_v20_code_is_flagged(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, source=V20_SOURCE, block=V19_BLOCK))
    assert report["drift"] == ["PDAY_K", "PDAY_MIN_HELD"]


def test_v19_code_shows_no_v20_rows(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, source=V19_SOURCE, block=V19_BLOCK))
    assert not {"PDAY_K", "PDAY_MIN_HELD"} & {r["key"] for r in report["rows"]} and report["drift"] == []


# v21 (Config #5 v17): one lot per Rs 1,00,000; the rupee risk cap is Rs 6,000 per ladder lot, never below
# Rs 9,000; the drawdown halt moves from -45% to -30%. Its startup lines carry all three.
V21_CAP_LINE = "[09:05:21]   rupee cap  : v21: Rs 6,000 per ladder lot, never below Rs 9,000 (premium x lots x stop)"
V21_LADDER_LINE = "[09:05:21]   lot ladder : 1 lot per Rs 100,000 of balance (at least 1) | strike 2 in the money"
V20_LADDER_LINE = "[09:05:21]   lot ladder : 1 lot per Rs 50,000 of balance (at least 1) | strike 2 in the money"
V20_BLOCK_LADDER = V20_BLOCK[:-1] + [V20_LADDER_LINE] + V20_BLOCK[-1:]
V21_BLOCK = [V21_CAP_LINE if "rupee cap" in line else line.replace("drawdown halt -45%", "drawdown halt -30%")
             for line in V20_BLOCK[:-1]] + [V21_LADDER_LINE] + V20_BLOCK[-1:]
V20_SOURCE_LADDER = V20_SOURCE.replace("MAX_LOTS             = 10\n", "MAX_LOTS             = 10\nRS_PER_LOT           = 50_000.0\n")
V21_SOURCE = V20_SOURCE.replace("PER_TRADE_RISK_RS    = 9_000.0\n",
                                "PER_TRADE_RISK_RS    = 9_000.0\nPER_LOT_RISK_RS      = 6_000.0\n").replace(
    "MAX_LOTS             = 10\n", "MAX_LOTS             = 10\nRS_PER_LOT           = 100_000.0\n").replace(
    "MAX_DRAWDOWN_STOP    = 0.45", "MAX_DRAWDOWN_STOP    = 0.30")


def test_v21s_sizing_lines_are_read_and_shown(tmp_db):
    assert program_config.parse_startup_block([V21_CAP_LINE]) == {"PER_LOT_RISK_RS": 6000, "PER_TRADE_RISK_RS": 9000}
    assert program_config.parse_startup_block([V21_LADDER_LINE]) == {"RS_PER_LOT": 100000}
    assert program_config.parse_startup_block([V8_BLOCK[6]]) == {"PER_TRADE_RISK_RS": 9000}, "v20's cap line unchanged"
    report = program_config.config_report(tmp_db, register(tmp_db, source=V21_SOURCE, block=V21_BLOCK))
    assert report["drift"] == []
    rows = {r["key"]: r for r in report["rows"]}
    assert (rows["PER_LOT_RISK_RS"]["running"], rows["PER_LOT_RISK_RS"]["code"]) == (6000, 6000)
    assert (rows["PER_TRADE_RISK_RS"]["running"], rows["PER_TRADE_RISK_RS"]["code"]) == (9000, 9000)
    assert (rows["RS_PER_LOT"]["running"], rows["RS_PER_LOT"]["code"]) == (100000, 100000)
    assert (rows["MAX_DRAWDOWN_STOP"]["running"], rows["MAX_DRAWDOWN_STOP"]["code"]) == (0.30, 0.30)
    keys = [r["key"] for r in report["rows"]]
    assert keys.index("PER_LOT_RISK_RS") == keys.index("PER_TRADE_RISK_RS") + 1, "shown beside the per-trade cap"


def test_a_v20_process_running_against_v21_code_is_flagged(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, source=V21_SOURCE, block=V20_BLOCK_LADDER))
    assert sorted(report["drift"]) == ["MAX_DRAWDOWN_STOP", "PER_LOT_RISK_RS", "RS_PER_LOT"]


def test_v20_code_shows_its_ladder_and_no_v21_row(tmp_db):
    report = program_config.config_report(tmp_db, register(tmp_db, source=V20_SOURCE_LADDER, block=V20_BLOCK_LADDER))
    rows = {r["key"]: r for r in report["rows"]}
    assert "PER_LOT_RISK_RS" not in rows and report["drift"] == []
    assert (rows["RS_PER_LOT"]["running"], rows["RS_PER_LOT"]["code"]) == (50000, 50000)


def test_all_reports_asks_the_fleet_whether_each_program_is_running(tmp_db):
    register(tmp_db, source=V19_SOURCE, block=V18_BLOCK)

    class Fleet:
        def __init__(self, on): self.on = on
        def is_running(self, algo_id): return self.on

    assert program_config.all_reports(tmp_db, Fleet(False))[0]["drift"] == []
    assert program_config.all_reports(tmp_db, Fleet(True))[0]["drift"] == ["FAILED_BRK_K"]


def test_a_setting_new_in_an_upload_that_the_table_does_not_know_is_listed(tmp_db):
    """25 Nov 2026: v18's 27.5% trail start lived only in its code. Any setting new or changed in an upload that
    has no row of its own is now named under the table; strings (credentials, addresses) are never read."""
    tmp_db.upsert_algo("og", "ganesh_kavach_og_real (3)")
    tmp_db.add_version("og", V18_SOURCE, sha256(V18_SOURCE), "test")
    newer = V19_SOURCE + "SOME_NEW_SETTING = 0.4\nPOLL_SECONDS = 15\nANOTHER_FLAG = True\nPUBLIC_IP = \"1.2.3.4\"\n"
    vid = tmp_db.add_version("og", newer, sha256(newer), "test")
    tmp_db.set_algo_fields("og", active_version=vid, mode="live")
    got = {u["key"]: u for u in program_config.config_report(tmp_db, tmp_db.algo("og"))["unlisted"]}
    assert got["SOME_NEW_SETTING"] == {"key": "SOME_NEW_SETTING", "value": 0.4, "was": None, "change": "new"}
    assert got["ANOTHER_FLAG"]["value"] is True and "FAILED_BRK_ON" in got
    assert "FAILED_BRK_K" not in got, "a setting with its own row is not repeated"
    assert not any("ANGEL" in k or k == "PUBLIC_IP" for k in got), "no strings, no credentials"


def test_one_upload_only_lists_nothing(tmp_db):
    assert program_config.config_report(tmp_db, register(tmp_db))["unlisted"] == []


def test_just_after_a_start_the_last_runs_settings_are_not_read_as_this_runs(tmp_db):
    """In the seconds after a start, before the new process prints its settings, the newest startup block is the
    previous run's. It must not be set against the new code."""
    algo = register(tmp_db, source=V19_SOURCE, block=V18_BLOCK)        # the morning's v18 block
    fresh = program_config.config_report(tmp_db, algo, running_now=True, since="2999-01-01T09:05:00")
    assert fresh["running"] is None and fresh["drift"] == []
    same_run = program_config.config_report(tmp_db, algo, running_now=True, since="2000-01-01T09:05:00")
    assert same_run["drift"] == ["FAILED_BRK_K"]                       # a real mismatch inside one run still shows


def test_run_started_is_the_processes_start_in_ist_a_little_early():
    from datetime import datetime, timedelta, timezone

    class Sup:
        def __init__(self, running, ts):
            self.state = type("S", (), {"running": running, "started_ts": ts})()

    class Fleet:
        def __init__(self, sup): self.sup = sup
        def get(self, algo_id): return self.sup

    ts = datetime(2026, 11, 26, 9, 5, 1, tzinfo=timezone(timedelta(hours=5, minutes=30))).timestamp()
    assert program_config.run_started(Fleet(Sup(True, ts)), "og") == "2026-11-26T09:04:56"
    assert program_config.run_started(Fleet(Sup(False, ts)), "og") is None
    assert program_config.run_started(Fleet(None), "og") is None and program_config.run_started(None, "og") is None
