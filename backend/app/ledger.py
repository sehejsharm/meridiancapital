"""Every real-money figure, reconciled to Angel One's own ledger.

A trade's P&L before charges comes from Angel's position book and is exact. Its
charges did not match: programs up to v7 booked them from Angel's brokerage
calculator, which disagrees with what Angel actually takes (Rs 80 against
Rs 73.68 on 12 Oct 2026), and v7's equity left charges out altogether. Angel's
truth is its balance. Two readings of it are on record for every session the
program ran:

* the opening balance, read from Angel when the session started (what the
  Angel app calls the "Opening Ledger Balance"); every equity sample carries it
  as ``equity - day_pl``;
* from v8, the trading balance itself, and for every closed trade the charges
  that balance actually lost (the program's money log).

The change from one session's opening balance to the next is, to the paisa,
what the account made or lost in between, after every charge on the contract
note. With one trade a day, that is the trade's net; its charges are its P&L
before charges minus that. A change that cannot be charges (a deposit or a
withdrawal between the two sessions) is never booked as charges: the trade
keeps its recorded figures and the gap is reported instead.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from app.fund import nav
from app.programs import PROGRAM_DIR

LEDGER = "Angel ledger"          # next session's opening balance
BALANCE = "Angel balance"        # v8: the trading balance right after the trade
RECORDED = "recorded"            # neither available yet: the program's own figure
TWO = Decimal("0.01")

# What the blotter says about each real-money trade: one category per trade,
# the same one the row's mark and the header's counts read.
MATCHED = "matched"              # Angel's figures, nothing else moved the balance
FUND_TRANSFER = "fund_transfer"  # a deposit or withdrawal moved the balance that session
PROVISIONAL = "provisional"      # the program's own figure until Angel's is read


def _d(v) -> Decimal | None:
    if v is None:
        return None
    try:
        return Decimal(str(v)).quantize(TWO)
    except (ArithmeticError, ValueError):
        return None


def _f(v: Decimal | None) -> float | None:
    return None if v is None else float(v)


def plausible_charges(c: Decimal, turnover: float) -> bool:
    """Charges, not a deposit or a withdrawal: at least a rupee, at most 0.6% of
    turnover + Rs 150 (Angel charges about Rs 70 on a 1-lot round trip)."""
    return Decimal("1.00") <= c <= Decimal(str(0.006 * turnover + 150.0))


def openings(db, algo_id: str, paper: bool = False) -> dict[str, Decimal]:
    """Each session's opening balance as the program read it from Angel: from its first real-money sample.

    A day on paper has none. What a program calls its balance there is its own paper account as often as Angel's
    (docs/templates starts one with Rs 2 lakh), and the difference between that and Angel's was then reported as
    money that had moved. ``paper``: the paper account's openings, for the figures of a period that ran on paper."""
    which = "mode = 'paper'" if paper else "mode IS NOT 'paper'"
    # Each session's first sample, found by hopping an index from one session to
    # the next: two index seeks per session, however many samples each holds.
    # Grouping over the index read every sample (a year of minute marks: ~10 ms
    # a call, several calls a request, more on the VM); a subquery per row
    # before that was quadratic.
    with db.conn() as c:
        rows = c.execute(
            f"""WITH RECURSIVE day(d) AS (
                   SELECT MIN(session_date) FROM equity_samples WHERE algo_id = ?1 AND {which}
                   UNION ALL
                   SELECT (SELECT MIN(session_date) FROM equity_samples
                           WHERE algo_id = ?1 AND session_date > day.d AND {which})
                   FROM day WHERE day.d IS NOT NULL)
               SELECT e.session_date, e.equity, e.day_pl
               FROM day JOIN equity_samples e
                 ON e.id = (SELECT id FROM equity_samples WHERE algo_id = ?1 AND session_date = day.d AND {which}
                            ORDER BY id LIMIT 1)
               ORDER BY e.session_date""",      # noqa: S608 - one of two fixed conditions
            (algo_id,),
        ).fetchall()
    out = {}
    for r in rows:
        if r["equity"] is None or r["day_pl"] is None:
            continue
        out[r["session_date"]] = _d(Decimal(str(r["equity"])) - Decimal(str(r["day_pl"])))
    return out


def money_log(algo_id: str, base: Path | None = None) -> list[dict]:
    """The v8 program's own per-trade money records (live only)."""
    path = (base or PROGRAM_DIR) / algo_id / "gk50k_money.jsonl"
    out = []
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and rec.get("mode", "live") == "live":
            out.append(rec)
    return out


def reconcile(db, trades: list[dict], base: Path | None = None) -> list[dict]:
    """The trades with Angel's figures beside the recorded ones.

    Adds ``charges_angel``, ``net_angel`` and ``reconciled`` ("Angel ledger",
    "Angel balance" or "recorded"), and on a session where the balance moved by
    more than charges can explain, ``ledger_gap`` — the amount that moved
    outside trading. Paper trades are returned as they are.
    """
    out = [dict(t) for t in trades]
    live = [t for t in out if t.get("mode") == "live" and t.get("exit_ts")]
    by_algo: dict[str, list[dict]] = {}
    for t in live:
        by_algo.setdefault(t.get("algo_id") or "", []).append(t)
    for algo_id, rows in by_algo.items():
        opens = openings(db, algo_id)
        days = sorted(opens)
        logged = {(r.get("entry_ts") or "")[:16]: r for r in money_log(algo_id, base)}
        by_day: dict[str, list[dict]] = {}
        for t in rows:
            by_day.setdefault(t["session_date"], []).append(t)
        for day, ts in by_day.items():
            gross = sum((_d(t.get("gross")) or Decimal(0)) for t in ts)
            turnover = sum(float((t.get("entry_prem") or 0) + (t.get("exit_prem") or 0)) * float(t.get("qty") or 0)
                           for t in ts)
            nxt = next((d for d in days if d > day), None)
            if day in opens and nxt is not None:
                change = opens[nxt] - opens[day]
                charges = gross - change
                if plausible_charges(charges, turnover):
                    _split(ts, charges, LEDGER)
                    for t in ts:
                        # Matched per session: this morning's opening balance to the next one's.
                        t["reconciled_on"] = nxt
                    continue
                for t in ts:
                    t["ledger_gap"] = _f(change - (gross - sum((_d(x.get("charges")) or Decimal(0)) for x in ts)))
            for t in ts:
                rec = logged.get((t.get("entry_ts") or "")[:16])
                if rec and rec.get("charges_angel_balance") is not None:
                    c = _d(rec["charges_angel_balance"])
                    t["charges_angel"], t["net_angel"] = _f(c), _f((_d(t.get("gross")) or Decimal(0)) - c)
                    t["reconciled"] = BALANCE
                else:
                    t["charges_angel"], t["net_angel"], t["reconciled"] = t.get("charges"), t.get("net"), RECORDED
    for t in out:
        if t.get("mode") != "live" or not t.get("exit_ts"):
            t.setdefault("charges_angel", t.get("charges"))
            t.setdefault("net_angel", t.get("net"))
            t.setdefault("reconciled", RECORDED)
        t["match"] = match_category(t)
    return out


def match_category(t: dict) -> str:
    """The one word the blotter shows for a trade, and the header counts.

    A session whose balance moved by more than charges can explain (a deposit or
    a withdrawal) is a fund-transfer session, whatever else matched: its row says
    so instead of a tick. The header once counted such a trade as "matched to
    Angel" when the v8 money log had its charges (16 and 19 Oct 2026: "26 of 27
    matched", with 25 ticks and two transfer notes in the table).
    """
    gap = t.get("ledger_gap")
    if gap is not None and abs(float(gap)) >= 0.01:
        return FUND_TRANSFER
    if t.get("reconciled") in (LEDGER, BALANCE):
        return MATCHED
    return PROVISIONAL


def _split(ts: list[dict], charges: Decimal, how: str) -> None:
    """One session's charges across its trades: all of it with one trade (always,
    for a one-trade-a-day strategy), else in proportion to the recorded charges."""
    if len(ts) == 1:
        shares = [charges]
    else:
        rec = [(_d(t.get("charges")) or Decimal(0)) for t in ts]
        total = sum(rec) or Decimal(len(ts))
        weights = rec if sum(rec) else [Decimal(1)] * len(ts)
        shares = [(charges * w / total).quantize(TWO) for w in weights]
        shares[-1] = charges - sum(shares[:-1])
    for t, c in zip(ts, shares):
        g = _d(t.get("gross")) or Decimal(0)
        t["charges_angel"], t["net_angel"], t["reconciled"] = _f(c), _f(g - c), how


def stats(trades: list[dict]) -> dict:
    """The blotter's headline figures over real-money trades, from Angel's numbers.

    Win rate, net, best and worst are app.metrics_core's definitions (the same
    ones Reports, the tear sheet and the desk metrics use)."""
    from app import metrics_core as core

    closed = core.closed(trades, "live")
    m = core.trade_metrics(core.nets_of(closed))
    gross = sum((_d(t.get("gross")) or Decimal(0)) for t in closed)
    charges = sum((_d(t.get("charges_angel")) or Decimal(0)) for t in closed)
    holds = [float(t["hold_min"]) for t in closed if t.get("hold_min") is not None]
    return {
        "n": len(closed),
        "wins": m["wins"],
        "losses": m["losses"],
        "breakeven": m["breakeven"],
        "win_rate": m["win_rate"] or 0.0,
        "net": m["net"],
        "gross": _f(gross),
        "charges": _f(charges),
        "best": m["best"] if m["best"] is not None else 0.0,
        "worst": m["worst"] if m["worst"] is not None else 0.0,
        "profit_factor": m["profit_factor"],
        "expectancy": m["expectancy"],
        "avg_hold": (sum(holds) / len(holds)) if holds else 0.0,
        # Distinct categories, summing to n: a trade on a fund-transfer session is
        # never also counted as matched.
        "reconciled": sum(1 for t in closed if (t.get("match") or match_category(t)) == MATCHED),
        "fund_transfer": sum(1 for t in closed if (t.get("match") or match_category(t)) == FUND_TRANSFER),
        "provisional": sum(1 for t in closed if (t.get("match") or match_category(t)) == PROVISIONAL),
        "scope": "real money",
    }


def live_algo(db) -> str | None:
    """The algorithm trading real money: the one with the latest real-money trade, else the one that wrote the latest
    real-money balance. None has yet: the one that wrote the latest balance on paper."""
    with db.conn() as c:
        for sql in ("SELECT algo_id FROM trades WHERE mode = 'live' ORDER BY id DESC LIMIT 1",
                    "SELECT algo_id FROM equity_samples WHERE mode IS NOT 'paper' ORDER BY id DESC LIMIT 1",
                    "SELECT algo_id FROM equity_samples ORDER BY id DESC LIMIT 1"):
            row = c.execute(sql).fetchone()
            if row and row["algo_id"]:
                return row["algo_id"]
    return None


def closing_balances(db, algo_id: str, live_balance: float | None = None,
                     today: str | None = None) -> list[dict]:
    """Each session's closing balance at Angel: the next session's opening
    balance; for the latest session, the live trading balance (v8) when known."""
    opens = openings(db, algo_id)
    days = sorted(opens)
    out = []
    for i, d in enumerate(days):
        if i + 1 < len(days):
            out.append({"session_date": d, "equity": _f(opens[days[i + 1]]), "source": LEDGER})
        elif live_balance is not None and (today is None or d == today):
            out.append({"session_date": d, "equity": _f(_d(live_balance)), "source": BALANCE})
        else:
            last = nav.closing_equity(db, algo_id).get(d)
            if last is not None:
                out.append({"session_date": d, "equity": _f(last), "source": RECORDED})
    return out


# ── what reconciliation was done, against what, and when ─────────────────────
# One summary for every place that shows reconciliation (Blotter, Reports,
# Reliability), so they all say the same thing in the same words.
SOURCE_KEYS = {LEDGER: "angel_ledger", BALANCE: "money_log", RECORDED: "recorded"}
SOURCE_LABELS = {
    "angel_ledger": "Angel ledger balance (each session's opening to the next)",
    "money_log": "Angel trading balance after the trade (the program's money log)",
    "angel_trade_book": "Angel order and trade book (after-close check)",
    "recorded": "recorded only (the program's own figure)",
}
SOURCE_SCOPE = {"angel_ledger": "day", "money_log": "trade", "angel_trade_book": "day", "recorded": "trade"}
READ, NOT_READ, COULD_NOT_READ = "read", "not_read", "could_not_read"


def _first_sample_ts(db, algo_id: str, day: str) -> str | None:
    with db.conn() as c:
        row = c.execute("SELECT ts FROM equity_samples WHERE algo_id = ? AND session_date = ? AND mode IS NOT 'paper' "
                        "ORDER BY id LIMIT 1", (algo_id, day)).fetchone()
    return row["ts"] if row else None


def _after_close(check: dict | None) -> dict:
    """The after-close check's reading of Angel's books, as a source line."""
    src = {"key": "angel_trade_book", "label": SOURCE_LABELS["angel_trade_book"], "scope": "day",
           "state": NOT_READ, "last_read_at": None, "day": None, "detail": None}
    if not isinstance(check, dict):
        src["detail"] = "the after-close check has not run yet"
        return src
    angel = str(check.get("angel") or "")
    src["day"] = check.get("day")
    src["checked_at"] = check.get("ran_at")
    if angel == "asked":
        src["state"], src["last_read_at"] = READ, check.get("ran_at")
        src["status"] = check.get("status")
        src["detail"] = ("fills and positions agree with the desk's records" if check.get("status") == "ok"
                         else f"{len(check.get('findings') or [])} finding(s): see Reliability")
    elif angel.startswith("could not be asked"):
        src["state"] = COULD_NOT_READ
        src["detail"] = angel.split(":", 1)[1].strip() if ":" in angel else angel
    else:
        src["detail"] = (angel.split(":", 1)[1].strip() if angel.startswith("not asked:") else angel) or "not asked"
    return src


STATE_WORDS = {READ: "read", NOT_READ: "not read yet", COULD_NOT_READ: "could not read"}


def reconciliation_lines(rec: dict) -> list[str]:
    """The summary in words, for the CSV and PDF (the page renders the same fields)."""
    if rec.get("state") == "no_trades":
        lines = ["No real-money trade closed: nothing to match."]
    else:
        lines = [f"{rec['matched']} of {rec['trades']} matched to Angel"
                 + (f"; {rec['fund_transfer']} on fund-transfer days" if rec.get("fund_transfer") else "")
                 + (f"; {rec['provisional']} provisional" if rec.get("provisional") else "")]
    if rec.get("source") and rec["source"] != "recorded":
        lines.append(f"Newest trade matched per {rec.get('scope')} against {rec.get('source_label')}"
                     + (f", read {rec['last_read_at']}" if rec.get("last_read_at") else ""))
    if rec.get("not_read_reason"):
        lines.append(f"Provisional: {rec['not_read_reason']}")
    for src in rec.get("sources") or []:
        lines.append(f"{src['label']} (per {src['scope']}): {STATE_WORDS.get(src['state'], src['state'])}"
                     + (f" at {src['last_read_at']}" if src.get("last_read_at") else "")
                     + (f" - {src['detail']}" if src.get("detail") else ""))
    return lines


def reconciliation_summary(db, trades: list[dict], algo_id: str | None = None,
                           base: Path | None = None, close_check: dict | None | bool = False) -> dict:
    """What the real-money trades were matched against, per source, and when it was last read.

    ``trades`` must already have been through :func:`reconcile`. Returns
    ``{source, last_read_at, matched, provisional, fund_transfer, not_read_reason,
    trades, state, sources: [...]}``: ``source`` is what the newest trade is
    matched against; each entry of ``sources`` says whether it was read
    (``read``), not yet (``not_read``) or failed (``could_not_read``), what it
    matches (a ``day`` or a ``trade``), and when. ``close_check`` is the
    after-close check's result (read from the database when not given).
    """
    closed = sorted((t for t in trades if t.get("mode") == "live" and t.get("exit_ts")),
                    key=lambda t: str(t.get("exit_ts") or "").replace(" ", "T"))
    cats = [t.get("match") or match_category(t) for t in closed]
    algo = algo_id or (closed[-1].get("algo_id") if closed else None) or live_algo(db)
    opens = openings(db, algo) if algo else {}
    days = sorted(opens)
    log = money_log(algo, base) if algo else []

    ledger_src = {"key": "angel_ledger", "label": SOURCE_LABELS["angel_ledger"], "scope": "day",
                  "state": READ if days else NOT_READ, "last_read_at": None, "day": days[-1] if days else None,
                  "trades": sum(1 for t in closed if t.get("reconciled") == LEDGER)}
    if days:
        ledger_src["last_read_at"] = _first_sample_ts(db, algo, days[-1])
        ledger_src["detail"] = f"latest opening balance read for {days[-1]}"
    else:
        ledger_src["detail"] = "no opening balance on record yet (the program reads it when a session starts)"
    log_ts = max((str(r.get("exit_ts") or r.get("ts") or r.get("entry_ts") or r.get("session_date") or "")
                  for r in log), default="") or None
    log_src = {"key": "money_log", "label": SOURCE_LABELS["money_log"], "scope": "trade",
               "state": READ if log else NOT_READ, "last_read_at": log_ts, "day": (log_ts or "")[:10] or None,
               "trades": sum(1 for t in closed if t.get("reconciled") == BALANCE),
               "detail": (f"{len(log)} trade record(s)" if log
                          else "no money log from the program (programs from v8 write one)")}
    if close_check is False:
        from app.close_check import K_LATEST
        close_check = db.kv_get(K_LATEST, None)
    book_src = _after_close(close_check if isinstance(close_check, dict) else None)

    newest = closed[-1] if closed else None
    key = SOURCE_KEYS.get(str(newest.get("reconciled")), "recorded") if newest else None
    last_read = {"angel_ledger": ledger_src["last_read_at"], "money_log": log_src["last_read_at"]}.get(key or "")
    provisional = [t for t, c in zip(closed, cats) if c == PROVISIONAL]
    reason = None
    if provisional:
        day = str(provisional[-1].get("session_date") or "")
        if day not in opens:
            reason = f"no Angel opening balance on record for {day}"
        elif not any(d > day for d in days):
            reason = f"Angel's ledger for {day} is read when the next session opens"
        else:
            reason = f"Angel's ledger could not be matched for {day}"
        if not log:
            reason += "; the program keeps no money log to match it sooner"
    return {
        "trades": len(closed),
        "matched": cats.count(MATCHED),
        "provisional": cats.count(PROVISIONAL),
        "fund_transfer": cats.count(FUND_TRANSFER),
        "source": key,
        "source_label": SOURCE_LABELS.get(key or ""),
        "scope": SOURCE_SCOPE.get(key or ""),
        "last_read_at": last_read,
        "not_read_reason": reason,
        "state": "no_trades" if not closed else "provisional" if provisional else "matched",
        "sources": [ledger_src, log_src, book_src],
    }
