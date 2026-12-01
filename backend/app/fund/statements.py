"""An investor's monthly statement: one section per fund, as a PDF drawn with app/pdf.py.

The figures reconcile: opening capital + contributions - redemptions (cash paid)
+ gross P&L - management fee - performance fee crystallized = closing capital.
The performance fee accrued but not yet crystallized is shown under it, with the
value after it (what the account would be worth net of that fee).
"""

from __future__ import annotations

import calendar
import re
from datetime import date

from app import pdf
from app.fund import accounting, models, views
from app.fund.models import ZERO

PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def _bounds(period: str) -> tuple[str, str]:
    if not PERIOD_RE.match(period or ""):
        raise models.FundError("period must be YYYY-MM")
    y, m = int(period[:4]), int(period[5:])
    return f"{period}-01", f"{period}-{calendar.monthrange(y, m)[1]:02d}"


def periods(db, investor_id: int) -> list[str]:
    """Months from the investor's first activity to the current one, newest first."""
    firsts = [c["date"] for c in models.commitments(db, investor_id=investor_id)]
    firsts += [t["date"] for t in models.transactions(db, investor_id=investor_id)]
    if not firsts:
        return []
    start = date.fromisoformat(min(firsts)).replace(day=1)
    now = date.fromisoformat(models.today()).replace(day=1)
    out = []
    while start <= now:
        out.append(start.strftime("%Y-%m"))
        start = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    return out[::-1]


def section(db, investor_id: int, fund_id: int, period: str) -> dict | None:
    first, last = _bounds(period)
    b = accounting.build(db, fund_id)
    rows = b.accounts.get(investor_id) or []
    before = [r for r in rows if r["date"] < first]
    inside = [r for r in rows if first <= r["date"] <= last]
    if not inside and not before:
        return None
    opening = before[-1] if before else None
    closing = inside[-1] if inside else before[-1]
    g = 1.0
    for r in inside:
        g *= 1.0 + float(r["return"])
    s = {k: sum((r[k] for r in inside), ZERO) for k in ("contributions", "redemptions", "distributions", "pnl",
                                                       "mgmt_fee", "perf_fee_crystallized")}
    open_cap = opening["capital"] if opening else ZERO
    return {
        "fund_id": fund_id, "fund_name": b.fund["name"], "period": period, "from": first,
        "to": closing["date"], "complete": closing["date"] >= last,
        "opening_value": views.f2(open_cap), "contributions": views.f2(s["contributions"]),
        "redemptions": views.f2(s["redemptions"] + s["distributions"]), "gross_pnl": views.f2(s["pnl"]),
        "mgmt_fee": views.f2(s["mgmt_fee"]), "perf_fee": views.f2(s["perf_fee_crystallized"]),
        "closing_value": views.f2(closing["capital"]),
        "perf_fee_accrued": views.f2(closing["perf_fee_accrued"]), "net_value": views.f2(closing["value"]),
        "period_return_pct": views.pct(g - 1.0) if inside else None,
        "itd_return_pct": views.pct(float(closing["growth"]) - 1.0),
        "hwm": views.f2(closing["hwm"]),
    }


def statement(db, investor_id: int, period: str) -> dict:
    _bounds(period)
    inv = models.require_investor(db, investor_id)
    secs = [s for s in (section(db, investor_id, fid, period) for fid in views.investor_fund_ids(db, investor_id)) if s]
    return {"investor_id": investor_id, "investor_name": inv["name"], "period": period, "funds": secs}


def roster(db, period: str) -> dict:
    """Who gets a statement for ``period``: every investor with a capital account in a real
    (not test) fund by the end of the month, whatever their status (prospect, onboarding,
    active or redeemed). Everyone else is listed with the reason, so nobody silently drops out."""
    _first, last = _bounds(period)
    real = {f["id"]: f for f in models.list_funds(db, include_test=False)}
    included, excluded = [], []
    for inv in models.list_investors(db, include_deleted=True):
        base = {"investor_id": inv["id"], "name": inv["name"], "status": inv["status"], "is_test": inv["is_test"]}
        if inv["deleted"]:
            excluded.append(base | {"reason": f"deleted on {inv['deleted']['at'][:10]}"})
            continue
        if inv["is_test"]:
            excluded.append(base | {"reason": "test record"})
            continue
        fids = [fid for fid in views.investor_fund_ids(db, inv["id"]) if fid in real]
        txs = [t for t in models.transactions(db, investor_id=inv["id"]) if t["fund_id"] in real]
        coms = [c for c in models.commitments(db, investor_id=inv["id"]) if c["fund_id"] in real]
        if not fids:
            excluded.append(base | {"reason": "no commitment or capital flow in any fund"})
            continue
        if not any(t["date"] <= last for t in txs) and not any(c["date"] <= last for c in coms):
            first = min([t["date"] for t in txs] + [c["date"] for c in coms])
            excluded.append(base | {"reason": f"no capital account yet in this month (starts {first})"})
            continue
        note = None if any(t["type"] == "contribution" and t["date"] <= last for t in txs) \
            else "committed; nothing contributed yet"
        included.append(base | {"funds": [real[f]["name"] for f in fids], "note": note})
    return {"period": period, "included": included, "excluded": excluded}


def to_pdf(st: dict) -> bytes:
    c = pdf.Canvas()
    left, right = 40, 555
    first, last = _bounds(st["period"])

    def header() -> float:
        c.text(left, 40, "MERIDIAN CAPITAL", 8, "bold", pdf.GOLD)
        c.text(right, 40, f"Capital account statement | {st['period']}", 8, "mono", pdf.MUTED, align="right")
        c.line(left, 48, right, 48)
        return 66.0

    header()
    y = 82.0
    c.text(left, y, "Capital account statement", 18, "bold")
    y += 16
    c.text(left, y, f"{st['investor_name']} | {first} to {last} | INR", 9, color=pdf.MUTED)
    y += 26
    if not st["funds"]:
        c.text(left, y, "No capital account activity in this period.", 10)
    for s in st["funds"]:
        if y > 560:
            c.new_page()
            y = header() + 10
        c.text(left, y, s["fund_name"].upper(), 9, "bold", pdf.GOLD)
        if not s["complete"]:
            c.text(right, y, f"to {s['to']} (month in progress)", 7.5, "mono", pdf.MUTED, align="right")
        y += 8
        c.line(left, y, right, y)
        y += 16
        lines = [
            ("Opening value", s["opening_value"], False),
            ("Contributions", s["contributions"], False),
            ("Redemptions and distributions paid", -s["redemptions"], False),
            ("Gross P&L allocated", s["gross_pnl"], False),
            ("Management fee", -s["mgmt_fee"], False),
            ("Performance fee crystallized", -s["perf_fee"], False),
            ("Closing value", s["closing_value"], True),
        ]
        for label, value, bold in lines:
            if bold:
                c.line(left, y - 9, right, y - 9)
            c.text(left, y, label, 9.5, "bold" if bold else "sans")
            c.text(right, y, pdf.money(value), 9.5, "mono-bold" if bold else "mono", align="right")
            y += 15
        y += 4
        memo = [
            ("Performance fee accrued, not yet crystallized", pdf.money(s["perf_fee_accrued"])),
            ("Value net of accrued performance fee", pdf.money(s["net_value"])),
            ("Return this period (time-weighted, after fees)",
             "-" if s["period_return_pct"] is None else f"{s['period_return_pct']:+.2f}%"),
            ("Return since inception (time-weighted, after fees)", f"{s['itd_return_pct']:+.2f}%"),
            ("High-water mark", pdf.money(s["hwm"])),
        ]
        for label, value in memo:
            c.text(left, y, label, 8.5, color=pdf.MUTED)
            c.text(right, y, value, 8.5, "mono", pdf.MUTED, align="right")
            y += 13
        y += 22
    c.footer("Figures from the fund's books (capital-account method) built on the balances recorded at Angel One. "
             "Returns are time-weighted and after fees. This statement is not a contract note or a tax document.")
    return c.render()
