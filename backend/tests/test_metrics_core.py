"""Golden fixture for app.metrics_core: every figure worked out by hand.

The fixture: one real-money account, opening balance Rs 100,000 on 2 Nov 2026,
six closed trades (one a day, except two on 4 Nov), and five sessions on record.

    session     opening     trades (net, Angel's where reconciled)
    2026-11-02  100,000     +2,000
    2026-11-03  102,000     -1,000
    2026-11-04  101,000     +500, -3,000      (day -2,500)
    2026-11-05   98,500     (no trade)
    2026-11-06   98,500     +4,000, then a breakeven 0

The arithmetic is written out beside each assertion.
"""

from __future__ import annotations

import math

import pytest

from app import metrics_core as core

OPEN = {"2026-11-02": 100000.0, "2026-11-03": 102000.0, "2026-11-04": 101000.0,
        "2026-11-05": 98500.0, "2026-11-06": 98500.0}


def t(day, hhmm, net, net_angel=None, mode="live"):
    return {"session_date": day, "entry_ts": f"{day}T{hhmm}", "exit_ts": f"{day}T{hhmm[:2]}:59", "mode": mode,
            "net": net, "net_angel": net_angel}


TRADES = [
    t("2026-11-02", "10:00", 1990.0, 2000.0),     # Angel's figure wins over the recorded one
    t("2026-11-03", "10:00", -1000.0),
    t("2026-11-04", "10:00", 500.0),
    t("2026-11-04", "13:00", -3000.0),
    t("2026-11-06", "10:00", 4000.0),
    t("2026-11-06", "13:00", 0.0),
    t("2026-11-06", "14:00", 999.0, mode="paper"),  # another mode: never counted
    {"session_date": "2026-11-06", "entry_ts": "2026-11-06T14:30", "exit_ts": None, "mode": "live", "net": None},
]


def test_per_trade_figures():
    s = core.summarise(TRADES, OPEN)
    # nets in closing order: 2000, -1000, 500, -3000, 4000, 0
    assert (s["trades"], s["wins"], s["losses"], s["breakeven"]) == (6, 3, 2, 1)
    assert s["net"] == 2500.0                                   # 2000 - 1000 + 500 - 3000 + 4000 + 0
    assert s["gross_profit"] == 6500.0 and s["gross_loss"] == 4000.0
    assert s["win_rate"] == 0.5                                 # 3 wins / 6 trades (a breakeven is not a win)
    assert s["profit_factor"] == 1.625                          # 6500 / 4000
    assert s["expectancy"] == 416.67                            # 2500 / 6
    assert s["avg_win"] == 2166.67 and s["avg_loss"] == -2000.0  # 6500 / 3; -4000 / 2
    assert s["payoff"] == 1.0833                                # 2166.67 / 2000
    assert (s["best"], s["worst"], s["largest_win"], s["largest_loss"]) == (4000.0, -3000.0, 4000.0, -3000.0)
    # Sharpe per trade: mean 416.667; deviations 1583.3, -1416.7, 83.3, -3416.7, 3583.3, -416.7;
    # squares sum 29,208,333.3; / 5 = 5,841,666.7; sd 2416.954 -> 416.667 / 2416.954 = 0.1724
    assert s["sharpe_per_trade"] == 0.1724
    # Sortino per trade: downside squares 1,000,000 + 9,000,000 = 10,000,000 over all 6 -> sqrt = 1290.994
    # -> 416.667 / 1290.994 = 0.3227
    assert s["sortino_per_trade"] == 0.3227
    assert s["streak"] == {"kind": "loss", "count": 1}          # the latest trade is the breakeven


def test_return_and_drawdown_on_opening_capital():
    s = core.summarise(TRADES, OPEN)
    assert s["opening_capital"] == 100000.0 and s["opening_capital_date"] == "2026-11-02"
    assert s["return_pct"] == 2.5                               # 2500 / 100,000
    # Equity = 100,000 + cumulative net: 102,000 (peak) 101,000 101,500 98,500 102,500 102,500.
    # Deepest fall 102,000 -> 98,500 = Rs 3,500; 3,500 / 102,000 = 3.43 %.
    assert s["max_drawdown_rs"] == 3500.0 and s["max_drawdown_pct"] == 3.43
    assert (s["max_drawdown_peak"], s["max_drawdown_trough"]) == ("2026-11-02", "2026-11-04")
    # Under water from the 2 Nov peak until 102,500 on 6 Nov: sessions 3, 4 and 6 Nov = 3.
    assert s["max_drawdown_duration_days"] == 3 and s["max_drawdown_recovered"]
    assert s["current_drawdown_rs"] == 0.0


def test_annualised_on_daily_returns():
    s = core.summarise(TRADES, OPEN)
    d = s["daily"]
    # Daily returns: 2000/100000 = 0.02; -1000/102000 = -0.0098039; -2500/101000 = -0.0247525;
    # 0/98500 = 0 (a session with no trade); 4000/98500 = 0.0406091.
    r = [0.02, -1000 / 102000, -2500 / 101000, 0.0, 4000 / 98500]
    mean = sum(r) / 5                                           # 0.0052105
    sd = math.sqrt(sum((x - mean) ** 2 for x in r) / 4)          # 0.0256035 (sample, n - 1)
    down = math.sqrt(((1000 / 102000) ** 2 + (2500 / 101000) ** 2) / 5)   # 0.0119063 (over all 5 days)
    assert d["days"] == 5 and d["few_days"]
    # 0.0052105 / 0.0256035 x sqrt(252) (15.8745) = 3.2306; / 0.0119063 x 15.8745 = 6.9471
    assert d["sharpe"] == round(mean / sd * math.sqrt(252), 4) == 3.2306
    assert d["sortino"] == round(mean / down * math.sqrt(252), 4) == 6.9471
    assert d["volatility"] == round(sd * math.sqrt(252), 6)
    assert d["total_return"] == round(math.prod(1 + x for x in r) - 1, 6)
    # A 6.5 % risk-free rate is taken off each day: rf / 252.
    rf = core.summarise(TRADES, OPEN, rf=0.065)["daily"]
    assert rf["sharpe"] == round((mean - 0.065 / 252) / sd * math.sqrt(252), 4)


def test_a_period_and_rolling_windows():
    s = core.summarise(TRADES, OPEN, start="2026-11-03", end="2026-11-04")
    assert s["trades"] == 3 and s["net"] == -3500.0
    assert s["opening_capital"] == 102000.0                     # the period's first session's opening
    assert s["return_pct"] == -3.43                             # -3500 / 102,000
    # Equity starts at the opening capital (the first peak), 102,000, then 101,000, 101,500, 98,500:
    # Rs 3,500 below it, 3.43 % of 102,000; never regained (three trades over two sessions under water).
    assert s["max_drawdown_rs"] == 3500.0 and s["max_drawdown_pct"] == 3.43
    assert s["max_drawdown_duration_days"] == 2 and not s["max_drawdown_recovered"]
    assert s["daily"]["days"] == 2                              # 3 and 4 Nov only


def test_rolling_uses_the_last_n_sessions():
    rets = [0.01, -0.02, 0.03, 0.0]
    days = ["a", "b", "c", "d"]
    roll = core.rolling(rets, days, window=3)
    assert [x["date"] for x in roll] == ["c", "d"]
    assert roll[0]["return"] == round(1.01 * 0.98 * 1.03 - 1, 6)
    assert roll[1]["sharpe"] == round(core.sharpe([-0.02, 0.03, 0.0], 0.0, 252), 4)


def test_drawdown_primitive():
    # Index 1 -> 1.1 -> 0.99 -> 1.05 -> 1.12: fell 10 % from 1.1, regained on the 4th point (3 points under).
    dd = core.drawdown([1.1, 0.99, 1.05, 1.12], ["d1", "d2", "d3", "d4"], start=1.0)
    assert dd["pct"] == pytest.approx(-0.1) and (dd["pct_peak"], dd["pct_trough"]) == ("d1", "d2")
    assert (dd["duration"], dd["duration_from"], dd["duration_to"], dd["recovered"]) == (3, "d1", "d4", True)
    # Not recovered: still under at the end.
    dd = core.drawdown([1.1, 0.99], ["d1", "d2"], start=1.0)
    assert (dd["duration"], dd["recovered"]) == (1, False)
    # Rupees only, from zero: no percentage.
    dd = core.drawdown([-100.0, 50.0, -25.0], start=0.0)
    assert dd["amount"] == -100.0 and dd["pct"] is None and dd["current"] == -75.0


def test_edge_cases():
    assert core.summarise([], OPEN)["trades"] == 0
    s = core.summarise([t("2026-11-02", "10:00", 100.0)], {})
    assert s["win_rate"] == 1.0 and s["profit_factor"] is None and s["payoff"] is None
    assert s["return_pct"] is None and s["max_drawdown_pct"] is None and s["opening_capital"] is None
    assert s["sharpe_per_trade"] is None and s["daily"]["days"] == 0
    assert core.trade_net({"net": 5.0, "net_angel": None}) == 5.0
    assert core.money_sum([0.1, 0.2]) == 0.3
