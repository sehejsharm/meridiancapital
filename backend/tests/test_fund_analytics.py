"""Analytics on known series: every statistic worked out by hand. The figures are made up."""

from __future__ import annotations

import math
from decimal import Decimal

import pytest

from app.fund import analytics, models

D = Decimal


def _series(rets: list[float], start_value: float = 100_000.0, first: str = "2026-01-05"):
    """Trading days only (every day a session), each with its return and P&L in rupees."""
    from datetime import date, timedelta

    out, v = [], D(str(start_value))
    d = date.fromisoformat(first)
    for r in rets:
        pnl = (v * D(str(r))).quantize(D("0.01"))
        v += pnl
        out.append({"date": d.isoformat(), "value": v, "pnl": pnl, "return": r})
        d += timedelta(days=1)
    return out


def test_metrics_on_a_known_series():
    rets = [0.01, -0.02, 0.03, 0.0, 0.01]
    s = _series(rets)
    m = analytics.metrics(s, s, rf=0.0)
    growth = 1.01 * 0.98 * 1.03 * 1.0 * 1.01
    assert m["total_return"] == pytest.approx(growth - 1, abs=1e-6)
    mean = sum(rets) / 5
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / 4)
    assert m["volatility"] == pytest.approx(sd * math.sqrt(252), abs=1e-6)
    assert m["sharpe"] == pytest.approx(mean / sd * math.sqrt(252), abs=1e-4)
    downside = math.sqrt(0.02 ** 2 / 5)
    assert m["sortino"] == pytest.approx(mean / downside * math.sqrt(252), abs=1e-4)
    assert m["max_drawdown"] == pytest.approx(-0.02, abs=1e-9)
    assert m["max_drawdown_peak"] == "2026-01-05" and m["max_drawdown_trough"] == "2026-01-06"
    # Under water on the 6th, back above the peak on the 7th: two trading days from the peak.
    assert m["max_drawdown_duration_days"] == 2 and m["max_drawdown_recovered"] is True
    # Five days is far short of a year: not annualised (it read as 10^23 % on the live desk).
    assert m["cagr"] is None and m["calmar"] is None
    assert m["win_rate"] == pytest.approx(0.75)
    gains = sum(float(x["pnl"]) for x in s if x["pnl"] > 0)
    losses = -sum(float(x["pnl"]) for x in s if x["pnl"] < 0)
    assert m["profit_factor"] == pytest.approx(gains / losses, abs=1e-4)
    assert m["expectancy"] == pytest.approx((gains - losses) / 4, abs=0.01)
    assert m["best_day"]["date"] == "2026-01-07" and m["worst_day"]["date"] == "2026-01-06"


def test_sharpe_with_a_risk_free_rate_and_an_unrecovered_drawdown():
    rets = [0.02, -0.01, -0.01, 0.005]
    s = _series(rets)
    m = analytics.metrics(s, s, rf=0.0504)
    mean = sum(rets) / 4
    sd = math.sqrt(sum((r - mean) ** 2 for r in rets) / 3)
    assert m["sharpe"] == pytest.approx((mean - 0.0504 / 252) / sd * math.sqrt(252), abs=1e-4)
    assert m["max_drawdown"] == pytest.approx(0.99 * 0.99 - 1, abs=1e-9)
    assert m["max_drawdown_duration_days"] == 3 and m["max_drawdown_recovered"] is False


def test_days_without_a_session_fold_into_the_next_one():
    cal = [{"date": "2026-01-02", "value": D(100), "pnl": D(1), "return": 0.01},
           {"date": "2026-01-03", "value": D(100), "pnl": D("-0.1"), "return": -0.001},
           {"date": "2026-01-04", "value": D(100), "pnl": D("-0.1"), "return": -0.001},
           {"date": "2026-01-05", "value": D(100), "pnl": D(2), "return": 0.02}]
    t = analytics.trading_days(cal, {"2026-01-02", "2026-01-05"})
    assert [x["date"] for x in t] == ["2026-01-02", "2026-01-05"]
    assert t[1]["return"] == pytest.approx(0.999 * 0.999 * 1.02 - 1)
    assert t[1]["pnl"] == D("1.8")


def test_monthly_and_rolling():
    s = _series([0.001] * 40, first="2026-01-20")
    months = analytics.monthly(s)
    assert [m["month"] for m in months] == ["2026-01", "2026-02"]
    assert months[0]["return"] == pytest.approx(1.001 ** 12 - 1, abs=1e-6)
    roll = analytics.rolling(s)
    assert len(roll) == 11 and roll[0]["return"] == pytest.approx(1.001 ** 30 - 1, abs=1e-6)
    assert roll[0]["volatility"] == pytest.approx(0.0, abs=1e-9)


def test_correlation():
    a = {"d1": 0.01, "d2": -0.02, "d3": 0.03, "d4": 0.0}
    b = {k: 2 * v for k, v in a.items()}
    c = {k: -v for k, v in a.items()}
    out = analytics.correlation({"a": a, "b": b, "c": c})
    assert out["algos"] == ["a", "b", "c"]
    assert out["matrix"][0][1] == pytest.approx(1.0) and out["matrix"][0][2] == pytest.approx(-1.0)


# ── scopes, from recorded equity ─────────────────────────────────────────────
@pytest.fixture
def db(tmp_db):
    models.ensure(tmp_db)
    for a in ("solo", "alpha", "beta"):
        tmp_db.upsert_algo(a, a.title())
    return tmp_db


def _samples(db, algo: str, closes: dict[str, float]) -> None:
    for d, e in closes.items():
        db.add_equity_sample(d, e, 0.0, e, 0.0, algo_id=algo)


def test_algorithm_scope_works_for_an_algorithm_in_no_fund(db):
    _samples(db, "solo", {"2026-01-05": 100_000, "2026-01-06": 101_000, "2026-01-08": 99_990})
    out = analytics.analyse(db, "algo:solo", end="2026-01-09")
    assert [d["date"] for d in out["daily"]] == ["2026-01-05", "2026-01-06", "2026-01-08"]
    assert [d["return"] for d in out["daily"]] == [0.0, pytest.approx(0.01), pytest.approx(-0.01, abs=1e-6)]
    assert out["metrics"]["pnl"] == pytest.approx(-10.0)
    assert out["attribution"] == [{"algo_id": "solo", "name": "Solo", "pnl": -10.0, "share": 1.0}]


def test_fund_and_firm_scope_attribution_and_flows(db):
    f = models.create_fund(db, "F", "2026-01-05", {"mgmt_fee_pct": 0, "perf_fee_pct": 0}, "owner")
    models.add_algo(db, f["id"], "alpha", "owner")
    models.add_algo(db, f["id"], "beta", "owner")
    inv = models.create_investor(db, "owner", "A")["id"]
    models.insert_transaction(db, f["id"], inv, "contribution", D("100000"), "2026-01-05", "", "alpha", "owner")
    models.insert_transaction(db, f["id"], inv, "contribution", D("100000"), "2026-01-05", "", "beta", "owner")
    _samples(db, "alpha", {"2026-01-05": 100_000, "2026-01-06": 102_000, "2026-01-07": 103_000})
    _samples(db, "beta", {"2026-01-05": 100_000, "2026-01-06": 101_000, "2026-01-07": 100_500})
    models.insert_transaction(db, f["id"], inv, "contribution", D("50000"), "2026-01-07", "", "beta", "owner")
    _samples(db, "beta", {"2026-01-07": 150_500})          # the deposit is in the close; not a profit
    out = analytics.analyse(db, f"fund:{f['id']}", end="2026-01-07")
    daily = {d["date"]: d for d in out["daily"]}
    assert daily["2026-01-06"]["return"] == pytest.approx(3_000 / 200_000, abs=1e-6)
    assert daily["2026-01-07"]["pnl"] == pytest.approx(500.0)
    assert daily["2026-01-07"]["return"] == pytest.approx(500 / (203_000 + 50_000), abs=1e-6)
    att = {a["algo_id"]: a for a in out["attribution"]}
    assert att["alpha"]["pnl"] == 3_000.0 and att["beta"]["pnl"] == 500.0
    assert att["alpha"]["share"] == pytest.approx(3_000 / 3_500)
    firm = analytics.analyse(db, "firm", end="2026-01-07")
    assert firm["metrics"]["pnl"] == out["metrics"]["pnl"]
    assert firm["correlation"]["algos"] == ["alpha", "beta"]
    net = analytics.analyse(db, f"fund:{f['id']}", end="2026-01-07", basis="net")
    assert net["basis"] == "net" and net["metrics"]["pnl"] == pytest.approx(3_500.0)
    with pytest.raises(models.FundError):
        analytics.analyse(db, "desk")


def test_cagr_and_calmar_over_a_full_year():
    """A year or more of history: annualised by calendar days, and Calmar from it."""
    rets = [0.001] * 400
    rets[10] = -0.05
    s = _series(rets)
    m = analytics.metrics(s, s, rf=0.0)
    growth = 1.0
    for r in rets:
        growth *= 1 + r
    cagr = growth ** (365 / 400) - 1
    assert m["cagr"] == pytest.approx(cagr, abs=1e-5)
    assert m["calmar"] == pytest.approx(cagr / abs(m["max_drawdown"]), rel=1e-3)


def test_a_short_period_never_gives_an_absurd_cagr():
    s = _series([0.02, 0.02])
    m = analytics.metrics(s, s, rf=0.0)
    assert m["cagr"] is None and m["total_return"] == pytest.approx(1.02 ** 2 - 1, abs=1e-6)
