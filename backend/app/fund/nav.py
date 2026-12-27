"""Daily NAV from the equity the programs record. Real data only: nothing here is modelled.

An algorithm's closing equity for a session is the last equity sample the program
recorded that session (its Angel balance figure). Calendar days with no session
(weekends, holidays, a day it did not run) carry the previous close forward: no P&L.

A session on paper closes at the balance Angel showed that morning. The program's own
figure is that balance plus the paper trade's result, and no money was made or lost.

Cash booked to an algorithm's account between two sessions is added to the carried
figure from its date (flows are effective at the start of their day), so a deposit
made on a Saturday, or before the program's first session, is not read as a loss
followed by a profit. Once the next session is recorded, Angel's balance includes it.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.fund.models import ZERO, money


def closing_equity(db, algo_id: str) -> dict[str, Decimal]:
    """{session_date: closing equity} for one algorithm: each session's last real-money sample.

    On a day that ran on paper only: the opening balance, Angel's own that morning (nothing on
    record: the day is left out and the last close is carried). An algorithm that has never
    traded real money keeps its paper curve.

    Hops the (algo_id, session_date, id) index from one session to the next, as
    app/ledger.openings does for the first sample: two seeks per session."""
    with db.conn() as c:
        rows = c.execute(
            """WITH RECURSIVE day(d) AS (
                   SELECT MIN(session_date) FROM equity_samples WHERE algo_id = ?1
                   UNION ALL
                   SELECT (SELECT MIN(session_date) FROM equity_samples
                           WHERE algo_id = ?1 AND session_date > day.d)
                   FROM day WHERE day.d IS NOT NULL)
               SELECT e.session_date, e.equity, e.day_pl, e.mode
               FROM day JOIN equity_samples e
                 ON e.id = IFNULL(
                     (SELECT MAX(id) FROM equity_samples WHERE algo_id = ?1 AND session_date = day.d AND mode IS NOT 'paper'),
                     (SELECT MAX(id) FROM equity_samples WHERE algo_id = ?1 AND session_date = day.d))
               ORDER BY e.session_date""",
            (algo_id,),
        ).fetchall()
    real = any(r["mode"] != "paper" for r in rows)
    out: dict[str, Decimal] = {}
    for r in rows:
        equity = r["equity"]
        if real and r["mode"] == "paper":
            equity = None if r["day_pl"] is None else Decimal(str(equity)) - Decimal(str(r["day_pl"]))
        if equity is not None:
            out[r["session_date"]] = money(equity)
    return out


def days(start: str, end: str) -> list[str]:
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    out = []
    while a <= b:
        out.append(a.isoformat())
        a += timedelta(days=1)
    return out


def algo_series(closes: dict[str, Decimal], span: list[str], since: str | None = None,
                flows: dict[str, Decimal] | None = None) -> tuple[dict[str, Decimal], set[str]]:
    """Each calendar day's equity for one algorithm account, and the days it had a session.

    ``since``: sessions before it are not counted (the account joined a fund then).
    ``flows``: {day: net cash booked to this account that day}, added to a carried
    figure until the next session's balance (which includes it) replaces it."""
    flows = flows or {}
    sessions = sorted(d for d in closes if since is None or d >= since)
    out: dict[str, Decimal] = {}
    session_days: set[str] = set()
    last, last_session = ZERO, None
    i = 0
    # Sessions and cash before the span still set where it starts.
    first = span[0] if span else ""
    while i < len(sessions) and sessions[i] < first:
        last, last_session = closes[sessions[i]], sessions[i]
        i += 1
    pending = sum((amt for d, amt in flows.items() if d < first and (last_session is None or d > last_session)), ZERO)
    for d in span:
        if i < len(sessions) and sessions[i] == d:
            last, pending = closes[d], ZERO
            session_days.add(d)
            i += 1
        else:
            pending += flows.get(d, ZERO)
        out[d] = last + pending
    return out, session_days
