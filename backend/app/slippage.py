"""Slippage on real fills, read from what the program itself logged.

From v22 the program writes one ``SLIPPAGE`` line for every real fill: an entry
against the LTP it read just before the order, each of its own sells against the
LTP it decided on, and Angel's resting stop (or target) against its trigger
(or limit), with the age of that price:

    SLIPPAGE exit EOD NIFTY08DEC2625700PE: decision LTP 228.90, fill 228.70, worse by Rs 0.20 a unit
    (Rs 13.00 on 65 qty), 2.4s after that price was read

Earlier programs logged only the entry's two prices, on the ``ENTER BUY`` line
(``@ 204.10 fill (LTP 204.05)``); those entries are read too, marked as such, and
never counted twice beside a SLIPPAGE line for the same entry.

Every figure is the fill's effect on P&L, the desk's sign everywhere: negative is
worse than the reference (paid more on a buy, received less on a sell). Paper
fills are not real fills: a program in paper writes no SLIPPAGE line, and an
entry line matched to a paper trade is left out.
"""

from __future__ import annotations

import re
import statistics

# The owner's ceiling: worse than this, a unit, is flagged.
LIMIT_PER_UNIT = 0.50
_PREFIX = r"^(?:\[\d{2}:\d{2}(?::\d{2})?\]\s*)?"
_SLIP = re.compile(
    _PREFIX + r"SLIPPAGE (?P<kind>entry|exit) (?:(?P<why>\S+) )?(?P<tsym>\S+): (?P<ref_name>.+?) (?P<ref>\d+(?:\.\d+)?), "
    r"fill (?P<fill>\d+(?:\.\d+)?), (?:worse|better|same)"
    r"(?: by Rs [\d.,]+ a unit \(Rs [\d.,]+ on (?P<qty>\d+) qty\))?"
    r"(?:, (?P<age>\d+(?:\.\d+)?)s after that price was read)?"
)
_ENTER = re.compile(
    _PREFIX + r"ENTER BUY (?P<side>CE|PE) (?P<strike>\d+) .*?\((?P<qty>\d+) qty.*?@ (?P<fill>\d+(?:\.\d+)?) fill "
    r"\(LTP (?P<ref>\d+(?:\.\d+)?)\)"
)
EXCHANGE = ("SL@EXCH", "TP@EXCH")


def kind_of(row: dict) -> str:
    """entry, exchange (Angel's resting stop or target) or bot (the program's own sell)."""
    if row["kind"] == "entry":
        return "entry"
    return "exchange" if row.get("reason") in EXCHANGE else "bot"


def parse(message: str | None) -> dict | None:
    """One journal line as a fill, or None when it is not a SLIPPAGE or ENTER BUY line with both prices."""
    text = (message or "").strip()
    m = _SLIP.match(text)
    if m:
        ref, fill = float(m["ref"]), float(m["fill"])
        if ref <= 0 or fill <= 0:
            return None
        buy = m["kind"] == "entry"
        tsym = m["tsym"]
        return {
            "kind": m["kind"], "reason": m["why"], "tsym": tsym, "side": tsym[-2:] if tsym[-2:] in ("CE", "PE") else None,
            "reference": m["ref_name"], "ref": ref, "fill": fill,
            "per_unit": round((ref - fill) if buy else (fill - ref), 2),
            "qty": int(m["qty"]) if m["qty"] else None,
            "age_sec": float(m["age"]) if m["age"] else None,
            "source": "slippage line",
        }
    m = _ENTER.match(text)
    if m:
        ref, fill = float(m["ref"]), float(m["fill"])
        if ref <= 0 or fill <= 0:
            return None
        return {
            "kind": "entry", "reason": None, "tsym": None, "side": m["side"], "strike": int(m["strike"]),
            "reference": "LTP before the order", "ref": ref, "fill": fill, "per_unit": round(ref - fill, 2),
            "qty": int(m["qty"]), "age_sec": None, "source": "entry line",
        }
    return None


def _strike_of(tsym: str | None) -> int | None:
    """NIFTY22DEC2625550CE -> 25550 (the digits before CE/PE, after the 2-digit year)."""
    m = re.search(r"(\d{2}[A-Z]{3}\d{2})(\d+)(CE|PE)$", tsym or "")
    return int(m.group(2)) if m else None


def _part_of(row: dict, t: dict) -> bool:
    """Whether a fill is a part of this trade: fewer lots than it held, bought or sold while it was open. Its price is
    then not the trade's, which is the average of the parts (v25 buys 1 lot, and 3 more at +18%)."""
    if not (row.get("qty") and t.get("qty") and row["qty"] < float(t["qty"])):
        return False
    start, end = (str(t.get(k) or "").replace(" ", "T")[:16] for k in ("entry_ts", "exit_ts"))
    return bool(start and end) and start <= row["ts"][:16] <= end


def _mode_of(row: dict, trades: list[dict]) -> tuple[str | None, int | None]:
    """The trade a fill belongs to, by day, contract and price: (its mode, its id). A fill at no trade's price belongs
    to the trade it was a part of."""
    day = row["ts"][:10]
    strike = row.get("strike") or _strike_of(row.get("tsym"))
    price_key = "entry_prem" if row["kind"] == "entry" else "exit_prem"
    best, part = None, None
    for t in trades:
        if (t.get("session_date") or "")[:10] != day or (t.get("algo_id") and row.get("algo_id")
                                                         and t["algo_id"] != row["algo_id"]):
            continue
        if row.get("tsym") and t.get("tsym") and t["tsym"] != row["tsym"]:
            continue
        if strike is not None and t.get("strike") is not None and int(float(t["strike"])) != strike:
            continue
        if row.get("side") and t.get("side") and t["side"] != row["side"]:
            continue
        p = t.get(price_key)
        gap = abs(float(p) - row["fill"]) if p is not None else 9e9
        if best is None or gap < best[0]:
            best = (gap, t)
        if part is None and _part_of(row, t):
            part = t
    found = best[1] if best is not None and best[0] <= 0.05 else part
    return (found.get("mode"), found.get("id")) if found else (None, None)


def rows_from(events: list[dict], trades: list[dict] | None = None) -> list[dict]:
    """The fills in journal rows (newest first), each matched to its trade where one fits."""
    # A fill is matched to a trade of its own day only: looking through every trade for every line made
    # 600,000 comparisons a page after a year (70 ms), and four times that after two.
    by_day: dict[str, list[dict]] = {}
    for t in trades or []:
        by_day.setdefault((t.get("session_date") or "")[:10], []).append(t)
    out = []
    for e in events:
        if (e.get("source") or "program") != "program":
            continue
        r = parse(e.get("message"))
        if r is None:
            continue
        r["ts"] = str(e.get("ts") or "").replace(" ", "T")[:19]
        r["algo_id"] = e.get("algo_id")
        r["mode"], r["trade_id"] = _mode_of(r, by_day.get(r["ts"][:10], []))
        out.append(r)
    # An entry a v22+ program logged on both lines is counted once, from its SLIPPAGE line.
    slip_entries = {(r["algo_id"], r["ts"][:10], _strike_of(r["tsym"]), r["side"], r["fill"])
                    for r in out if r["source"] == "slippage line" and r["kind"] == "entry"}
    out = [r for r in out if not (r["source"] == "entry line"
                                  and (r["algo_id"], r["ts"][:10], r.get("strike"), r["side"], r["fill"]) in slip_entries)]
    # Paper fills are not real.
    out = [r for r in out if r["mode"] != "paper"]
    for r in out:
        r["type"] = kind_of(r)
        r["rupees"] = round(r["per_unit"] * r["qty"], 2) if r.get("qty") else None
        r["over_limit"] = r["per_unit"] < -LIMIT_PER_UNIT - 1e-9
    out.sort(key=lambda r: r["ts"], reverse=True)
    return out


def _group(rows: list[dict]) -> dict:
    per = [r["per_unit"] for r in rows]
    rs = [r["rupees"] for r in rows if r.get("rupees") is not None]
    ages = [r["age_sec"] for r in rows if r.get("age_sec") is not None]
    return {
        "fills": len(rows),
        "average_per_unit": round(sum(per) / len(per), 2) if per else None,
        "worst_per_unit": min(per) if per else None,
        "best_per_unit": max(per) if per else None,
        "total_rupees": round(sum(rs), 2) if rs else 0.0,
        "average_rupees": round(sum(rs) / len(rs), 2) if rs else None,
        "over_limit": sum(1 for r in rows if r["over_limit"]),
        "median_age_sec": round(statistics.median(ages), 2) if ages else None,
    }


def summarise(rows: list[dict]) -> dict:
    """All fills, then entries, the program's own sells and Angel's resting orders apart."""
    return {
        "limit_per_unit": LIMIT_PER_UNIT,
        "all": _group(rows),
        "entry": _group([r for r in rows if r["type"] == "entry"]),
        "bot": _group([r for r in rows if r["type"] == "bot"]),
        "exchange": _group([r for r in rows if r["type"] == "exchange"]),
        "from_entry_lines": sum(1 for r in rows if r["source"] == "entry line"),
    }


def report(db, algo_id: str | None, start: str, end: str, trades: list[dict] | None = None) -> dict:
    """The period's fills and their summary. Asked of the journal by text, so the 2,000-line
    log cap of the report never drops one. Which lines hold the two texts is remembered between
    pages (Database.events_containing): searching a year of journal for them took 450 ms a page."""
    slip, entries = db.events_containing(("SLIPPAGE", "ENTER BUY"), algo_id=algo_id, date_from=start, date_to=end,
                                         limit=20000)
    events = slip + entries
    rows = rows_from(events, trades)
    return {"rows": rows, "summary": summarise(rows)}


TYPE_LABEL = {"entry": "Entry", "bot": "Program's sell", "exchange": "Angel's resting order"}


def lines(slip: dict) -> list[str]:
    """The summary as sentences, for the CSV and PDF."""
    s = slip["summary"]
    lim = s["limit_per_unit"]
    if not s["all"]["fills"]:
        return ["No real fill with a measured slippage in this period. Programs from v22 log one for every real fill;",
                "earlier programs logged only the entry's prices. Paper fills are not real fills and are not counted."]
    out = []
    for key, label in (("all", "All fills"), ("entry", "Entries"), ("bot", "Program's own sells"),
                       ("exchange", "Angel's resting stop / target")):
        g = s[key]
        if not g["fills"]:
            out.append(f"{label}: none measured")
            continue
        out.append(
            f"{label}: {g['fills']} fill(s), average {g['average_per_unit']:+.2f} a unit, worst {g['worst_per_unit']:+.2f}, "
            f"{g['over_limit']} worse than Rs {lim:.2f} a unit, Rs {g['total_rupees']:+,.2f} in all"
            + (f", median {g['median_age_sec']:.1f}s from the price read to the fill" if g["median_age_sec"] is not None else "")
        )
    out.append("Negative is worse than the reference price (paid more on a buy, received less on a sell).")
    if s["from_entry_lines"]:
        out.append(f"{s['from_entry_lines']} entr{'y' if s['from_entry_lines'] == 1 else 'ies'} read from the entry line "
                   "of a program before v22 (it logged no exit prices).")
    return out


COLUMNS = [("ts", "Time"), ("algo_id", "Algo Id"), ("type", "Fill"), ("reason", "Exit Reason"), ("tsym", "Contract"),
           ("side", "Side"), ("reference", "Reference"), ("ref", "Reference Price"), ("fill", "Fill Price"),
           ("per_unit", "Per Unit"), ("qty", "Qty"), ("rupees", "Rupees"), ("age_sec", "Price Age Sec"),
           ("over_limit", "Worse Than Limit"), ("source", "Read From"), ("trade_id", "Trade Id")]
