"""What the API returns: the books turned into JSON-ready figures (floats to the paisa, percentages)."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.fund import accounting, analytics, models, nav
from app.fund.models import ZERO

OVERDUE_CALL_DAYS = 14
KYC_WARN_DAYS = 30


def f2(v) -> float:
    return round(float(v or 0), 2)


def pct(v, n: int = 4) -> float | None:
    return None if v is None else round(float(v) * 100, n)


def _since(series: list[dict], start: str) -> dict:
    g, p = 1.0, ZERO
    for r in series:
        if r["date"] >= start:
            g *= 1.0 + r["return"]
            p += r["pnl"]
    return {"return_pct": pct(g - 1.0), "pnl": f2(p)}


def period_returns(series: list[dict]) -> dict:
    """Day, month-to-date, year-to-date (calendar) and since-inception return and P&L."""
    if not series:
        empty = {"return_pct": None, "pnl": 0.0}
        return {"day": empty, "mtd": empty, "ytd": empty, "itd": empty}
    last = series[-1]["date"]
    return {"day": _since(series, last), "mtd": _since(series, last[:7] + "-01"),
            "ytd": _since(series, last[:4] + "-01-01"), "itd": _since(series, series[0]["date"])}


def _gross_series(b: accounting.Books) -> list[dict]:
    return analytics.daily_series(b.days, {r["date"]: r["nav"] for r in b.rows},
                                  {r["date"]: r["gross_pnl"] for r in b.rows}, {r["date"]: r["flows"] for r in b.rows})


def _net_series(b: accounting.Books) -> list[dict]:
    out, prev = [], ZERO
    for r in b.rows:
        p = r["investor_value"] - prev - r["investor_flows"]
        out.append({"date": r["date"], "value": r["investor_value"], "pnl": p, "return": float(r["net_return"])})
        prev = r["investor_value"]
    return out


# ── a fund ───────────────────────────────────────────────────────────────────
def nav_rows(b: accounting.Books, start: str | None = None, end: str | None = None) -> list[dict]:
    out = []
    for r in b.rows:
        if (start and r["date"] < start) or (end and r["date"] > end):
            continue
        out.append({"date": r["date"], "nav": f2(r["nav"]), "flows": f2(r["flows"]), "gross_pnl": f2(r["gross_pnl"]),
                    "mgmt_fee": f2(r["mgmt_fee"]), "perf_fee_accrued": f2(r["perf_fee_accrued"]),
                    "perf_fee_crystallized": f2(r["perf_fee_crystallized"]), "net_return_pct": pct(r["net_return"]),
                    "investor_capital": f2(r["investor_capital"]), "manager_balance": f2(r["manager_balance"]),
                    "session": r["session"]})
    return out


def _sum_rows(b: accounting.Books, key: str, start: str = "") -> Decimal:
    return sum((r[key] for r in b.rows if r["date"] >= start), ZERO)


def fee_summary(db, b: accounting.Books) -> dict:
    last = b.days[-1] if b.days else models.today()
    month, year = last[:7] + "-01", last[:4] + "-01-01"
    txs = models.transactions(db, fund_id=b.fund["id"])
    paid_out = sum((t["amount"] for t in txs if t["type"] == "fee_payment"), ZERO)
    names = {i["id"]: i["name"] for i in models.list_investors(db, include_deleted=True)}
    crystallized = [e for e in b.events]
    return {
        "management": {"collected_itd": f2(_sum_rows(b, "mgmt_fee")), "collected_mtd": f2(_sum_rows(b, "mgmt_fee", month)),
                       "collected_ytd": f2(_sum_rows(b, "mgmt_fee", year))},
        "performance": {"accrued": f2(b.rows[-1]["perf_fee_accrued"]) if b.rows else 0.0,
                        "collected_itd": f2(_sum_rows(b, "perf_fee_crystallized")),
                        "collected_ytd": f2(_sum_rows(b, "perf_fee_crystallized", year))},
        "manager_balance": f2(b.manager[-1]) if b.manager else 0.0,
        "paid_out": f2(paid_out),
        "investors": [{"investor_id": iid, "name": names.get(iid, str(iid)), "fee_exempt": a.fee_exempt,
                       "mgmt_fee_itd": f2(a.mgmt_paid), "perf_fee_crystallized_itd": f2(a.perf_paid),
                       "perf_fee_accrued": f2(a.accrued), "hwm": f2(a.hwm)} for iid, a in b.totals.items()],
        "crystallizations": [{"date": e["date"], "investor_id": e["investor_id"],
                              "name": names.get(e["investor_id"], str(e["investor_id"])), "amount": f2(e["amount"]),
                              "reason": e["reason"]} for e in crystallized],
    }


def capital_summary(db, fund_id: int, b: accounting.Books) -> dict:
    committed = sum((c["amount"] for c in models.commitments(db, fund_id=fund_id)), ZERO)
    called = ZERO
    for iid in b.totals:
        rows = b.accounts.get(iid) or []
        if rows:
            called += rows[-1]["called"]
        else:
            called += sum((t["amount"] for t in models.transactions(db, fund_id=fund_id, investor_id=iid)
                           if t["type"] == "call"), ZERO)
    contributed = sum((a.contributed for a in b.totals.values()), ZERO)
    return {"committed": f2(committed), "called": f2(called), "uncalled": f2(max(committed - called, ZERO)),
            "contributed": f2(contributed)}


def fund_summary(db, fund: dict) -> dict:
    b = accounting.build(db, fund["id"])
    last = b.rows[-1] if b.rows else None
    return {
        "id": fund["id"], "name": fund["name"], "status": fund["status"], "inception": fund["inception"],
        "is_test": bool(fund.get("is_test")), "close_reason": fund.get("close_reason"),
        "terms": fund["terms"], "algos": [a["algo_id"] for a in fund["algos"]],
        "nav": f2(last["nav"]) if last else 0.0, "as_of": last["date"] if last else None,
        "investor_capital": f2(last["investor_capital"]) if last else 0.0,
        "manager_balance": f2(last["manager_balance"]) if last else 0.0,
        "investors": sum(1 for a in b.totals.values() if a.capital > 0),
        **capital_summary(db, fund["id"], b),
        "returns": period_returns(_gross_series(b)), "net_returns": period_returns(_net_series(b)),
        "fees": {k: v for k, v in fee_summary(db, b).items() if k not in ("investors", "crystallizations")},
    }


# ── an investor's own accounts ───────────────────────────────────────────────
def investor_fund_ids(db, investor_id: int) -> list[int]:
    ids = {c["fund_id"] for c in models.commitments(db, investor_id=investor_id)}
    ids |= {t["fund_id"] for t in models.transactions(db, investor_id=investor_id)}
    return sorted(ids)


def account(db, investor_id: int, fund_id: int) -> dict | None:
    fund = models.get_fund(db, fund_id)
    if fund is None:
        return None
    b = accounting.build(db, fund_id)
    rows = b.accounts.get(investor_id) or []
    a = b.totals.get(investor_id)
    committed = sum((c["amount"] for c in models.commitments(db, fund_id=fund_id, investor_id=investor_id)), ZERO)
    calls = sum((t["amount"] for t in models.transactions(db, fund_id=fund_id, investor_id=investor_id)
                 if t["type"] == "call"), ZERO)
    if a is None or not rows:
        return {"fund_id": fund_id, "fund_name": fund["name"], "as_of": None, "committed": f2(committed),
                "called": f2(calls), "uncalled": f2(max(committed - calls, ZERO)), "contributed": 0.0,
                "distributed": 0.0, "redeemed": 0.0, "capital": 0.0, "current_value": 0.0, "pnl": 0.0,
                "pnl_pct": None, "fees_paid": {"management": 0.0, "performance": 0.0}, "perf_fee_accrued": 0.0,
                "hwm": 0.0, "share_of_fund_pct": 0.0}
    last = rows[-1]
    nav_today = b.rows[-1]["nav"]
    called = max(calls, a.contributed)
    pnl = last["value"] + a.redeemed + a.distributed - a.contributed
    return {
        "fund_id": fund_id, "fund_name": fund["name"], "as_of": last["date"],
        "committed": f2(committed), "called": f2(called), "uncalled": f2(max(committed - called, ZERO)),
        "contributed": f2(a.contributed), "distributed": f2(a.redeemed + a.distributed), "redeemed": f2(a.redeemed),
        "capital": f2(a.capital), "current_value": f2(last["value"]),
        "pnl": f2(pnl), "pnl_pct": pct(float(a.growth) - 1.0) if a.started else None,
        "fees_paid": {"management": f2(a.mgmt_paid), "performance": f2(a.perf_paid)},
        "perf_fee_accrued": f2(a.accrued), "hwm": f2(a.hwm),
        "share_of_fund_pct": pct(a.capital / nav_today) if nav_today > 0 else 0.0,
    }


def accounts(db, investor_id: int) -> list[dict]:
    return [x for x in (account(db, investor_id, fid) for fid in investor_fund_ids(db, investor_id)) if x]


def investor_nav(db, investor_id: int, fund_id: int, start: str | None = None, end: str | None = None) -> list[dict]:
    """The investor's own capital account, day by day: never the fund's totals."""
    b = accounting.build(db, fund_id)
    out = []
    for r in b.accounts.get(investor_id) or []:
        if (start and r["date"] < start) or (end and r["date"] > end):
            continue
        out.append({"date": r["date"], "value": f2(r["value"]), "capital": f2(r["capital"]),
                    "contributions": f2(r["contributions"]), "redemptions": f2(r["redemptions"] + r["distributions"]),
                    "pnl": f2(r["pnl"]), "mgmt_fee": f2(r["mgmt_fee"]),
                    "perf_fee_crystallized": f2(r["perf_fee_crystallized"]),
                    "perf_fee_accrued": f2(r["perf_fee_accrued"]), "hwm": f2(r["hwm"]),
                    "return_pct": pct(r["return"]), "itd_return_pct": pct(float(r["growth"]) - 1.0)})
    return out


# ── the control center's overview ────────────────────────────────────────────
def _algo_summary(db, algo_id: str, fund_id: int | None) -> dict:
    closes = nav.closing_equity(db, algo_id)
    last = max(closes) if closes else None
    series, _, _ = analytics._algo_returns(db, algo_id, models.today())
    return {"algo_id": algo_id, "name": (db.algo(algo_id) or {}).get("name", algo_id), "fund_id": fund_id,
            "equity": f2(closes[last]) if last else None, "last_session": last,
            "returns": period_returns(series)}


def _last_trading_day_before(db, day: str) -> str | None:
    from shared.market_calendar import is_trading_day

    hols = {h["day"] for h in db.holidays()}
    d = date.fromisoformat(day) - timedelta(days=1)
    for _ in range(15):
        if is_trading_day(d, hols):
            return d.isoformat()
        d -= timedelta(days=1)
    return None


def alerts(db, funds: list[dict], books: dict[int, accounting.Books]) -> list[dict]:
    from app import ledger

    out: list[dict] = []
    today = models.today()
    expected = _last_trading_day_before(db, today)
    for f in funds:
        b = books[f["id"]]
        for p in b.problems:
            out.append({"level": "critical", "kind": "books", "fund_id": f["id"], "message": p})
        if f["status"] != "active":
            continue
        txs = models.transactions(db, fund_id=f["id"])
        algo_ids = [a["algo_id"] for a in f["algos"]]
        for a in f["algos"]:
            closes = nav.closing_equity(db, a["algo_id"])
            last = max(closes) if closes else None
            if expected and (last is None or last < expected):
                out.append({"level": "warn", "kind": "stale_nav", "fund_id": f["id"], "algo_id": a["algo_id"],
                            "message": f"{a['algo_id']}: no equity recorded since {last or 'ever'} "
                                       f"(NAV carried forward)"})
            # Balance moves the ledger cannot explain as charges, with no flow booked to explain them.
            opens = ledger.openings(db, a["algo_id"])
            sessions = sorted(opens)
            trades = ledger.reconcile(db, db.trades(limit=5000, algo_id=a["algo_id"]))
            seen = set()
            for t in trades:
                if t.get("match") != ledger.FUND_TRANSFER or t["session_date"] in seen:
                    continue
                seen.add(t["session_date"])
                d = t["session_date"]
                nxt = next((s for s in sessions if s > d), None)
                booked = any(x["type"] in models.CASH_SIGN and d < x["date"] <= (nxt or today) and
                             (x["algo_id"] in (None, a["algo_id"]) or len(algo_ids) == 1) for x in txs)
                if not booked:
                    out.append({"level": "critical", "kind": "unexplained_balance_move", "fund_id": f["id"],
                                "algo_id": a["algo_id"], "date": d,
                                "message": f"{a['algo_id']}: the Angel balance moved by {t.get('ledger_gap'):+.2f} "
                                           f"after {d} with no contribution or redemption booked"})
        # Calls not met by contributions after OVERDUE_CALL_DAYS.
        by_inv: dict[int, list[dict]] = {}
        for t in txs:
            if t["investor_id"] is not None:
                by_inv.setdefault(t["investor_id"], []).append(t)
        cutoff = (date.fromisoformat(today) - timedelta(days=OVERDUE_CALL_DAYS)).isoformat()
        for iid, ts in by_inv.items():
            paid = sum((t["amount"] for t in ts if t["type"] == "contribution"), ZERO)
            running = ZERO
            for t in ts:
                if t["type"] != "call":
                    continue
                running += t["amount"]
                if running > paid:
                    if t["date"] < cutoff:
                        out.append({"level": "warn", "kind": "overdue_call", "fund_id": f["id"], "investor_id": iid,
                                    "date": t["date"], "message": f"investor {iid}: call of {t['date']} not yet "
                                                                  f"met ({f2(running - paid):,.2f} outstanding)"})
                    break
    soon = (date.fromisoformat(today) + timedelta(days=KYC_WARN_DAYS)).isoformat()
    for inv in models.list_investors(db, include_test=False):
        for item in inv["onboarding"]:
            exp = item.get("expires")
            if exp and exp <= soon:
                out.append({"level": "warn" if exp >= today else "critical", "kind": "kyc_expiring",
                            "investor_id": inv["id"], "date": exp,
                            "message": f"{inv['name']}: {item['label']} "
                                       f"{'expires' if exp >= today else 'expired'} on {exp}"})
    return out


def overview(db) -> dict:
    """The firm's figures. Test funds (and so test investors, who can only be in test funds) and
    deleted records are left out of every total."""
    funds = models.list_funds(db, include_test=False)
    books = {f["id"]: accounting.build(db, f["id"]) for f in funds}
    summaries = [fund_summary(db, f) for f in funds]
    firm_value: dict[str, Decimal] = {}
    firm_pnl: dict[str, Decimal] = {}
    firm_flows: dict[str, Decimal] = {}
    net_value: dict[str, Decimal] = {}
    net_pnl: dict[str, Decimal] = {}
    net_flows: dict[str, Decimal] = {}
    for b in books.values():
        prev = ZERO
        for r in b.rows:
            d = r["date"]
            firm_value[d] = firm_value.get(d, ZERO) + r["nav"]
            firm_pnl[d] = firm_pnl.get(d, ZERO) + r["gross_pnl"]
            firm_flows[d] = firm_flows.get(d, ZERO) + r["flows"]
            net_value[d] = net_value.get(d, ZERO) + r["investor_value"]
            net_pnl[d] = net_pnl.get(d, ZERO) + r["investor_value"] - prev - r["investor_flows"]
            net_flows[d] = net_flows.get(d, ZERO) + r["investor_flows"]
            prev = r["investor_value"]
    span = sorted(firm_value)
    gross = analytics.daily_series(span, firm_value, firm_pnl, firm_flows)
    net = analytics.daily_series(span, net_value, net_pnl, net_flows)
    fee_tot = {"management": {"collected_itd": 0.0, "collected_mtd": 0.0, "collected_ytd": 0.0},
               "performance": {"accrued": 0.0, "collected_itd": 0.0, "collected_ytd": 0.0},
               "manager_balance": 0.0, "paid_out": 0.0}
    for s in summaries:
        for k, v in s["fees"].items():
            if isinstance(v, dict):
                for kk, vv in v.items():
                    fee_tot[k][kk] = round(fee_tot[k][kk] + vv, 2)
            else:
                fee_tot[k] = round(fee_tot[k] + v, 2)
    in_fund = {a["algo_id"]: f["id"] for f in funds for a in f["algos"]}
    algo_rows = [_algo_summary(db, a["id"], in_fund.get(a["id"])) for a in db.algos()]
    exempt = {i["id"] for i in models.list_investors(db, include_test=False) if i["fee_exempt"]}
    house = sum((a.capital for b in books.values() for iid, a in b.totals.items() if iid in exempt), ZERO)
    proprietary = [r for r in algo_rows if r["fund_id"] is None]
    firm = {
        "aum": round(sum(s["nav"] for s in summaries), 2),
        "investor_capital": round(sum(s["investor_capital"] for s in summaries), 2),
        # The fee-exempt house account's share of that capital (Meridian's own money in its funds).
        "house_capital": f2(house),
        # Algorithms in no fund trade the firm's own money: never part of AUM.
        "proprietary_capital": round(sum(r["equity"] or 0.0 for r in proprietary), 2),
        "proprietary_algos": len(proprietary),
        "committed": round(sum(s["committed"] for s in summaries), 2),
        "called": round(sum(s["called"] for s in summaries), 2),
        "uncalled": round(sum(s["uncalled"] for s in summaries), 2),
        "contributed": round(sum(s["contributed"] for s in summaries), 2),
        "investors": len({iid for b in books.values() for iid, a in b.totals.items() if a.capital > 0}),
        "as_of": span[-1] if span else None,
        "returns": period_returns(gross), "net_returns": period_returns(net),
        "fees": fee_tot,
    }
    return {"firm": firm, "funds": summaries, "algos": algo_rows, "alerts": alerts(db, funds, books)}
