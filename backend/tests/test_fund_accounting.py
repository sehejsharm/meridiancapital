"""Fund accounting: NAV from recorded equity, capital-account allocation, fees, the HWM, rounding.

Every figure here is made up for the test; nothing comes from a real account.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.fund import accounting, fees, models, nav, views

D = Decimal
NO_FEES = {"mgmt_fee_pct": 0, "perf_fee_pct": 0}


@pytest.fixture
def db(tmp_db):
    models.ensure(tmp_db)
    tmp_db.upsert_algo("alpha", "Alpha")
    return tmp_db


def sample(db, day: str, equity: float, algo: str = "alpha", extra: tuple[float, ...] = ()) -> None:
    """A session's equity marks; the last one is its close."""
    for e in (*extra, equity):
        db.add_equity_sample(day, e, 0.0, e, 0.0, algo_id=algo)


def fund(db, inception: str, terms: dict | None = None, algos=("alpha",)) -> int:
    f = models.create_fund(db, "Test Fund", inception, terms, "owner")
    for a in algos:
        models.add_algo(db, f["id"], a, "owner")
    return f["id"]


def investor(db, name: str, fee_exempt: bool = False) -> int:
    return models.create_investor(db, "owner", name, fee_exempt=fee_exempt)["id"]


def tx(db, fid: int, iid: int | None, kind: str, amount, day: str, algo: str | None = None) -> None:
    models.insert_transaction(db, fid, iid, kind, D(str(amount)), day, "", algo, "owner")


def row(b: accounting.Books, day: str) -> dict:
    return b.rows[b.days.index(day)]


def acct(b: accounting.Books, iid: int, day: str) -> dict:
    return b.accounts[iid][b.days.index(day)]


def assert_identity(b: accounting.Books) -> None:
    for i, r in enumerate(b.rows):
        capital = sum((b.accounts[iid][i]["capital"] for iid in b.accounts), D(0))
        assert capital + b.manager[i] == r["nav"], (r["date"], capital, b.manager[i], r["nav"])
    assert not [p for p in b.problems if "does not equal" in p]


# ── NAV ──────────────────────────────────────────────────────────────────────
def test_closing_equity_is_the_last_sample_of_each_session(db):
    sample(db, "2026-01-05", 101_000, extra=(100_000, 103_500))
    sample(db, "2026-01-06", 99_000.555, extra=(102_000,))
    assert nav.closing_equity(db, "alpha") == {"2026-01-05": D("101000.00"), "2026-01-06": D("99000.56")}


def paper(db, day: str, opening: float, profit: float, algo: str = "alpha") -> None:
    """A session on paper: Angel's real balance that morning, then the same with a paper trade's result on top."""
    db.add_equity_sample(day, opening, 0.0, opening, 0.0, algo_id=algo, mode="paper")
    db.add_equity_sample(day, opening + profit, profit, opening + max(profit, 0), profit, algo_id=algo, mode="paper")


def test_a_paper_trade_never_reaches_the_nav(db):
    """On paper the program reports Angel's real balance with the paper result on top. The NAV took that last figure
    of the day, so a paper win or loss stood in the clients' NAV until the next real-money session."""
    fid = fund(db, "2026-12-23", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-12-23")
    sample(db, "2026-12-23", 100_000)
    paper(db, "2026-12-29", 100_000, -2_500)
    paper(db, "2026-12-30", 100_000, 4_000)
    db.add_equity_sample("2026-12-31", 101_200, 1_200, 101_200, 1_200, algo_id="alpha", mode="live")
    b = accounting.build(db, fid, "2026-12-31")
    assert [row(b, d)["nav"] for d in ("2026-12-29", "2026-12-30", "2026-12-31")] == [D("100000"), D("100000"), D("101200")]
    assert [b.algo_pnl["alpha"][d] for d in ("2026-12-29", "2026-12-30", "2026-12-31")] == [D(0), D(0), D("1200")]
    assert acct(b, a, "2026-12-30")["capital"] == D("100000")
    assert_identity(b)


def test_a_paper_day_is_a_day_without_a_session(db):
    """It used to close at the balance the program had that morning, taken for Angel's. A program that keeps a paper
    account of its own (docs/templates does) then put that account into the partners' NAV. What Angel takes for the
    last real trade is in the next real-money balance."""
    fid = fund(db, "2026-12-23", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-12-23")
    sample(db, "2026-12-23", 101_000)
    paper(db, "2026-12-24", 200_000, 700)                           # its own paper account
    paper(db, "2026-12-28", 100_940, -900)                          # or Angel's balance: nothing says which
    assert nav.closing_equity(db, "alpha") == {"2026-12-23": D("101000.00")}
    b = accounting.build(db, fid, "2026-12-28")
    assert {row(b, d)["nav"] for d in ("2026-12-24", "2026-12-28")} == {D("101000.00")}
    assert "2026-12-24" not in b.session_days
    sample(db, "2026-12-29", 100_940)
    b = accounting.build(db, fid, "2026-12-29")
    assert (row(b, "2026-12-29")["nav"], row(b, "2026-12-29")["gross_pnl"]) == (D("100940.00"), D("-60.00"))


def test_real_money_and_paper_on_one_day_close_at_the_real_figure(db):
    """Real money in the morning and a new version on paper after it, or the other way round."""
    db.add_equity_sample("2026-12-24", 100_300, 300, 100_300, 300, algo_id="alpha", mode="live")
    paper(db, "2026-12-24", 100_250, 900)
    paper(db, "2026-12-28", 100_250, -900)
    db.add_equity_sample("2026-12-28", 100_800, 550, 100_800, 550, algo_id="alpha", mode="live")
    assert nav.closing_equity(db, "alpha") == {"2026-12-24": D("100300.00"), "2026-12-28": D("100800.00")}


def test_an_algorithm_that_only_ever_ran_on_paper_is_worth_no_money(db):
    """A fund with an algorithm on paper in it had the whole paper balance in the firm's assets and, with no
    contribution behind it, in its profit."""
    paper(db, "2026-12-28", 50_000, 500)
    paper(db, "2026-12-29", 50_500, -200)
    assert nav.closing_equity(db, "alpha") == {} and nav.on_paper_only(db, "alpha")
    assert nav.closing_equity(db, "alpha", paper=True) == {"2026-12-28": D("50500.00"), "2026-12-29": D("50300.00")}
    fid = fund(db, "2026-12-28", NO_FEES)
    b = accounting.build(db, fid, "2026-12-29")
    assert [(r["nav"], r["gross_pnl"]) for r in b.rows] == [(D(0), D(0))] * 2 and not b.session_days
    # Money put into it before it trades real money is worth what was put in, whatever happens on paper.
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 20_000, "2026-12-29")
    b = accounting.build(db, fid, "2026-12-29")
    assert row(b, "2026-12-29")["nav"] == acct(b, a, "2026-12-29")["value"] == D("20000.00")
    assert row(b, "2026-12-29")["gross_pnl"] == 0
    assert_identity(b)
    # And from its first day on real money, Angel's balance.
    sample(db, "2026-12-30", 20_150)
    assert not nav.on_paper_only(db, "alpha")
    b = accounting.build(db, fid, "2026-12-30")
    assert (row(b, "2026-12-30")["nav"], row(b, "2026-12-30")["gross_pnl"]) == (D("20150.00"), D("150.00"))


def test_an_algorithm_without_a_balance_is_not_called_paper(db):
    assert nav.closing_equity(db, "alpha") == {} and not nav.on_paper_only(db, "alpha")


def test_an_older_database_learns_which_days_were_paper(tmp_path, monkeypatch):
    """Balances stored before the column existed take their mode from the run that wrote them."""
    import sqlite3

    from shared.db import Database

    path = tmp_path / "old.db"
    db = Database(path)
    for ts, mode in (("2026-12-23T09:05:00", "live"), ("2026-12-24T09:05:00", "live"), ("2026-12-24T11:37:00", "paper"), ("2026-12-28T09:05:00", "paper")):
        with db.conn() as c:
            c.execute("INSERT INTO engine_runs(started_ts, pid, mode, trigger, algo_id) VALUES(?, 1, ?, 'x', 'alpha')", (ts, mode))
            c.execute("INSERT INTO engine_runs(started_ts, pid, mode, trigger, algo_id) VALUES(?, 2, 'live', 'x', 'beta')", (ts,))
    marks = (("2026-12-23T15:30:00", 100_000, 0, "alpha"), ("2026-12-24T11:30:00", 100_300, 300, "alpha"), ("2026-12-24T15:30:00", 101_000, 700, "alpha"),
             ("2026-12-28T15:30:00", 104_000, 3_700, "alpha"), ("2026-12-28T15:30:00", 50_000, 100, "beta"))
    con = sqlite3.connect(path)
    con.executescript("DROP INDEX idx_equity_real; ALTER TABLE equity_samples DROP COLUMN mode;")
    con.executemany("INSERT INTO equity_samples(ts, session_date, equity, day_pl, algo_id) VALUES(?, substr(?1, 1, 10), ?, ?, ?)", marks)
    con.commit()
    con.close()
    monkeypatch.setattr("shared.db._initialised", set())            # the server restarts on the new code
    db = Database(path)
    assert nav.closing_equity(db, "alpha") == {"2026-12-23": D("100000.00"), "2026-12-24": D("100300.00")}
    assert nav.closing_equity(db, "beta") == {"2026-12-28": D("50000.00")}


def test_nav_carries_forward_over_days_without_a_session(db):
    fid = fund(db, "2026-01-02", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-01-02")
    sample(db, "2026-01-02", 100_000)                    # Friday
    sample(db, "2026-01-05", 102_000)                    # Monday; the weekend carries Friday's close
    b = accounting.build(db, fid, "2026-01-07")
    for d in ("2026-01-03", "2026-01-04"):
        assert row(b, d)["nav"] == D("100000.00") and row(b, d)["gross_pnl"] == 0 and not row(b, d)["session"]
    assert row(b, "2026-01-05")["gross_pnl"] == D("2000.00")
    assert row(b, "2026-01-07")["nav"] == D("102000.00") and row(b, "2026-01-07")["gross_pnl"] == 0
    assert_identity(b)


def test_a_deposit_before_the_first_session_or_on_a_weekend_is_not_profit_or_loss(db):
    fid = fund(db, "2026-01-01", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 50_000, "2026-01-01")            # money in before the program first runs
    sample(db, "2026-01-02", 50_250)
    tx(db, fid, a, "contribution", 25_000, "2026-01-03")            # Saturday deposit
    sample(db, "2026-01-05", 75_300)
    b = accounting.build(db, fid, "2026-01-05")
    assert [row(b, d)["gross_pnl"] for d in b.days] == [D(0), D("250.00"), D(0), D(0), D("50.00")]
    assert row(b, "2026-01-03")["nav"] == D("75250.00")
    assert acct(b, a, "2026-01-05")["capital"] == D("75300.00")
    assert_identity(b)


# ── allocation ───────────────────────────────────────────────────────────────
def test_allocation_with_mid_period_contributions_and_redemptions(db):
    fid = fund(db, "2026-02-02", NO_FEES)
    a, b_ = investor(db, "A"), investor(db, "B")
    tx(db, fid, a, "contribution", 100_000, "2026-02-02")
    sample(db, "2026-02-02", 100_000)
    sample(db, "2026-02-03", 110_000)                               # A alone: +10,000
    tx(db, fid, b_, "contribution", 110_000, "2026-02-04")
    sample(db, "2026-02-04", 231_000)                               # +11,000 on 220,000: half each
    tx(db, fid, a, "redemption", 57_750, "2026-02-05")
    sample(db, "2026-02-05", 173_250 + 1_732.50)                    # +1% on what is left
    bk = accounting.build(db, fid, "2026-02-05")
    assert acct(bk, a, "2026-02-03")["capital"] == D("110000.00")
    assert acct(bk, a, "2026-02-04")["pnl"] == D("5500.00") and acct(bk, b_, "2026-02-04")["pnl"] == D("5500.00")
    assert acct(bk, a, "2026-02-05")["redemptions"] == D("57750.00")
    # After the redemption A holds 57,750 and B 115,500: one third and two thirds of the 1,732.50.
    assert acct(bk, a, "2026-02-05")["pnl"] == D("577.50")
    assert acct(bk, b_, "2026-02-05")["pnl"] == D("1155.00")
    assert acct(bk, a, "2026-02-05")["capital"] == D("58327.50")
    assert bk.manager[-1] == 0
    # Time-weighted: A and B both made 1% on the last day; A is up 10% * 5% * 1% since inception.
    assert acct(bk, a, "2026-02-05")["return"] == D("0.01")
    assert round(float(acct(bk, a, "2026-02-05")["growth"]), 6) == round(1.10 * 1.05 * 1.01, 6)
    assert row(bk, "2026-02-05")["flows"] == D("-57750.00")
    assert_identity(bk)


def test_a_redemption_beyond_the_value_is_flagged(db):
    fid = fund(db, "2026-02-02", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 1_000, "2026-02-02")
    tx(db, fid, a, "redemption", 1_500, "2026-02-03")
    b = accounting.build(db, fid, "2026-02-03")
    assert any("exceeds" in p for p in b.problems)
    assert_identity(b)


# ── the capital each partner has in: a payout is profit first ───────────────
def money(b: accounting.Books, iid: int) -> dict:
    """A partner's money, checked: put in + profit made - paid out = in the fund now = capital still in + profit in it."""
    m = {k: D(str(v)) for k, v in views.money_of(b, iid).items()}
    assert m["contributed"] + m["pnl"] - m["distributed"] == m["current_value"] == m["capital_in"] + m["profit_in"], m
    assert m["paid_from_profit"] + m["paid_from_capital"] == m["distributed"] and m["realised"] + m["unrealised"] == m["pnl"], m
    return m


def test_taking_a_profit_out_leaves_a_partners_share_as_it_was(db):
    """Two partners put in the same and one takes its profit out: the page then made it the smaller owner of the two.
    That share is of the money in the fund, by which a day's result is shared out. What each of them owns is its part
    of the capital."""
    fid = fund(db, "2026-02-02", NO_FEES)
    a, b_ = investor(db, "A"), investor(db, "B")
    tx(db, fid, a, "contribution", 50_050, "2026-02-02")
    tx(db, fid, b_, "contribution", 50_000, "2026-02-02")
    sample(db, "2026-02-02", 102_051)                               # +2%
    tx(db, fid, a, "distribution", 1_000, "2026-02-03")             # of the 1,001 A made
    sample(db, "2026-02-03", 101_051 + 2_021.02)                    # +2% on what is there
    b = accounting.build(db, fid, "2026-02-03")
    ma, mb = money(b, a), money(b, b_)
    assert (ma["capital_in"], ma["paid_from_profit"], ma["paid_from_capital"]) == (D("50050"), D("1000"), D(0))
    assert (ma["share_of_capital_pct"], mb["share_of_capital_pct"]) == (D("50.025"), D("49.975"))
    assert ma["share_of_fund_pct"] < 50 < mb["share_of_fund_pct"], "B left its profit in, so B earns on more"
    assert (ma["pnl"], mb["pnl"]) == (D("1001") + D("1001.02"), D("1000") + D("1020"))      # by the money in the fund
    assert ma["profit_in"] == D("1002.02") and mb["profit_in"] == D("2020")
    assert_identity(b)


def test_what_is_more_than_the_profit_comes_out_of_the_capital(db):
    fid = fund(db, "2026-02-02", NO_FEES)
    a, b_ = investor(db, "A"), investor(db, "B")
    for i in (a, b_):
        tx(db, fid, i, "contribution", 10_000, "2026-02-02")
    sample(db, "2026-02-02", 22_000)                                # 1,000 each
    tx(db, fid, a, "redemption", 4_000, "2026-02-03")
    b = accounting.build(db, fid, "2026-02-03")
    m = money(b, a)
    assert (m["paid_from_profit"], m["paid_from_capital"], m["capital_in"], m["profit_in"]) == (D(1000), D(3000), D(7000), D(0))
    assert m["share_of_capital_pct"] == D("41.1765") and money(b, b_)["share_of_capital_pct"] == D("58.8235")   # 7 to 10
    [out] = [t for t in views.tx_rows(db, models.transactions(db, investor_id=a)) if t["type"] == "redemption"]
    assert (out["from_profit"], out["from_capital"], out["capital_in"]) == (1000.0, 3000.0, 7000.0)


@pytest.mark.parametrize("payouts, left", [([4_500], "5000"), ([9_000], "0"), ([3_000, 3_000, 3_000], "0")])
def test_at_a_loss_a_payout_takes_its_part_of_the_loss_with_it(db, payouts, left):
    """10,000 put in and worth 9,000: half of the account paid out is half of the capital gone, not 4,500 of it."""
    fid = fund(db, "2026-02-02", NO_FEES)
    a, b_ = investor(db, "A"), investor(db, "B")
    for i in (a, b_):
        tx(db, fid, i, "contribution", 10_000, "2026-02-02")
    sample(db, "2026-02-02", 18_000)
    for p in payouts:
        tx(db, fid, a, "redemption", p, "2026-02-03")
    b = accounting.build(db, fid, "2026-02-03")
    m = money(b, a)
    assert m["capital_in"] == D(left) and m["paid_from_profit"] == 0 and m["paid_from_capital"] == sum(payouts)
    assert money(b, b_)["capital_in"] == D(10_000)
    last = views.tx_rows(db, models.transactions(db, investor_id=a))[-1]
    assert D(str(last["capital_in"])) == D(left)


def test_one_days_lines_run_from_the_contribution_to_the_payout_however_they_were_booked(db):
    """The capital beside each line is the one after it in the order the pages show, so the day's last line is what is
    in the fund: a payout booked before the same day's contribution left it at the wrong one."""
    fid = fund(db, "2026-02-02", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 10_000, "2026-02-02")
    sample(db, "2026-02-02", 10_000)
    tx(db, fid, a, "distribution", 500, "2026-02-03")               # booked in the wrong order on purpose
    tx(db, fid, a, "redemption", 1_500, "2026-02-03")
    tx(db, fid, a, "contribution", 5_000, "2026-02-03")
    rows = views.tx_rows(db, models.transactions(db, investor_id=a))
    assert [(r["type"], r["capital_in"]) for r in rows] == [
        ("contribution", 10_000.0), ("distribution", 13_000.0), ("redemption", 13_500.0), ("contribution", 15_000.0)]
    assert money(accounting.build(db, fid, "2026-02-03"), a)["capital_in"] == D(13_000)


def test_the_profit_of_the_day_itself_can_be_taken(db):
    """The books take a payout at the last close, before the day's result. A profit made in the morning and paid out in
    the afternoon was then capital; and one paid out in the morning of a day that ends lower stays a profit."""
    fid = fund(db, "2026-02-02", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 10_000, "2026-02-02")
    sample(db, "2026-02-02", 10_000)
    tx(db, fid, a, "distribution", 500, "2026-02-03")
    sample(db, "2026-02-03", 10_100)                                # made 600 and paid out 500 of it
    b = accounting.build(db, fid, "2026-02-03")
    assert (money(b, a)["capital_in"], money(b, a)["paid_from_profit"]) == (D(10_000), D(500))
    tx(db, fid, a, "distribution", 100, "2026-02-04")               # the 100 left of it
    sample(db, "2026-02-04", 9_300)                                 # and then a loss of 700
    b = accounting.build(db, fid, "2026-02-04")
    assert (money(b, a)["capital_in"], money(b, a)["paid_from_profit"], money(b, a)["profit_in"]) == (D(10_000), D(600), D(-700))


def test_a_payout_on_the_day_of_the_first_contribution(db):
    fid = fund(db, "2026-02-02", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 10_000, "2026-02-02")
    tx(db, fid, a, "redemption", 4_000, "2026-02-02")
    b = accounting.build(db, fid, "2026-02-02")
    assert (money(b, a)["capital_in"], money(b, a)["paid_from_capital"]) == (D(6_000), D(4_000))


def test_the_open_trade_is_the_unrealised_part_of_a_partners_profit(db):
    """Realised and unrealised come from one balance: the last real-money one, with what the open trade adds to it."""
    fid = fund(db, "2026-02-02", NO_FEES)
    a, b_ = investor(db, "A"), investor(db, "B")
    tx(db, fid, a, "contribution", 10_000, "2026-02-02")
    tx(db, fid, b_, "contribution", 30_000, "2026-02-02")
    sample(db, "2026-02-02", 41_000)
    db.add_equity_sample("2026-02-03", 41_800, 0.0, 41_800, 800, algo_id="alpha", mode="live", unrealised=800.0)
    db.add_equity_sample("2026-02-03", 90_000, 0.0, 90_000, 0.0, algo_id="alpha", mode="paper", unrealised=5_000.0)
    b = accounting.build(db, fid, "2026-02-03")
    assert b.open_pnl == D("800.00")
    assert [(money(b, i)["realised"], money(b, i)["unrealised"]) for i in (a, b_)] == [(D(250), D(200)), (D(750), D(600))]
    assert views.partners(db, b)["open_trade"] is True
    db.add_equity_sample("2026-02-03", 41_600, 600.0, 41_800, 600, algo_id="alpha", mode="live")       # sold
    b = accounting.build(db, fid, "2026-02-03")
    assert [(money(b, i)["realised"], money(b, i)["unrealised"]) for i in (a, b_)] == [(D(400), D(0)), (D(1200), D(0))]
    assert views.partners(db, b)["open_trade"] is False


def test_what_the_partners_have_adds_up_to_the_fund(db):
    """The table of who has what: its lines, the fees taken from the partners and still there, and the NAV."""
    fid = fund(db, "2026-01-01", {"mgmt_fee_pct": 2, "perf_fee_pct": 20, "crystallization": "quarterly"})
    house, client, gone = investor(db, "House", fee_exempt=True), investor(db, "Client"), investor(db, "Gone")
    for i, amount in ((house, 50_000), (client, 40_000), (gone, 10_000)):
        tx(db, fid, i, "contribution", amount, "2026-01-01")
    promised = investor(db, "Promised only")
    models.add_commitment(db, promised, fid, 5_000, "2026-01-01", "owner")
    sample(db, "2026-01-01", 100_000)
    sample(db, "2026-02-02", 110_000)
    left = accounting.build(db, fid, "2026-02-02").accounts[gone][-1]["value"]
    tx(db, fid, gone, "redemption", left, "2026-02-03")
    sample(db, "2026-02-03", 110_000 - float(left) + 1_500)
    b = accounting.build(db, fid, "2026-02-03")
    p = views.partners(db, b)
    assert [r["investor_id"] for r in p["rows"]] == [house, client, gone], "whoever has most in first; not who only promised"
    assert p["nav"] == round(p["total"]["current_value"] + p["fees_in_fund"], 2) and p["fees_in_fund"] > 0
    assert sum(r["share_of_capital_pct"] for r in p["rows"]) == pytest.approx(100, abs=0.001)
    assert p["rows"][2]["capital_in"] == 0 and p["rows"][2]["share_of_capital_pct"] == 0 and p["rows"][2]["pnl"] > 0
    for i in (house, client, gone):
        money(b, i)
    assert_identity(b)


# ── management fee ───────────────────────────────────────────────────────────
def test_management_fee_accrues_daily_on_capital(db):
    fid = fund(db, "2026-03-01", {"mgmt_fee_pct": 2, "perf_fee_pct": 0})
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 1_000_000, "2026-03-01")
    sample(db, "2026-03-02", 1_000_000)
    b = accounting.build(db, fid, "2026-03-03")
    assert acct(b, a, "2026-03-01")["mgmt_fee"] == D("54.79")        # 1,000,000 x 2% / 365
    # The next day's fee is on the capital after the first: 999,945.21 x 2% / 365 = 54.79.
    assert acct(b, a, "2026-03-02")["mgmt_fee"] == D("54.79")
    assert b.manager[b.days.index("2026-03-02")] - b.manager[0] == D("54.79")
    assert row(b, "2026-03-01")["mgmt_fee"] == D("54.79")
    assert_identity(b)


def test_management_fee_on_committed_capital(db):
    fid = fund(db, "2026-03-01", {"mgmt_fee_pct": 3.65, "perf_fee_pct": 0, "mgmt_fee_basis": "committed"})
    a = investor(db, "A")
    models.add_commitment(db, a, fid, 2_000_000, "2026-03-01", "owner")
    tx(db, fid, a, "contribution", 500_000, "2026-03-01")
    b = accounting.build(db, fid, "2026-03-02")
    assert acct(b, a, "2026-03-01")["mgmt_fee"] == D("200.00")       # 2,000,000 x 3.65% / 365
    assert acct(b, a, "2026-03-02")["committed"] == D("2000000")
    assert_identity(b)


def test_fee_exempt_house_pays_no_fees(db):
    fid = fund(db, "2026-04-01", {"mgmt_fee_pct": 2, "perf_fee_pct": 20, "crystallization": "quarterly"})
    house, client = investor(db, "House", fee_exempt=True), investor(db, "Client")
    tx(db, fid, house, "contribution", 500_000, "2026-04-01")
    tx(db, fid, client, "contribution", 500_000, "2026-04-01")
    sample(db, "2026-04-01", 1_000_000)
    sample(db, "2026-06-30", 1_200_000)
    b = accounting.build(db, fid, "2026-06-30")
    h, c = b.totals[house], b.totals[client]
    assert h.mgmt_paid == 0 and h.perf_paid == 0 and h.accrued == 0
    assert c.mgmt_paid > 0 and c.perf_paid > 0
    assert_identity(b)


# ── performance fee and the high-water mark ──────────────────────────────────
def test_performance_fee_after_a_loss_and_recovery_crystallizes_at_quarter_end(db):
    fid = fund(db, "2026-01-01", {"mgmt_fee_pct": 0, "perf_fee_pct": 20, "crystallization": "quarterly"})
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-01-01")
    sample(db, "2026-01-01", 100_000)
    sample(db, "2026-02-02", 90_000)                                 # a loss: nothing accrues
    sample(db, "2026-03-02", 105_000)                                # recovery past the HWM
    b = accounting.build(db, fid, "2026-07-31")
    assert acct(b, a, "2026-02-02")["perf_fee_accrued"] == 0
    assert acct(b, a, "2026-03-02")["perf_fee_accrued"] == D("1000.00")   # 20% of 5,000 over the HWM
    q1 = acct(b, a, "2026-03-31")
    assert q1["perf_fee_crystallized"] == D("1000.00") and q1["capital"] == D("104000.00")
    assert q1["hwm"] == D("104000.00") and q1["perf_fee_accrued"] == 0
    assert row(b, "2026-03-31")["perf_fee_crystallized"] == D("1000.00")
    assert b.manager[b.days.index("2026-03-31")] == D("1000.00")
    assert [e["reason"] for e in b.events] == ["period_end"]
    assert_identity(b)


def test_no_fee_until_a_loss_is_made_back_above_the_hwm(db):
    fid = fund(db, "2026-01-01", {"mgmt_fee_pct": 0, "perf_fee_pct": 20, "crystallization": "quarterly"})
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-01-01")
    sample(db, "2026-01-01", 100_000)
    sample(db, "2026-03-30", 80_000)                                 # down 20% at the quarter end
    sample(db, "2026-05-04", 99_000)                                 # most of the way back: still under
    sample(db, "2026-06-01", 110_000)                                # 10,000 over the original HWM
    b = accounting.build(db, fid, "2026-06-30")
    q1 = acct(b, a, "2026-03-31")
    assert q1["perf_fee_crystallized"] == 0 and q1["hwm"] == D("100000.00")   # the HWM does not reset down
    assert acct(b, a, "2026-05-04")["perf_fee_accrued"] == 0
    q2 = acct(b, a, "2026-06-30")
    assert q2["perf_fee_crystallized"] == D("2000.00") and q2["hwm"] == D("108000.00")
    assert_identity(b)


def test_hwm_rises_with_contributions(db):
    fid = fund(db, "2026-01-01", {"mgmt_fee_pct": 0, "perf_fee_pct": 20})
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-01-01")
    sample(db, "2026-01-01", 100_000)
    sample(db, "2026-01-02", 110_000)
    tx(db, fid, a, "contribution", 50_000, "2026-01-05")
    sample(db, "2026-01-05", 160_000)
    b = accounting.build(db, fid, "2026-01-05")
    last = acct(b, a, "2026-01-05")
    assert last["hwm"] == D("150000.00") and last["perf_fee_accrued"] == D("2000.00")


def test_a_redemption_crystallizes_its_share_of_the_accrued_fee(db):
    fid = fund(db, "2026-01-01", {"mgmt_fee_pct": 0, "perf_fee_pct": 20})
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-01-01")
    sample(db, "2026-01-01", 100_000)
    sample(db, "2026-01-02", 120_000)                                # accrued 4,000; value 116,000
    tx(db, fid, a, "redemption", 58_000, "2026-01-05")               # half the value
    sample(db, "2026-01-05", 62_000)
    b = accounting.build(db, fid, "2026-01-05")
    assert acct(b, a, "2026-01-02")["perf_fee_accrued"] == D("4000.00")
    day = acct(b, a, "2026-01-05")
    assert day["perf_fee_crystallized"] == D("2000.00")
    assert day["capital"] == D("60000.00") and day["hwm"] == D("50000.00")
    assert day["perf_fee_accrued"] == D("2000.00")                    # the other half still accrues
    assert day["value"] == D("58000.00") and day["net_pnl"] == 0     # the redemption itself is no P&L
    assert b.events == [{"date": "2026-01-05", "investor_id": a, "amount": D("2000.00"), "reason": "redemption"}]
    assert_identity(b)


def test_quarterly_and_annual_crystallization(db):
    db.upsert_algo("beta", "Beta")
    q = fund(db, "2026-04-01", {"mgmt_fee_pct": 0, "perf_fee_pct": 20, "crystallization": "quarterly"})
    y = fund(db, "2026-04-01", {"mgmt_fee_pct": 0, "perf_fee_pct": 20, "crystallization": "annual"}, algos=("beta",))
    a, b_ = investor(db, "A"), investor(db, "B")
    tx(db, q, a, "contribution", 100_000, "2026-04-01")
    tx(db, y, b_, "contribution", 100_000, "2026-04-01")
    for algo in ("alpha", "beta"):
        sample(db, "2026-04-01", 100_000, algo)
        sample(db, "2026-05-04", 110_000, algo)
    bq, by = accounting.build(db, q, "2027-03-31"), accounting.build(db, y, "2027-03-31")
    assert [e["date"] for e in bq.events] == ["2026-06-30"]
    assert acct(bq, a, "2026-06-30")["perf_fee_crystallized"] == D("2000.00")
    # Annual (financial year to March): accrued all year, crystallized on 31 March.
    assert acct(by, b_, "2026-06-30")["perf_fee_crystallized"] == 0
    assert acct(by, b_, "2026-12-31")["perf_fee_accrued"] == D("2000.00")
    assert [e["date"] for e in by.events] == ["2027-03-31"]
    assert fees.is_period_end("2026-12-31", {"crystallization": "annual", "year_end_month": 12})
    assert not fees.is_period_end("2026-12-30", {"crystallization": "quarterly", "year_end_month": 12})
    assert fees.is_period_end("2026-09-30", {"crystallization": "quarterly", "year_end_month": 3})


def test_hurdle_and_a_manual_crystallization(db):
    fid = fund(db, "2026-01-01", {"mgmt_fee_pct": 0, "perf_fee_pct": 20, "hurdle_pct": 5})
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 100_000, "2026-01-01")
    sample(db, "2026-01-01", 100_000)
    sample(db, "2026-01-02", 104_000)                                # under the 5% hurdle
    sample(db, "2026-01-05", 115_000)
    models.add_crystallization(db, fid, "2026-01-06", "owner")
    b = accounting.build(db, fid, "2026-01-07")
    assert acct(b, a, "2026-01-02")["perf_fee_accrued"] == 0
    assert acct(b, a, "2026-01-05")["perf_fee_accrued"] == D("2000.00")   # 20% of (115,000 - 105,000)
    assert acct(b, a, "2026-01-06")["perf_fee_crystallized"] == D("2000.00")
    assert b.events[0]["reason"] == "manual"


def test_terms_change_only_from_their_effective_date(db):
    fid = fund(db, "2026-03-01", {"mgmt_fee_pct": 3.65, "perf_fee_pct": 0})
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 1_000_000, "2026-03-01")
    models.update_fund(db, fid, "owner", terms={"mgmt_fee_pct": 0}, terms_effective="2026-03-03")
    b = accounting.build(db, fid, "2026-03-04")
    fees_by_day = [acct(b, a, d)["mgmt_fee"] for d in b.days]
    assert fees_by_day[0] == D("100.00") and fees_by_day[1] > 0 and fees_by_day[2:] == [0, 0]


# ── rounding ─────────────────────────────────────────────────────────────────
def test_investor_capital_plus_manager_equals_nav_exactly_every_day(db):
    db.upsert_algo("beta", "Beta")
    fid = fund(db, "2026-01-01", {"mgmt_fee_pct": 2.5, "perf_fee_pct": 17.5, "crystallization": "quarterly",
                                  "hurdle_pct": 1.25}, algos=("alpha", "beta"))
    ids = [investor(db, "A"), investor(db, "B"), investor(db, "House", fee_exempt=True)]
    tx(db, fid, ids[0], "contribution", "333333.33", "2026-01-01", "alpha")
    tx(db, fid, ids[1], "contribution", "100000.01", "2026-01-01", "beta")
    tx(db, fid, ids[2], "contribution", "77777.77", "2026-01-02", "alpha")
    eq_a, eq_b = 333_333.33, 100_000.01
    import random

    rng = random.Random(7)
    from datetime import date, timedelta

    start = date(2026, 1, 2)
    for k in range(150):
        d = (start + timedelta(days=k)).isoformat()
        if (start + timedelta(days=k)).weekday() >= 5:
            continue
        if d == "2026-01-02":
            eq_a += 77_777.77
        eq_a *= 1 + rng.uniform(-0.009, 0.015)
        eq_b *= 1 + rng.uniform(-0.011, 0.012)
        sample(db, d, round(eq_a, 2), "alpha")
        if k % 3:
            sample(db, d, round(eq_b, 2), "beta")
        if k == 40:
            tx(db, fid, ids[1], "redemption", "12345.67", d, "beta")
            eq_b -= 12_345.67
        if k == 75:
            tx(db, fid, ids[0], "distribution", "10000.03", d, "alpha")
            eq_a -= 10_000.03
        if k == 90:
            tx(db, fid, None, "fee_payment", "1000.00", d, "alpha")
            eq_a -= 1_000
    b = accounting.build(db, fid, "2026-06-30")
    assert_identity(b)
    for i in ids:
        money(b, i)
        assert all(0 <= r["principal"] <= b.totals[i].contributed for r in b.accounts[i])
    assert row(b, "2026-01-01")["gross_pnl"] == 0          # cash in, no session yet: no P&L
    # Pro rata: the fee-exempt house and a fee payer make the same gross return each day.
    for i in range(2, len(b.days)):
        caps = [b.accounts[k][i - 1]["capital"] + b.accounts[k][i]["contributions"] for k in (ids[0], ids[2])]
        if all(c > 0 for c in caps) and not b.accounts[ids[0]][i]["redemptions"] + b.accounts[ids[0]][i]["distributions"]:
            r0, r2 = (float(b.accounts[k][i]["pnl"] / c) for k, c in zip((ids[0], ids[2]), caps))
            assert abs(r0 - r2) < 2e-5, b.days[i]
    assert len(b.events) >= 1 and b.totals[ids[2]].mgmt_paid == 0
    assert all(r["nav"] == r["nav"].quantize(D("0.01")) for r in b.rows)


def test_pnl_shares_round_to_the_paisa_with_the_residual_to_the_manager(db):
    fid = fund(db, "2026-01-01", NO_FEES)
    ids = [investor(db, n) for n in ("A", "B", "C")]
    for i in ids:
        tx(db, fid, i, "contribution", 100, "2026-01-01")
    sample(db, "2026-01-01", 300)
    sample(db, "2026-01-02", 301)                                    # one rupee over three equal accounts
    b = accounting.build(db, fid, "2026-01-02")
    assert [acct(b, i, "2026-01-02")["pnl"] for i in ids] == [D("0.33")] * 3
    assert b.manager[-1] == D("0.01")
    assert_identity(b)


def test_the_cache_follows_every_change_the_books_depend_on(db):
    fid = fund(db, "2026-01-01", NO_FEES)
    a = investor(db, "A")
    tx(db, fid, a, "contribution", 1_000, "2026-01-01")
    first = accounting.build(db, fid, "2026-01-02")
    assert accounting.build(db, fid, "2026-01-02") is first
    tx(db, fid, a, "contribution", 500, "2026-01-02")
    assert accounting.build(db, fid, "2026-01-02").totals[a].contributed == D("1500.00")
    models.void_transaction(db, 2, "owner")
    assert accounting.build(db, fid, "2026-01-02").totals[a].contributed == D("1000.00")
    sample(db, "2026-01-02", 1_100)
    assert accounting.build(db, fid, "2026-01-02").totals[a].capital == D("1100.00")
    models.update_investor(db, a, "owner", {"fee_exempt": True})
    assert accounting.build(db, fid, "2026-01-02").totals[a].fee_exempt is True
