"""Daily NAV from the equity the programs record. Real data only: nothing here is modelled.

An algorithm's closing equity for a session is the last equity sample the program
recorded that session (its Angel balance figure). Calendar days with no session
(weekends, holidays, a day it did not run) carry the previous close forward: no P&L.

Paper money is nobody's money and never enters the books (the owner, 30 Dec 2026). A day
that ran on paper only is a day without a session: the last real-money close is carried
forward. An algorithm that has never traded real money has no closing equity, so an account
that joins a fund on paper is worth the cash booked to it and nothing else. It used to be
worth its paper balance: with no contribution behind it, all of it read as profit.

Cash booked to an algorithm's account between two sessions is added to the carried
figure from its date (flows are effective at the start of their day), so a deposit
made on a Saturday, or before the program's first session, is not read as a loss
followed by a profit. Once the next session is recorded, Angel's balance includes it.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.fund.models import ZERO, money


def closing_equity(db, algo_id: str, paper: bool = False) -> dict[str, Decimal]:
    """{session_date: closing equity} for one algorithm: each session's last real-money sample.

    ``paper``: the paper account's own curve instead, for showing how an algorithm does on paper, called that
    wherever it is shown. It is never part of a fund, of the firm's figures or of Angel's.

    Hops an index from one session to the next, as app/ledger.openings does for the first
    sample: two seeks per session (idx_equity_real holds the real-money samples alone)."""
    which = "mode = 'paper'" if paper else "mode IS NOT 'paper'"
    with db.conn() as c:
        rows = c.execute(
            f"""WITH RECURSIVE day(d) AS (
                   SELECT MIN(session_date) FROM equity_samples WHERE algo_id = ?1 AND {which}
                   UNION ALL
                   SELECT (SELECT MIN(session_date) FROM equity_samples
                           WHERE algo_id = ?1 AND session_date > day.d AND {which})
                   FROM day WHERE day.d IS NOT NULL)
               SELECT e.session_date, e.equity
               FROM day JOIN equity_samples e
                 ON e.id = (SELECT id FROM equity_samples WHERE algo_id = ?1 AND session_date = day.d AND {which}
                            ORDER BY id DESC LIMIT 1)
               ORDER BY e.session_date""",      # noqa: S608 - one of two fixed conditions
            (algo_id,),
        ).fetchall()
    return {r["session_date"]: money(r["equity"]) for r in rows if r["equity"] is not None}


def on_paper_only(db, algo_id: str) -> bool:
    """Whether this algorithm has balances on record and not one of them is real money."""
    with db.conn() as c:
        row = c.execute(
            """SELECT EXISTS(SELECT 1 FROM equity_samples WHERE algo_id = ?1 AND mode IS NOT 'paper') AS real,
                      EXISTS(SELECT 1 FROM equity_samples WHERE algo_id = ?1) AS any""", (algo_id,)).fetchone()
    return bool(row["any"]) and not row["real"]


def open_profit(db, algo_id: str, since: str, end: str) -> Decimal:
    """What the trade open now adds to (or takes from) the last real-money balance: the part of it that is not cash
    yet. Read from the same sample as that balance, so that the two always fit."""
    with db.conn() as c:
        row = c.execute(
            """SELECT unrealised FROM equity_samples WHERE algo_id = ? AND mode IS NOT 'paper'
                  AND session_date BETWEEN ? AND ? ORDER BY session_date DESC, id DESC LIMIT 1""",
            (algo_id, since, end)).fetchone()
    return money(row["unrealised"]) if row and row["unrealised"] is not None else ZERO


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
