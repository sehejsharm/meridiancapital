"""Real-money figures reconciled to Angel One's ledger, to the paisa.

The numbers are the operator's own: on 12 Oct 2026 the Angel app showed an
opening ledger balance of Rs 45,291.21, premium received Rs 1,693.25, estimated
charges Rs 73.68 and a trading balance of Rs 46,910.77, while the dashboard
showed equity Rs 46,984 (charges left out) and booked the trade's charges as
Rs 80 (Angel's brokerage calculator). The balance lost Rs 73.69: the app's
estimate line is rounded down from a fraction of a paisa, and the balance
carries all of it — so the balance, not the estimate line, is the figure that
reconciles.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest

from app import ledger

ALGO = "ganesh-kavach-og-real-3"


def trade(day, gross, charges, entry=194.25, exit_=220.30, mode="live", algo=ALGO, entry_ts=None):
    return {
        "entry_ts": entry_ts or f"{day}T10:30", "exit_ts": f"{day} 12:35", "session_date": day, "mode": mode,
        "view": "P", "side": "PE", "strike": 22500, "expiry": "2026-10-13", "tsym": "NIFTY13OCT2622500PE",
        "lots": 1, "qty": 65, "entry_prem": entry, "exit_prem": exit_, "gross": gross, "charges": charges,
        "net": round(gross - charges, 3), "reason": "SL@EXCH", "hold_min": 125, "algo_id": algo,
    }


def opening(db, day, balance, algo=ALGO):
    """The program's first equity sample of a session: equity - day_pl is the
    opening balance it read from Angel."""
    db.add_equity_sample(day, balance, 0.0, balance, 0.0, algo_id=algo)


def test_the_next_opening_balance_gives_angels_own_charges(tmp_db):
    opening(tmp_db, "2026-10-12", 45291.21)
    tmp_db.add_equity_sample("2026-10-12", 46984.46, 1693.25, 51099.0, 1693.25, algo_id=ALGO)  # v7: gross
    opening(tmp_db, "2026-10-13", 46910.77)
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 80.0))
    [t] = ledger.reconcile(tmp_db, tmp_db.trades())
    assert t["reconciled"] == ledger.LEDGER
    assert t["charges_angel"] == 73.69 and t["net_angel"] == 1619.56
    assert t["charges"] == 80.0, "the recorded figure stays beside Angel's"


def test_a_deposit_is_never_booked_as_charges(tmp_db):
    opening(tmp_db, "2026-10-12", 45291.21)
    opening(tmp_db, "2026-10-13", 56910.77)          # Rs 10,000 added overnight
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 80.0))
    [t] = ledger.reconcile(tmp_db, tmp_db.trades())
    assert t["reconciled"] == ledger.RECORDED
    assert t["charges_angel"] == 80.0 and t["net_angel"] == pytest.approx(1613.25)
    assert t["ledger_gap"] == pytest.approx(10006.31), "the money that moved outside trading is reported"


def test_a_v8_trade_carries_the_charges_angels_balance_lost(tmp_db, tmp_path):
    opening(tmp_db, "2026-10-12", 45291.21)        # no next session yet
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 73.69))
    folder = tmp_path / ALGO
    folder.mkdir()
    (folder / "gk50k_money.jsonl").write_text(json.dumps({
        "session_date": "2026-10-12", "entry_ts": "2026-10-12T10:30", "gross": 1693.25,
        "charges": 73.69, "charges_source": "Angel trading balance", "charges_angel_balance": 73.69,
        "balance_after": 46910.77, "mode": "live"}) + "\n")
    [t] = ledger.reconcile(tmp_db, tmp_db.trades(), base=tmp_path)
    assert t["reconciled"] == ledger.BALANCE and t["net_angel"] == 1619.56


def test_without_angels_figure_yet_the_trade_says_so(tmp_db, tmp_path):
    opening(tmp_db, "2026-10-12", 45291.21)
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 80.0))
    [t] = ledger.reconcile(tmp_db, tmp_db.trades(), base=tmp_path)
    assert t["reconciled"] == ledger.RECORDED and t["net_angel"] == pytest.approx(1613.25)


def test_headline_figures_are_real_money_only_and_from_angel(tmp_db):
    opening(tmp_db, "2026-10-09", 44013.00)
    opening(tmp_db, "2026-10-12", 45291.21)
    opening(tmp_db, "2026-10-13", 46910.77)
    tmp_db.add_trade(trade("2026-10-09", 1417.00, 74.0, entry=159.40, exit_=181.20))
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 80.0))
    tmp_db.add_trade(trade("2026-10-12", -5000.0, 70.0, mode="paper", algo="og-test", entry_ts="2026-10-12T11:00"))
    s = ledger.stats(ledger.reconcile(tmp_db, tmp_db.trades()))
    assert s["n"] == 2 and s["scope"] == "real money"
    # 9 Oct: 45,291.21 - 44,013.00 = 1,278.21 kept; 12 Oct: 1,619.56 kept
    assert s["net"] == pytest.approx(1278.21 + 1619.56)
    assert s["charges"] == pytest.approx((1417.00 - 1278.21) + 73.69)
    assert s["reconciled"] == 2


def test_a_paper_day_is_no_balance_of_angels(tmp_db):
    """The dashboard's daily balances are Angel's. A paper day's morning balance counted as one, and a program with a
    paper account of its own then "moved" the balance by the difference between the two accounts."""
    real = dict(algo_id=ALGO, mode="live")
    tmp_db.add_equity_sample("2026-12-23", 50000.0, 0.0, 50000.0, 0.0, **real)
    tmp_db.add_equity_sample("2026-12-23", 50400.0, 400.0, 50400.0, 400.0, **real)
    tmp_db.add_equity_sample("2026-12-24", 200000.0, 0.0, 200000.0, 0.0, algo_id=ALGO, mode="paper")
    tmp_db.add_equity_sample("2026-12-24", 201200.0, 1200.0, 201200.0, 1200.0, algo_id=ALGO, mode="paper")
    assert [r["equity"] for r in ledger.closing_balances(tmp_db, ALGO, today="2026-12-26")] == [50400.0]
    assert ledger.openings(tmp_db, ALGO) == {"2026-12-23": Decimal("50000.00")}
    assert ledger.openings(tmp_db, ALGO, paper=True) == {"2026-12-24": Decimal("200000.00")}
    # Paper first and real money after it on one day: Angel's is the one the real-money run read.
    tmp_db.add_equity_sample("2026-12-28", 201200.0, 0.0, 201200.0, 0.0, algo_id=ALGO, mode="paper")
    tmp_db.add_equity_sample("2026-12-28", 50690.0, 300.0, 50690.0, 300.0, **real)
    assert ledger.openings(tmp_db, ALGO)["2026-12-28"] == Decimal("50390.00")
    assert [r["equity"] for r in ledger.closing_balances(tmp_db, ALGO, today="2026-12-28")] == [50390.0, 50690.0]


def test_daily_closing_balances_are_the_next_mornings_opening(tmp_db):
    opening(tmp_db, "2026-10-09", 44013.00)
    opening(tmp_db, "2026-10-12", 45291.21)
    tmp_db.add_equity_sample("2026-10-12", 47446.0, 2155.0, 51099.0, 2155.0, algo_id=ALGO)  # mid-trade
    tmp_db.add_equity_sample("2026-10-12", 46984.46, 1693.25, 51099.0, 1693.25, algo_id="other")
    out = ledger.closing_balances(tmp_db, ALGO, live_balance=46910.77, today="2026-10-12")
    assert out == [
        {"session_date": "2026-10-09", "equity": 45291.21, "source": ledger.LEDGER},
        {"session_date": "2026-10-12", "equity": 46910.77, "source": ledger.BALANCE},
    ]


def test_the_real_money_algorithm_is_found(tmp_db):
    tmp_db.add_trade(trade("2026-10-12", -100.0, 70.0, mode="paper", algo="og-test"))
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 80.0))
    assert ledger.live_algo(tmp_db) == ALGO


def test_a_report_counts_one_account_and_draws_one_curve(tmp_db):
    from app import reports

    opening(tmp_db, "2026-10-09", 44013.00)
    opening(tmp_db, "2026-10-12", 45291.21)
    opening(tmp_db, "2026-10-13", 46910.77)
    tmp_db.add_equity_sample("2026-10-12", 39000.0, -1000.0, 40000.0, -1000.0, algo_id="og-test")
    tmp_db.add_trade(trade("2026-10-09", 1417.00, 74.0, entry=159.40, exit_=181.20))
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 80.0))
    tmp_db.add_trade(trade("2026-10-08", -1950.0, 60.0, mode="paper", algo="og-test", entry_ts="2026-10-08T11:00"))
    p = reports.build_payload(tmp_db, None, "2026-10-01", "2026-10-12", "t")
    s = p["summary"]
    assert s["scope"] == "real money" and s["not_counted"] == 1 and s["trades"] == 2
    assert s["net_pnl"] == pytest.approx(1278.21 + 1619.56), "the paper trade stays out of real money"
    assert {e["equity"] for e in p["equity"]} == {44013.00, 45291.21}, "no other account's samples on the curve"
    assert [t["session_date"] for t in p["trades"]] == ["2026-10-12", "2026-10-09", "2026-10-08"]


def test_a_report_never_puts_a_paper_balance_beside_real_money(tmp_db):
    """One algorithm that ran on paper and then on real money: the balances in the report are the account's whose trades
    it counts, and a period without a trade is the real account's, not "paper"."""
    from app import reports

    tmp_db.add_equity_sample("2026-10-08", 700000.0, 0.0, 700000.0, 0.0, algo_id=ALGO, mode="paper")
    tmp_db.add_equity_sample("2026-10-09", 700900.0, 0.0, 700900.0, 0.0, algo_id=ALGO, mode="paper")
    opening(tmp_db, "2026-10-09", 44013.00)
    opening(tmp_db, "2026-10-12", 45291.21)
    tmp_db.add_trade(trade("2026-10-08", 900.0, 60.0, mode="paper"))
    tmp_db.add_trade(trade("2026-10-09", 1417.00, 74.0, entry=159.40, exit_=181.20))
    report = lambda a, b: reports.build_payload(tmp_db, ALGO, a, b, "t")  # noqa: E731
    both = report("2026-10-08", "2026-10-12")
    assert both["summary"]["scope"] == "real money" and both["summary"]["opening_capital"] == 44013.00
    assert [e["equity"] for e in both["equity"]] == [44013.00, 45291.21]
    paper = report("2026-10-08", "2026-10-08")
    assert paper["summary"]["scope"] == "paper" and paper["summary"]["opening_capital"] == 700000.0
    assert [e["equity"] for e in paper["equity"]] == [700000.0]
    quiet = report("2026-10-12", "2026-10-12")
    assert quiet["summary"]["scope"] == "real money" and quiet["summary"]["trades"] == 0
    assert [e["equity"] for e in quiet["equity"]] == [45291.21]


def test_the_opening_balances_stay_fast_as_samples_pile_up(tmp_db):
    """A subquery per sample made this quadratic: two seconds a request after
    three weeks of minute samples, holding up the whole API. It is one indexed
    pass now."""
    import time

    with tmp_db.conn() as c:
        rows = [(f"2026-09-{d:02d}T10:{m // 60:02d}:{m % 60:02d}", f"2026-09-{d:02d}", 45000.0 + m, 0.0,
                 51000.0, float(m), ALGO) for d in range(1, 29) for m in range(400)]
        c.executemany("INSERT INTO equity_samples(ts, session_date, equity, realised_today, peak_equity, day_pl,"
                      " algo_id) VALUES(?,?,?,?,?,?,?)", rows)
        plan = " ".join(r[-1] for r in c.execute(
            "EXPLAIN QUERY PLAN SELECT MIN(id) FROM equity_samples WHERE algo_id = ? GROUP BY session_date",
            (ALGO,)).fetchall())
    assert "idx_equity_algo_session" in plan
    start = time.perf_counter()
    opens = ledger.openings(tmp_db, ALGO)
    assert time.perf_counter() - start < 0.5
    assert len(opens) == 28 and all(v == 45000.0 for v in opens.values())


def test_a_report_chart_gets_a_thinned_curve_with_every_days_open_and_close():
    from app.reports import thin

    pts = [{"ts": f"2026-09-{d:02d}T10:{m // 60:02d}:{m % 60:02d}", "equity": float(m)}
           for d in range(1, 21) for m in range(400)]
    out = thin(pts, 1000)
    assert len(out) <= 1000 + 2 * 20
    for d in range(1, 21):
        day = [p for p in out if p["ts"].startswith(f"2026-09-{d:02d}")]
        assert day[0]["equity"] == 0.0 and day[-1]["equity"] == 399.0
    assert thin(pts[:50], 1000) == pts[:50]


def test_a_fund_transfer_session_is_never_counted_as_matched(tmp_db, tmp_path):
    """16 and 19 Oct 2026: a withdrawal and a deposit of about Rs 47,840. The
    table marked both trades "moved outside trading"; the header said "26 of 27
    matched to Angel", because the v8 money log had one of them's charges."""
    opening(tmp_db, "2026-10-15", 45000.00)
    opening(tmp_db, "2026-10-16", 46500.00)
    opening(tmp_db, "2026-10-19", 46500.00 + 1600.00 - 47841.00)   # withdrawn overnight
    opening(tmp_db, "2026-10-20", 46500.00 + 1600.00 - 47841.00 + 47847.00 - 70.00)
    tmp_db.add_trade(trade("2026-10-15", 1573.69, 73.69))            # an ordinary day
    tmp_db.add_trade(trade("2026-10-16", 1673.69, 73.69, entry_ts="2026-10-16T10:30"))
    tmp_db.add_trade(trade("2026-10-19", 0.00, 70.00, entry_ts="2026-10-19T10:30"))
    folder = tmp_path / ALGO
    folder.mkdir()
    (folder / "gk50k_money.jsonl").write_text(json.dumps({
        "entry_ts": "2026-10-16T10:30", "charges_angel_balance": 73.69, "mode": "live"}) + "\n")

    rows = {t["session_date"]: t for t in ledger.reconcile(tmp_db, tmp_db.trades(), base=tmp_path)}
    assert rows["2026-10-15"]["match"] == ledger.MATCHED
    assert rows["2026-10-16"]["reconciled"] == ledger.BALANCE, "its charges are Angel's"
    assert rows["2026-10-16"]["match"] == ledger.FUND_TRANSFER, "but the row says money moved"
    assert rows["2026-10-19"]["match"] == ledger.FUND_TRANSFER

    s = ledger.stats(list(rows.values()))
    assert (s["n"], s["reconciled"], s["fund_transfer"], s["provisional"]) == (3, 1, 2, 0)
    assert s["reconciled"] + s["fund_transfer"] + s["provisional"] == s["n"]


def test_the_blotter_headline_uses_the_shared_definitions(tmp_db):
    """A breakeven trade is neither a win nor a loss (the header used to count it as lost)."""
    tmp_db.add_trade(trade("2026-10-12", 1000.0, 0.0))
    tmp_db.add_trade(trade("2026-10-13", 0.0, 0.0, entry_ts="2026-10-13T10:30"))
    tmp_db.add_trade(trade("2026-10-14", 0.0, 500.0, entry_ts="2026-10-14T10:30"))
    s = ledger.stats(ledger.reconcile(tmp_db, tmp_db.trades()))
    assert (s["n"], s["wins"], s["losses"], s["breakeven"]) == (3, 1, 1, 1)
    assert s["win_rate"] == pytest.approx(0.3333) and s["profit_factor"] == 2.0 and s["net"] == 500.0


def test_the_reconciliation_summary_says_what_was_matched_against_what_and_when(tmp_db, tmp_path):
    opening(tmp_db, "2026-10-12", 45291.21)
    opening(tmp_db, "2026-10-13", 46910.77)
    tmp_db.add_trade(trade("2026-10-12", 1693.25, 80.0))
    tmp_db.add_trade(trade("2026-10-13", 500.0, 70.0, entry_ts="2026-10-13T10:30"))
    rows = ledger.reconcile(tmp_db, tmp_db.trades(), base=tmp_path)
    assert {t["session_date"]: t.get("reconciled_on") for t in rows} == {"2026-10-12": "2026-10-13",
                                                                          "2026-10-13": None}
    r = ledger.reconciliation_summary(tmp_db, rows, ALGO, base=tmp_path, close_check=None)
    assert (r["trades"], r["matched"], r["provisional"], r["fund_transfer"]) == (2, 1, 1, 0)
    assert r["state"] == "provisional" and r["source"] == "recorded" and r["last_read_at"] is None
    assert r["not_read_reason"] == ("Angel's ledger for 2026-10-13 is read when the next session opens; "
                                    "the program keeps no money log to match it sooner")
    led, log, book = r["sources"]
    assert (led["key"], led["state"], led["scope"], led["day"], led["trades"]) == (
        "angel_ledger", "read", "day", "2026-10-13", 1)
    assert led["last_read_at"]
    assert (log["state"], book["state"], book["detail"]) == ("not_read", "not_read",
                                                             "the after-close check has not run yet")

    # The after-close check: read, not asked, or failed.
    asked = ledger.reconciliation_summary(tmp_db, rows, ALGO, base=tmp_path, close_check={
        "day": "2026-10-13", "ran_at": "2026-10-13T15:45:00", "angel": "asked", "status": "ok", "findings": []})
    assert asked["sources"][2]["state"] == "read" and asked["sources"][2]["last_read_at"] == "2026-10-13T15:45:00"
    failed = ledger.reconciliation_summary(tmp_db, rows, ALGO, base=tmp_path, close_check={
        "day": "2026-10-13", "ran_at": "x", "angel": "could not be asked: Angel did not answer within 240 seconds"})
    assert failed["sources"][2]["state"] == "could_not_read"
    assert failed["sources"][2]["detail"] == "Angel did not answer within 240 seconds"
    skipped = ledger.reconciliation_summary(tmp_db, rows, ALGO, base=tmp_path, close_check={
        "day": "2026-10-13", "ran_at": "x",
        "angel": "not asked: a program is still running, and a second login would log it out"})
    assert skipped["sources"][2]["state"] == "not_read" and skipped["sources"][2]["detail"].startswith("a program")

    # Once the next opening is read, the newest trade is matched per day against Angel's ledger.
    opening(tmp_db, "2026-10-14", 46910.77 + 430.0)
    done = ledger.reconciliation_summary(tmp_db, ledger.reconcile(tmp_db, tmp_db.trades(), base=tmp_path), ALGO,
                                         base=tmp_path, close_check=None)
    assert (done["state"], done["source"], done["scope"], done["not_read_reason"]) == (
        "matched", "angel_ledger", "day", None)
    assert done["last_read_at"] is not None


def test_no_trades_and_no_balance_yet(tmp_db, tmp_path):
    r = ledger.reconciliation_summary(tmp_db, [], ALGO, base=tmp_path, close_check=None)
    assert r["state"] == "no_trades" and r["sources"][0]["state"] == "not_read"
