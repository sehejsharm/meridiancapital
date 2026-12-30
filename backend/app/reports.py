"""Downloadable session reports, in CSV and PDF.

The report is built once as a payload and then rendered into either format, so
the two can never disagree about the numbers. Everything the results page
shows is in here: the summary, the per-trade blotter, the slippage on every real
fill (app/slippage.py), the equity marks and the event log, because a report that omits the losing detail is not a record.

The PDF is written directly rather than through a reporting library. It is a
small, fixed layout — a cover block and monospaced tables — and hand-writing it
keeps the VM install to the three packages it already needs instead of pulling
in a rendering stack for one page of text.
"""

from __future__ import annotations

import csv
import io
from datetime import datetime

from app import ledger
from app import slippage
from app import metrics_core as core
from app.params import csv_row
from engine.clock import now_ist


def thin(points: list[dict], limit: int) -> list[dict]:
    """At most about `limit` of a curve's points for drawing it: every k-th
    sample, plus each session's first and last, so no day loses its open or
    close. A year of minute samples is 100,000 points, an 11 MB response that
    the chart cannot show at any width anyway."""
    if limit <= 0 or len(points) <= limit:
        return points
    step = -(-len(points) // limit)
    out = []
    for i, p in enumerate(points):
        day = (p.get("ts") or "")[:10]
        first = i == 0 or (points[i - 1].get("ts") or "")[:10] != day
        last = i == len(points) - 1 or (points[i + 1].get("ts") or "")[:10] != day
        if first or last or i % step == 0:
            out.append(p)
    return out


def context(db, every: list[dict], start: str, end: str) -> dict:
    """How the period's real-money figures fit with all of them (the Blotter's headline).

    Every real-money trade is in exactly one of: before the period, in it, after it.
    The three add up to the all-time figures, computed the same way the Blotter does.
    """
    rows = ledger.reconcile(db, [t for t in every if t.get("mode") == "live" and t.get("exit_ts")])

    def part(ts: list[dict]) -> dict:
        st = ledger.stats(ts)
        return {"trades": st["n"], "net": st["net"], "wins": st["wins"],
                "win_rate_pct": round(100.0 * st["win_rate"], 2) if st["n"] else None,
                "first": min((t["session_date"] for t in ts), default=None),
                "last": max((t["session_date"] for t in ts), default=None)}

    day = lambda t: str(t.get("session_date") or "")  # noqa: E731
    return {
        "before": part([t for t in rows if day(t) < start]),
        "period": part([t for t in rows if start <= day(t) <= end]),
        "after": part([t for t in rows if day(t) > end]),
        "all": part(rows),
    }


def inception(db, algo_id: str | None, every: list[dict] | None = None) -> str | None:
    """The first session anything was recorded for: the first trade, or the first balance on record."""
    every = every if every is not None else db.trades(limit=5000, algo_id=algo_id)
    days = [str(t["session_date"]) for t in every if t.get("session_date")]
    curve_algo = algo_id or ledger.live_algo(db)
    if curve_algo:
        days += list(ledger.openings(db, curve_algo)) or list(ledger.openings(db, curve_algo, paper=True))
    return min(days) if days else None


# The figures shown side by side for the selected period and since inception:
# (label, key, kind). The CSV, the PDF and the results page all read this list.
METRIC_ROWS = [
    ("Net P&L", "net", "money"),
    ("Return on opening capital", "return_pct", "pct"),
    ("Opening capital", "opening_capital", "money"),
    ("Trades", "trades", "int"),
    ("Win rate", "win_rate_pct", "pct"),
    ("Profit factor", "profit_factor", "ratio"),
    ("Expectancy (avg trade)", "expectancy", "money"),
    ("Average win", "avg_win", "money"),
    ("Average loss", "avg_loss", "money"),
    ("Payoff (avg win / avg loss)", "payoff", "ratio"),
    ("Max drawdown", "max_drawdown_rs", "money"),
    ("Max drawdown, % of peak", "max_drawdown_pct", "pct"),
    ("Longest under water (sessions)", "max_drawdown_duration_days", "int"),
    ("Sharpe per trade", "sharpe_per_trade", "ratio"),
    ("Sortino per trade", "sortino_per_trade", "ratio"),
    ("Sharpe, annualised", "sharpe_annual", "ratio"),
    ("Sortino, annualised", "sortino_annual", "ratio"),
]


def _block(s: dict, start: str | None, end: str | None) -> dict:
    """One column of the side-by-side figures, from metrics_core.summarise."""
    d = s["daily"]
    return {
        "start": start or s["first"], "end": end or s["last"],
        **{k: v for k, v in s.items() if k not in ("daily", "rolling_30d", "streak")},
        "win_rate_pct": round(100.0 * s["win_rate"], 2) if s["win_rate"] is not None else None,
        "sharpe_annual": d["sharpe"], "sortino_annual": d["sortino"], "volatility_annual": d["volatility"],
        "sessions": d["days"], "few_sessions": d["few_days"], "risk_free": d["risk_free"],
        "rolling_30d": s["rolling_30d"][-1] if s["rolling_30d"] else None,
    }


def build_payload(db, algo_id: str | None, start: str | None, end: str | None, title: str,
                  max_points: int | None = None, with_equity: bool = True, rf: float = core.DEFAULT_RF) -> dict:
    """The report for [start, end]; with no start, from inception, and with no end, to today.

    Its summary carries the selected period's figures and, beside them, the same
    figures since inception (``summary.period`` and ``summary.since_inception``),
    all from app.metrics_core."""
    every = db.trades(limit=5000, algo_id=algo_id)
    today = now_ist().date().isoformat()
    end = end or today
    start = start or inception(db, algo_id, every) or end
    # Real-money trades carry Angel's own charges and net (its ledger); the figures
    # the program recorded stay beside them for the record. Reconciled once over
    # every trade (a day's charges are worked out over all of that day's trades).
    reconciled = ledger.reconcile(db, every)
    trades = [dict(t) for t in reconciled if start <= (t.get("session_date") or "") <= end]
    for t in trades:
        t["charges_recorded"], t["net_recorded"] = t.get("charges"), t.get("net")
        t["charges"], t["net"] = t.get("charges_angel"), core.trade_net(t)
    # Newest first by when each trade was placed.
    trades.sort(key=lambda t: (t.get("entry_ts") or t.get("exit_ts") or "").replace(" ", "T"), reverse=True)
    # One account's curve over the whole period: with every algorithm selected,
    # the one trading real money (several accounts on one line drew a zigzag
    # between them), and every sample in the window, not the newest 5,000.
    curve_algo = algo_id or ledger.live_algo(db)
    opens = ledger.openings(db, curve_algo) if curve_algo else {}
    # The figures are one account's: real money whenever the period has any,
    # else paper. Paper trades beside real ones are listed, never added in. A
    # period without a single trade is the real account's when there is one.
    live = any(t.get("mode") == "live" for t in trades) or (not trades and bool(opens))
    if not live and curve_algo:
        opens = ledger.openings(db, curve_algo, paper=True)
    scope = "real money" if live else "paper"
    mode = "live" if live else "paper"
    counted = [t for t in trades if t.get("mode") == mode]
    closed = core.closed(counted, mode)
    # The minute-by-minute balance marks go into the CSV. The results page and the
    # tear sheet draw pnl_curve below and never read them: a year is 94,000 rows.
    # The balance is the real account's or the paper account's, as the report's trades are: never one line through both.
    equity = db.equity_curve(limit=200_000, algo_id=curve_algo, date_from=start, date_to=end,
                             paper=not live) if with_equity else []

    # Every figure is metrics_core's. Drawdown is on trading alone: the period's
    # opening capital (Angel's opening balance of its first session) plus each
    # closed trade's net in the order they closed, so money moved in or out is
    # never a loss. Returns are on that same opening capital, stated beside them.
    period = core.summarise(counted, opens, start, end, rf, mode=mode)
    itd = core.summarise(reconciled, opens, None, None, rf, mode=mode)
    pnl_curve, cum = [], 0.0
    for t in closed:
        n = core.trade_net(t)
        if n is None:
            continue
        cum += n
        pnl_curve.append({"ts": (t.get("exit_ts") or "").replace(" ", "T"), "equity": round(cum, 2),
                          "day_pl": round(n, 2), "realised_today": None, "peak_equity": None})

    # The period's newest 2,000 events, asked of the ts index. They used to be
    # filtered out of the newest 2,000 of all time, so a period further back than
    # that reported an empty log and "0 errors".
    events = db.events(limit=2000, algo_id=algo_id, date_from=start, date_to=end)
    live_closed = [t for t in closed if live]

    summary = {
        "context": context(db, every, start, end) if live else None,
        "scope": scope,
        "not_counted": len(trades) - len(counted),
        "trades": period["trades"],
        "open_trades": len(counted) - len(closed),
        "wins": period["wins"],
        "losses": period["losses"],
        "breakeven": period["breakeven"],
        "win_rate_pct": round(100.0 * period["win_rate"], 2) if period["win_rate"] is not None else 0.0,
        "net_pnl": period["net"],
        "gross_profit": period["gross_profit"],
        "gross_loss": period["gross_loss"],
        "profit_factor": period["profit_factor"],
        "largest_win": period["largest_win"] or 0.0,
        "largest_loss": period["largest_loss"] or 0.0,
        "average_trade": period["expectancy"] or 0.0,
        "total_charges": core.money_sum(float(t.get("charges") or 0.0) for t in closed),
        "max_drawdown_rs": period["max_drawdown_rs"],
        "max_drawdown_pct": period["max_drawdown_pct"],
        # The return basis, stated: Angel's opening balance of the period's first session.
        "opening_capital": period["opening_capital"],
        "opening_capital_date": period["opening_capital_date"],
        "return_pct": period["return_pct"],
        "return_basis": period["return_basis"],
        "errors": sum(1 for e in events if e.get("level") in ("error", "critical")),
        # Reconciliation, one category per real-money trade (never a trade in two).
        "matched_to_angel": sum(1 for t in live_closed if t.get("match") == ledger.MATCHED),
        "fund_transfer_trades": sum(1 for t in live_closed if t.get("match") == ledger.FUND_TRANSFER),
        "provisional_trades": sum(1 for t in live_closed if t.get("match") == ledger.PROVISIONAL),
        "reconciliation": ledger.reconciliation_summary(db, live_closed, curve_algo) if live else None,
        # Side by side: the selected period and every trade since inception, same definitions.
        "period": _block(period, start, end),
        "since_inception": _block(itd, None, None),
        "metric_rows": [{"label": lbl, "key": k, "kind": kind} for lbl, k, kind in METRIC_ROWS],
    }

    if max_points:
        # Drawn on screen: thinned once the drawdown has been measured on every
        # sample. The CSV and PDF keep every mark.
        equity = thin(equity, max_points)

    return {
        "title": title,
        "algo_id": algo_id or "all",
        "start": start,
        "end": end,
        "inception": itd["first"],
        "generated_at": now_ist().isoformat(timespec="seconds"),
        "summary": summary,
        "trades": trades,
        "equity": equity,
        # Cumulative trading P&L after each closed trade: the curve the page draws,
        # so it ends exactly at the period's net.
        "pnl_curve": pnl_curve,
        "events": events,
        # Every real fill's slippage, from the program's own SLIPPAGE (and older entry) lines,
        # asked of the journal apart so the 2,000-line log cap never drops one.
        "slippage": slippage.report(db, algo_id, start, end, every),
    }


TRADE_COLUMNS = [
    "session_date", "algo_id", "mode", "entry_ts", "exit_ts", "view", "side", "tsym",
    "strike", "expiry", "lots", "qty", "entry_prem", "exit_prem", "spot_entry",
    "spot_exit", "peak_pct", "gross", "charges", "net", "reason", "hold_min",
    "equity", "pnl_source", "reconciled", "match", "ledger_gap", "charges_recorded", "net_recorded",
]


def to_csv(payload: dict) -> str:
    """One file carrying the summary, the blotter, the equity marks and the log."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")

    w.writerow(csv_row([payload["title"]]))
    w.writerow(csv_row(["Algorithm", payload["algo_id"]]))
    w.writerow(["Period", f"{payload['start']} to {payload['end']}"])
    w.writerow(["Generated", payload["generated_at"]])
    w.writerow([])

    w.writerow(["SUMMARY"])
    for key, value in payload["summary"].items():
        if isinstance(value, (dict, list)):
            continue                     # the side-by-side table and reconciliation follow
        w.writerow([key.replace("_", " ").title(), "" if value is None else value])
    w.writerow([])

    s = payload["summary"]
    if s.get("period") and s.get("since_inception"):
        p, i = s["period"], s["since_inception"]
        w.writerow(["SELECTED PERIOD VS SINCE INCEPTION"])
        w.writerow(["Figure", f"Selected period ({p.get('start')} to {p.get('end')})",
                    f"Since inception ({i.get('start') or '-'} to {i.get('end') or '-'})"])
        for label, key, _kind in METRIC_ROWS:
            w.writerow([label, "" if p.get(key) is None else p.get(key), "" if i.get(key) is None else i.get(key)])
        w.writerow(["Return basis", p.get("return_basis"), i.get("return_basis")])
        w.writerow([])

    rec = s.get("reconciliation")
    if rec:
        w.writerow(["RECONCILIATION"])
        for line in ledger.reconciliation_lines(rec):
            w.writerow([line])
        w.writerow([])

    w.writerow(["TRADES"])
    w.writerow([c.replace("_", " ").title() for c in TRADE_COLUMNS])
    for t in payload["trades"]:
        w.writerow(csv_row(t.get(c, "") for c in TRADE_COLUMNS))
    w.writerow([])

    slip = payload.get("slippage")
    if slip is not None:
        w.writerow(["SLIPPAGE"])
        for line in slippage.lines(slip):
            w.writerow([line])
        if slip["rows"]:
            w.writerow([label for _k, label in slippage.COLUMNS])
            for r in slip["rows"]:
                w.writerow(csv_row("" if r.get(k) is None else r.get(k) for k, _label in slippage.COLUMNS))
        w.writerow([])

    w.writerow(["EQUITY MARKS"])
    w.writerow(["Timestamp", "Equity", "Realised Today", "Peak Equity", "Day P&L"])
    for e in payload["equity"]:
        w.writerow([e.get("ts"), e.get("equity"), e.get("realised_today"),
                    e.get("peak_equity"), e.get("day_pl")])
    w.writerow([])

    w.writerow(["EVENT LOG"])
    w.writerow(["Timestamp", "Level", "Source", "Message"])
    for e in payload["events"]:
        w.writerow(csv_row([e.get("ts"), e.get("level"), e.get("source"), e.get("message")]))

    return buf.getvalue()


# ── minimal PDF writer ───────────────────────────────────────────────────────
PAGE_W, PAGE_H = 595, 842  # A4 points
MARGIN = 40
LINE = 12
FONT = 8.5
LINES_PER_PAGE = int((PAGE_H - 2 * MARGIN) / LINE)


def _esc(text: str) -> str:
    return text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")


def _fit(text: str, width: int) -> str:
    text = str(text) if text is not None else ""
    return text if len(text) <= width else text[: width - 1] + "…"


def _money(v) -> str:
    try:
        return f"{float(v):,.2f}"
    except (TypeError, ValueError):
        return "-"


def _cell(v, kind: str) -> str:
    if v is None:
        return "-"
    if kind == "money":
        return _money(v)
    if kind == "pct":
        return f"{float(v):.2f} %"
    if kind == "ratio":
        return f"{float(v):.2f}"
    return str(v)


def _report_lines(payload: dict) -> list[str]:
    s = payload["summary"]
    profit_factor = f"{s['profit_factor']:.3f}" if s["profit_factor"] is not None else "n/a"
    # Trading alone: the fall of cumulative trade P&L from its high, never money
    # taken out of the account.
    drawdown = _money(-s["max_drawdown_rs"]) if s.get("max_drawdown_rs") else _money(0)
    if s.get("max_drawdown_pct") is not None:
        drawdown += f" ({s['max_drawdown_pct']:.2f}%)"
    lines = [
        payload["title"],
        "=" * 92,
        f"Algorithm : {payload['algo_id']}",
        f"Period    : {payload['start']} to {payload['end']}",
        f"Generated : {payload['generated_at']} IST",
        "",
        "SUMMARY" + (f" - {s.get('scope')} only" if s.get("scope") else "")
        + (f"; {s['not_counted']} other trade(s) listed below, not counted" if s.get("not_counted") else ""),
        "-" * 92,
        f"Trades closed   {s['trades']:>10}     Win rate      {s['win_rate_pct']:>10.2f} %",
        f"Wins            {s['wins']:>10}     Losses        {s['losses']:>10}",
        f"Trading P&L     {_money(s['net_pnl']):>10}     Avg trade     {_money(s['average_trade']):>10}",
        f"Gross profit    {_money(s['gross_profit']):>10}     Gross loss    {_money(s['gross_loss']):>10}",
        f"Largest win     {_money(s['largest_win']):>10}     Largest loss  {_money(s['largest_loss']):>10}",
        f"Profit factor   {profit_factor:>10}     Max drawdown  {drawdown:>10}",
        f"Charges paid    {_money(s['total_charges']):>10}     Errors logged {s['errors']:>10}",
        "",
    ]
    p, i = s.get("period"), s.get("since_inception")
    if p and i:
        p_span = _fit(f"{p.get('start') or '-'} to {p.get('end') or '-'}", 27)
        i_span = _fit(f"{i.get('start') or '-'} to {i.get('end') or '-'}", 27)
        lines += [
            "SELECTED PERIOD VS SINCE INCEPTION",
            "-" * 92,
            f"{'':<34}{'Selected period':>28}{'Since inception':>28}",
            f"{'':<34}{p_span:>28}{i_span:>28}",
        ]
        for label, key, kind in METRIC_ROWS:
            lines.append(f"{_fit(label, 33):<34}{_cell(p.get(key), kind):>28}{_cell(i.get(key), kind):>28}")
        lines += [f"Return basis: {p.get('return_basis')}"
                  + (f" ({_money(p['opening_capital'])} on {p['opening_capital_date']})" if p.get("opening_capital") else ""),
                  "Drawdown: opening capital + cumulative net P&L, trade by trade (money moved in or out is not a loss).",
                  ""]
    if s.get("reconciliation"):
        lines += ["RECONCILIATION", "-" * 92]
        lines += [_fit(x, 92) for x in ledger.reconciliation_lines(s["reconciliation"])]
        lines.append("")
    lines += [
        "TRADES",
        "-" * 92,
        f"{'Date':<11}{'Mode':<6}{'Side':<5}{'Contract':<22}{'Lots':>5}{'Entry':>9}{'Exit':>9}{'Net':>12}{'Reason':>12}",
    ]
    for t in payload["trades"]:
        lines.append(
            f"{_fit(t.get('session_date'), 10):<11}"
            f"{_fit(t.get('mode'), 5):<6}"
            f"{_fit(t.get('view'), 4):<5}"
            f"{_fit(t.get('tsym'), 21):<22}"
            f"{_fit(t.get('lots'), 4):>5}"
            f"{_fit(_money(t.get('entry_prem')), 8):>9}"
            f"{_fit(_money(t.get('exit_prem')), 8):>9}"
            f"{_fit(_money(t.get('net')), 11):>12}"
            f"{_fit(t.get('reason'), 11):>12}"
        )
    if not payload["trades"]:
        lines.append("(no trades in this period)")

    slip = payload.get("slippage")
    if slip is not None:
        lines += ["", "SLIPPAGE (negative is worse than the reference price)", "-" * 92]
        lines += [_fit(x, 92) for x in slippage.lines(slip)]
        if slip["rows"]:
            lines.append(f"{'Time':<17}{'Fill':<16}{'Reason':<12}{'Contract':<22}{'Ref':>8}{'Fill':>8}{'/unit':>7}")
            for r in slip["rows"][:300]:
                contract = r.get("tsym") or " ".join(str(v) for v in (r.get("strike"), r.get("side")) if v)
                lines.append(
                    f"{_fit(r['ts'][:16].replace('T', ' '), 16):<17}"
                    f"{_fit(slippage.TYPE_LABEL.get(r['type'], r['type']), 15):<16}"
                    f"{_fit(r.get('reason') or '', 11):<12}"
                    f"{_fit(contract, 21):<22}"
                    f"{r['ref']:>8.2f}{r['fill']:>8.2f}{r['per_unit']:>+7.2f}"
                )

    lines += ["", "EVENT LOG", "-" * 92]
    for e in payload["events"][:400]:
        lines.append(
            f"{_fit(e.get('ts'), 19):<20}{_fit(e.get('level'), 8):<9}{_fit(e.get('message'), 62)}"
        )
    if not payload["events"]:
        lines.append("(no events in this period)")
    return lines


def to_pdf(payload: dict) -> bytes:
    """Render the payload as a paginated, monospaced PDF."""
    lines = _report_lines(payload)
    pages = [lines[i : i + LINES_PER_PAGE] for i in range(0, len(lines), LINES_PER_PAGE)] or [[]]

    objects: list[bytes] = []

    def add(obj: bytes) -> int:
        objects.append(obj)
        return len(objects)

    font_id = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>")
    page_ids: list[int] = []
    content_ids: list[int] = []
    for page in pages:
        text = [b"BT", f"/F1 {FONT} Tf".encode(), f"{LINE} TL".encode(),
                f"1 0 0 1 {MARGIN} {PAGE_H - MARGIN} Tm".encode()]
        for line in page:
            text.append(b"(" + _esc(line).encode("latin-1", "replace") + b") Tj T*")
        text.append(b"ET")
        stream = b"\n".join(text)
        content_ids.append(add(b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream"))

    pages_id = len(objects) + len(pages) + 1
    for content_id in content_ids:
        page_ids.append(add(
            f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] "
            f"/Resources << /Font << /F1 {font_id} 0 R >> >> /Contents {content_id} 0 R >>".encode()
        ))
    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    actual_pages_id = add(f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode())
    catalog_id = add(f"<< /Type /Catalog /Pages {actual_pages_id} 0 R >>".encode())

    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"

    xref_at = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF\n"
    ).encode()
    return bytes(out)


def filename(payload: dict, ext: str) -> str:
    stamp = datetime.fromisoformat(payload["generated_at"]).strftime("%Y%m%d-%H%M")
    return f"meridian-{payload['algo_id']}-{payload['start']}-to-{payload['end']}-{stamp}.{ext}"
