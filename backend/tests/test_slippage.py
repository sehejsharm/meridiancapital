"""Slippage on real fills, read from the program's own SLIPPAGE lines (v22+) and older entry lines."""

from __future__ import annotations

import pytest

from app import slippage
from tests.test_desk import auth, client  # noqa: F401 - the desk's API fixtures

# The lines exactly as the program writes them (its slip_line), behind the journal's time prefix.
EXIT_BOT = ("[15:10:04] SLIPPAGE exit EOD NIFTY08DEC2625700PE: decision LTP 228.90, fill 228.70, worse by Rs 0.20 a unit "
            "(Rs 13.00 on 65 qty), 2.4s after that price was read")
EXIT_EXCH = ("[13:03:27] SLIPPAGE exit SL@EXCH NIFTY08DEC2625700PE: stop trigger 233.90, fill 234.00, better by Rs 0.10 "
             "a unit (Rs 6.50 on 65 qty)")
EXIT_STOPPED = ("[10:49:42] SLIPPAGE exit STOPPED NIFTY22DEC2625550CE: LTP at the stop request 254.40, fill 253.78, "
                "worse by Rs 0.62 a unit (Rs 80.60 on 130 qty), 1.9s after that price was read")
ENTRY_SLIP = ("[10:19:05] SLIPPAGE entry NIFTY22DEC2625550CE: LTP before the order 204.05, fill 204.10, worse by Rs 0.05 "
              "a unit (Rs 6.50 on 130 qty), 0.8s after that price was read")
ENTRY_SAME = "SLIPPAGE entry NIFTY15DEC2626000PE: LTP before the order 213.00, fill 213.00, same"
# v21 and v22 both write the entry line; v21 writes nothing else about its fills.
ENTER_V21 = ("[10:19:05] ENTER BUY CE 25550 (ITM) x2 lot (130 qty, lot 65) @ 204.10 fill (LTP 204.05)  spot 25662  "
             "exp 2026-12-22  channel [25546..25663]")
ENTER_OLD = ("[11:54:05] ENTER BUY CE 25600 (ITM) x1 lot (65 qty, lot 65) @ 220.40 fill (LTP 219.05)  spot 25709  "
             "exp 2026-12-15  channel [25634..25705]")


def ev(message, ts="2026-12-18T10:19:06", algo="gk", source="program"):
    return {"message": message, "ts": ts, "algo_id": algo, "source": source}


def test_each_line_reads_with_the_desks_sign_negative_is_worse():
    bot = slippage.parse(EXIT_BOT)
    assert (bot["kind"], bot["reason"], bot["tsym"], bot["side"]) == ("exit", "EOD", "NIFTY08DEC2625700PE", "PE")
    assert (bot["ref"], bot["fill"], bot["per_unit"], bot["qty"], bot["age_sec"]) == (228.90, 228.70, -0.20, 65, 2.4)
    assert bot["reference"] == "decision LTP"
    exch = slippage.parse(EXIT_EXCH)
    assert (exch["reason"], exch["per_unit"], exch["age_sec"]) == ("SL@EXCH", 0.10, None)     # sold above the trigger
    entry = slippage.parse(ENTRY_SLIP)
    assert (entry["kind"], entry["reason"], entry["per_unit"], entry["qty"]) == ("entry", None, -0.05, 130)  # paid more
    same = slippage.parse(ENTRY_SAME)
    assert (same["per_unit"], same["qty"]) == (0.0, None)
    old = slippage.parse(ENTER_OLD)
    assert (old["source"], old["side"], old["strike"], old["per_unit"], old["qty"]) == ("entry line", "CE", 25600, -1.35, 65)


@pytest.mark.parametrize("line", [
    "EXIT EOD  PE 25700 x65  255.85->228.70  P&L Rs -1764.750 (ANGEL POSITION BOOK)",
    "ORDER FILLED  SELL 65 x NIFTY08DEC2625700PE @ 228.7  (id 261202000715529)",
    "PAPER — would BUY 65 x NIFTY08DEC2625700PE",
    "SLIPPAGE exit EOD NIFTY08DEC2625700PE: decision LTP 0.00, fill 228.70, worse by Rs 228.70 a unit",
    "",
    None,
])
def test_other_lines_are_not_fills(line):
    assert slippage.parse(line) is None


def test_rows_match_their_trade_drop_paper_and_count_an_entry_once():
    trades = [
        {"id": 7, "session_date": "2026-12-18", "algo_id": "gk", "mode": "live", "tsym": "NIFTY22DEC2625550CE",
         "strike": 25550, "side": "CE", "entry_prem": 204.10, "exit_prem": 253.78},
        {"id": 8, "session_date": "2026-12-11", "algo_id": "gk", "mode": "paper", "tsym": "NIFTY15DEC2625600CE",
         "strike": 25600, "side": "CE", "entry_prem": 220.40, "exit_prem": 269.50},
    ]
    rows = slippage.rows_from([
        ev(ENTRY_SLIP), ev(ENTER_V21),                                   # v22: both lines for one entry
        ev(EXIT_STOPPED, ts="2026-12-18T10:49:43"),
        ev(ENTER_OLD, ts="2026-12-11T11:54:05"),                          # a paper trade's entry: not a real fill
        ev(EXIT_BOT, source="api"),                                       # only the program's own lines count
    ], trades)
    assert [(r["type"], r["source"]) for r in rows] == [("bot", "slippage line"), ("entry", "slippage line")]
    stopped, entry = rows
    assert (stopped["trade_id"], stopped["mode"], stopped["rupees"], stopped["over_limit"]) == (7, "live", -80.6, True)
    assert (entry["trade_id"], entry["rupees"], entry["over_limit"]) == (7, -6.5, False)


def test_a_pre_v22_entry_counts_when_no_slippage_line_covers_it():
    rows = slippage.rows_from([ev(ENTER_OLD, ts="2026-12-11T11:54:05")], [])
    assert len(rows) == 1 and rows[0]["source"] == "entry line" and rows[0]["over_limit"] is True
    assert rows[0]["mode"] is None and rows[0]["rupees"] == pytest.approx(-87.75)


def test_summary_splits_entries_the_programs_sells_and_angels_resting_orders():
    rows = slippage.rows_from([ev(ENTRY_SLIP), ev(EXIT_BOT, ts="2026-12-02T15:10:04"),
                               ev(EXIT_EXCH, ts="2026-12-03T13:03:27"), ev(EXIT_STOPPED, ts="2026-12-18T10:49:43")])
    s = slippage.summarise(rows)
    assert s["limit_per_unit"] == 0.50
    assert (s["all"]["fills"], s["entry"]["fills"], s["bot"]["fills"], s["exchange"]["fills"]) == (4, 1, 2, 1)
    assert s["bot"]["average_per_unit"] == pytest.approx(-0.41)             # (-0.20 - 0.62) / 2
    assert s["bot"]["worst_per_unit"] == pytest.approx(-0.62) and s["bot"]["over_limit"] == 1
    assert s["bot"]["total_rupees"] == pytest.approx(-93.6) and s["bot"]["median_age_sec"] == pytest.approx(2.15)
    assert s["exchange"]["average_per_unit"] == pytest.approx(0.10)
    assert s["all"]["total_rupees"] == pytest.approx(-6.5 - 13.0 + 6.5 - 80.6)
    text = "\n".join(slippage.lines({"rows": rows, "summary": s}))
    assert "Program's own sells: 2 fill(s), average -0.41 a unit, worst -0.62, 1 worse than Rs 0.50 a unit" in text
    assert "Negative is worse than the reference price" in text


def test_an_empty_period_says_why():
    s = slippage.summarise([])
    assert s["all"]["fills"] == 0 and s["all"]["average_per_unit"] is None
    assert slippage.lines({"rows": [], "summary": s})[0].startswith("No real fill with a measured slippage")


# ── in the report, on screen and in the downloads ───────────────────────────
@pytest.fixture
def journal(client, monkeypatch):  # noqa: F811 - the fixture, by name
    from datetime import datetime

    from app.deps import ctx
    from shared import db as dbmod

    def at(when):
        monkeypatch.setattr(dbmod, "now_ist", lambda: when)

    db = ctx().db
    db.add_trade({
        "entry_ts": "2026-12-18T10:19", "exit_ts": "2026-12-18T10:49", "session_date": "2026-12-18", "mode": "live",
        "view": "C", "side": "CE", "strike": 25550, "tsym": "NIFTY22DEC2625550CE", "lots": 2, "qty": 130,
        "entry_prem": 204.10, "exit_prem": 253.78, "net": 6342.44, "charges": 115.96, "reason": "STOPPED", "algo_id": "gk",
    })
    at(datetime(2026, 12, 18, 10, 19, 6))
    db.add_event("ok", ENTER_V21, source="program", algo_id="gk")
    db.add_event("info", ENTRY_SLIP, source="program", algo_id="gk")
    at(datetime(2026, 12, 18, 10, 49, 43))
    db.add_event("info", EXIT_STOPPED, source="program", algo_id="gk")
    return db


def test_the_report_carries_every_real_fill(client, auth, journal):  # noqa: F811
    body = client.get("/api/reports", params={"start": "2026-12-01", "end": "2026-12-19"}, headers=auth).json()
    slip = body["slippage"]
    assert [r["type"] for r in slip["rows"]] == ["bot", "entry"]
    assert slip["summary"]["all"]["fills"] == 2 and slip["summary"]["bot"]["over_limit"] == 1
    assert all(r["trade_id"] is not None for r in slip["rows"])
    # Outside the window: nothing.
    empty = client.get("/api/reports", params={"start": "2026-11-01", "end": "2026-11-30"}, headers=auth).json()
    assert empty["slippage"]["rows"] == [] and empty["slippage"]["summary"]["all"]["fills"] == 0


def test_the_csv_and_pdf_carry_a_slippage_section(client, auth, journal):  # noqa: F811
    csv_text = client.get("/api/reports.csv", params={"start": "2026-12-01", "end": "2026-12-19"}, headers=auth).text
    section = csv_text.split("\nSLIPPAGE\n", 1)[1].split("\nEQUITY MARKS\n", 1)[0]
    assert section.startswith("\"All fills: 2 fill(s), average -0.34 a unit, worst -0.62")
    assert "Time,Algo Id,Fill,Exit Reason,Contract,Side,Reference,Reference Price,Fill Price,Per Unit,Qty,Rupees" in section
    assert "2026-12-18T10:49:43,gk,bot,STOPPED,NIFTY22DEC2625550CE,CE,LTP at the stop request,254.4,253.78,-0.62,130,-80.6" in section
    pdf = client.get("/api/reports.pdf", params={"start": "2026-12-01", "end": "2026-12-19"}, headers=auth)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    from app import reports

    lines = reports._report_lines(reports.build_payload(__import__("app.deps", fromlist=["ctx"]).ctx().db, None,
                                                        "2026-12-01", "2026-12-19", "t"))
    i = lines.index("SLIPPAGE (negative is worse than the reference price)")
    assert any("Program's sell" in x and "STOPPED" in x and "-0.62" in x for x in lines[i:i + 12])


def test_a_year_of_fills_is_not_compared_with_a_year_of_trades(monkeypatch):
    """Every line used to be held against every trade ever made: 606,000 comparisons on one Reports page after a year."""
    from app import slippage

    days = [f"2026-{m:02d}-{d:02d}" for m in range(1, 11) for d in range(1, 21)]
    trades = [{"id": i, "session_date": day, "algo_id": "og", "mode": "live", "side": "CE", "strike": 24000,
               "tsym": "NIFTY10NOV2624000CE", "entry_prem": 100.0 + i % 7, "exit_prem": 120.0 + i % 7} for i, day in enumerate(days)]
    events = [{"ts": f"{t['session_date']}T10:00:00", "algo_id": "og", "source": "program",
               "message": f"SLIPPAGE exit EOD NIFTY10NOV2624000CE: decision LTP 121.00, fill {t['exit_prem']:.2f}, better by Rs 0.10 a unit"}
              for t in trades]
    looked = []
    real = slippage._mode_of
    monkeypatch.setattr(slippage, "_mode_of", lambda row, day: looked.append(len(day)) or real(row, day))
    rows = slippage.rows_from(events, trades)
    assert sorted(r["trade_id"] for r in rows) == list(range(len(days))), "each fill still finds its own trade"
    assert sum(looked) == len(days), "and looks at its own day's trades only"
