"""The books of one fund, rebuilt day by day from inception (capital-account method).

Per fund, per calendar day, in order (docs/FUND_ACCOUNTING.md):

1. Flows, effective at the start of the day. Redemptions and distributions first
   (each crystallizes its share of the accrued performance fee and lowers the HWM
   in proportion), then contributions (which add to capital and to the HWM). A
   fee payment takes cash out of the manager's account.
2. The day's gross P&L, NAV(close) - NAV(previous close) - net flows, allocated
   pro rata to every account's balance after step 1: the investors' capital and
   the manager's balance (fees collected stay in the fund until paid out). Each
   share is rounded to the paisa; the rounding residual goes to the manager.
3. Management fee: capital (or commitment) x pct / 365, from each investor that is
   not fee-exempt to the manager.
4. Performance fee accrued against each investor's own HWM; crystallized at a
   period end (or a crystallization the owner booked), when it moves to the manager
   and the HWM resets to the capital after the fee.

So on every day: sum of investor capital + manager balance == NAV, exactly.

Beside that balance each account keeps its ``principal``: the money the investor put in that
is still in. A payout comes out of the profit in the account first; only what is more than
that lowers the principal (at a loss, by the part of the account that is paid out). Taking a
profit out therefore leaves an investor's share of the capital as it was. It decides nothing
in the steps above: each day's P&L goes by the money in the accounts.

The books are a pure function of what is stored (equity samples, flows, terms), so
they are rebuilt on read; a cache keyed on everything they depend on keeps that cheap.
"""

from __future__ import annotations

import threading
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal

from app.fund import fees, models, nav
from app.fund.models import CASH_SIGN, ZERO, money

ONE = Decimal(1)


@dataclass
class Account:
    investor_id: int
    fee_exempt: bool
    capital: Decimal = ZERO
    hwm: Decimal = ZERO
    accrued: Decimal = ZERO
    value_prev: Decimal = ZERO
    contributed: Decimal = ZERO
    redeemed: Decimal = ZERO        # cash out: redemptions
    distributed: Decimal = ZERO     # cash out: distributions
    mgmt_paid: Decimal = ZERO
    perf_paid: Decimal = ZERO
    gross_pnl: Decimal = ZERO
    principal: Decimal = ZERO       # of what was put in, what is still in
    from_profit: Decimal = ZERO     # of what was paid out, what was profit
    weight: Decimal = ZERO          # its part of the last day's P&L
    growth: Decimal = ONE           # time-weighted, after fees (value net of the accrued performance fee)
    started: bool = False


@dataclass
class Books:
    fund: dict
    days: list[str]
    rows: list[dict]                               # one per day, fund level
    accounts: dict[int, list[dict]]                # investor id -> one row per day
    totals: dict[int, Account]                     # investor id -> state at the last day
    manager: list[Decimal]                         # manager balance per day
    events: list[dict]                             # crystallizations
    algo_equity: dict[str, dict[str, Decimal]]     # algorithm -> day -> equity
    algo_pnl: dict[str, dict[str, Decimal]]        # algorithm -> day -> gross P&L
    algo_flows: dict[str, dict[str, Decimal]]      # algorithm -> day -> net cash booked to its account
    session_days: set[str]
    open_pnl: Decimal = ZERO                       # what the trades open now add to the last NAV
    # payout -> (of it profit, of it capital, what the principal went down by: more than that at a loss)
    payouts: dict[int, tuple[Decimal, Decimal, Decimal]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    # The ones among them that say money was paid out that was not there: (whose: an investor, None the manager; what).
    uncovered: list[tuple[int | None, str]] = field(default_factory=list)

    def index(self, day: str) -> int | None:
        if not self.days or day < self.days[0]:
            return None
        if day > self.days[-1]:
            return len(self.days) - 1
        return self.days.index(day)


def _attributed(tx: dict, algo_ids: list[str]) -> str | None:
    if tx.get("algo_id"):
        return tx["algo_id"]
    return algo_ids[0] if len(algo_ids) == 1 else None


def build(db, fund_id: int, end: str | None = None) -> Books:
    """The fund's books from inception to ``end`` (default today), from the cache when nothing changed."""
    end = end or models.today()
    key = (str(db.path), fund_id, end, _signature(db, fund_id))
    with _cache_lock:
        hit = _cache.get(key)
    if hit is not None:
        return hit
    books = _build(db, fund_id, end)
    with _cache_lock:
        if len(_cache) > 64:
            _cache.clear()
        _cache[key] = books
    return books


_cache: dict[tuple, Books] = {}
_cache_lock = threading.Lock()


def _signature(db, fund_id: int) -> tuple:
    models.ensure(db)
    with db.conn() as c:
        row = c.execute(
            """SELECT
                 (SELECT IFNULL(MAX(id), 0) FROM equity_samples) AS eq,
                 (SELECT COUNT(*) || ':' || IFNULL(MAX(id), 0) || ':' || IFNULL(SUM(voided_ts IS NOT NULL), 0) || ':' ||
                         IFNULL(SUM(algo_id IS NULL), 0) || ':' || IFNULL(SUM(deleted_at IS NOT NULL), 0)
                    FROM fund_transactions WHERE fund_id = ?1) AS tx,
                 (SELECT IFNULL(MAX(id), 0) FROM fund_terms WHERE fund_id = ?1) AS terms,
                 (SELECT COUNT(*) || ':' || IFNULL(MAX(added_ts), '') || ':' || IFNULL(GROUP_CONCAT(algo_id), '')
                    FROM fund_algos WHERE fund_id = ?1) AS algos,
                 (SELECT COUNT(*) || ':' || IFNULL(MAX(id), 0) || ':' || IFNULL(SUM(voided_at IS NOT NULL), 0) || ':' ||
                         IFNULL(MAX(updated_at), '') FROM fund_commitments) AS com,
                 (SELECT IFNULL(MAX(id), 0) FROM fund_crystallizations WHERE fund_id = ?1) AS cry,
                 (SELECT COUNT(*) || ':' || IFNULL(SUM(fee_exempt), 0) || ':' || IFNULL(MAX(updated_ts), '')
                    FROM fund_investors) AS inv,
                 (SELECT inception || ':' || status FROM fund_funds WHERE id = ?1) AS fund""",
            (fund_id,),
        ).fetchone()
    return tuple(row)


def _build(db, fund_id: int, end: str, txs: list[dict] | None = None) -> Books:
    """``txs``: other transactions than the ones that are stored (uncovered_by())."""
    fund = models.require_fund(db, fund_id)
    start = fund["inception"]
    span = nav.days(start, end) if end >= start else []
    members = fund["algos"]
    algo_ids = [m["algo_id"] for m in members]
    if txs is None:
        txs = models.transactions(db, fund_id=fund_id)
    commitments = models.commitments(db, fund_id=fund_id)
    history = models.terms_history(db, fund_id)
    manual = models.crystallization_dates(db, fund_id)

    # ── NAV: each algorithm account's equity, plus cash booked to no account ──
    algo_flows: dict[str, dict[str, Decimal]] = {a: {} for a in algo_ids}
    cash_flows: dict[str, Decimal] = {}
    for tx in txs:
        sign = CASH_SIGN.get(tx["type"])
        if not sign:
            continue
        amt = tx["amount"] * sign
        a = _attributed(tx, algo_ids)
        bucket = algo_flows[a] if a in algo_flows else cash_flows
        bucket[tx["date"]] = bucket.get(tx["date"], ZERO) + amt
    algo_equity: dict[str, dict[str, Decimal]] = {}
    session_days: set[str] = set()
    for m in members:
        series, sessions = nav.algo_series(nav.closing_equity(db, m["algo_id"]), span, m["since"],
                                           algo_flows.get(m["algo_id"]))
        algo_equity[m["algo_id"]] = series
        session_days |= sessions
    algo_pnl: dict[str, dict[str, Decimal]] = {a: {} for a in algo_ids}
    for a in algo_ids:
        prev = ZERO
        for d in span:
            e = algo_equity[a][d]
            algo_pnl[a][d] = e - prev - algo_flows.get(a, {}).get(d, ZERO)
            prev = e
    cash = ZERO
    nav_by_day: dict[str, Decimal] = {}
    for d in span:
        cash += cash_flows.get(d, ZERO)
        nav_by_day[d] = sum((algo_equity[a][d] for a in algo_ids), ZERO) + cash

    # ── the investors ─────────────────────────────────────────────────────────
    involved = sorted({t["investor_id"] for t in txs if t["investor_id"] is not None}
                      | {c["investor_id"] for c in commitments})
    accts: dict[int, Account] = {}
    for iid in involved:
        row = models.investor_row(db, iid)
        accts[iid] = Account(iid, bool(row and row["fee_exempt"]))
    by_day: dict[str, list[dict]] = {}
    for tx in txs:
        by_day.setdefault(tx["date"], []).append(tx)
    committed: dict[int, Decimal] = dict.fromkeys(involved, ZERO)
    called: dict[int, Decimal] = dict.fromkeys(involved, ZERO)
    com_by_day: dict[str, list[dict]] = {}
    for c in commitments:
        if c["date"] < start:
            committed[c["investor_id"]] += c["amount"]
        else:
            com_by_day.setdefault(c["date"], []).append(c)
    for tx in txs:
        if tx["type"] == "call" and tx["date"] < start and tx["investor_id"] in called:
            called[tx["investor_id"]] += tx["amount"]

    rows: list[dict] = []
    per_inv: dict[int, list[dict]] = {iid: [] for iid in involved}
    manager_series: list[Decimal] = []
    events: list[dict] = []
    problems: list[str] = []
    uncovered: list[tuple[int | None, str]] = []
    payouts: dict[int, tuple[Decimal, Decimal, Decimal]] = {}
    manager = ZERO
    prev_nav = ZERO
    for d in span:
        terms = models.terms_on(history, d)
        day_txs = by_day.get(d, [])
        net_flow = sum((t["amount"] * CASH_SIGN[t["type"]] for t in day_txs if t["type"] in CASH_SIGN), ZERO)
        gross = nav_by_day[d] - prev_nav - net_flow
        for c in com_by_day.get(d, []):
            committed[c["investor_id"]] += c["amount"]
        day = {iid: {"contributions": ZERO, "redemptions": ZERO, "distributions": ZERO, "pnl": ZERO,
                     "mgmt_fee": ZERO, "perf_fee_crystallized": ZERO} for iid in involved}
        cryst_today = ZERO

        # 1. flows: money out first (at the previous close's figures), then money in.
        for t in day_txs:
            if t["type"] == "call" and t["investor_id"] in called:
                called[t["investor_id"]] += t["amount"]
        for t in day_txs:
            if t["type"] not in ("redemption", "distribution") or t["investor_id"] not in accts:
                continue
            a = accts[t["investor_id"]]
            f, fee = fees.redemption_split(a.capital, a.accrued, t["amount"])
            if t["amount"] > a.capital - a.accrued:
                uncovered.append((a.investor_id, f"{d}: a {t['type']} of {t['amount']} exceeds investor "
                                                 f"{a.investor_id}'s value"))
                problems.append(uncovered[-1][1])
            a.capital -= t["amount"] + fee
            manager += fee
            a.hwm = money(a.hwm * max(ONE - f, ZERO))
            a.accrued = money(a.accrued - fee) if a.accrued > fee else ZERO
            a.perf_paid += fee
            cryst_today += fee
            key = "redemptions" if t["type"] == "redemption" else "distributions"
            day[a.investor_id][key] += t["amount"]
            day[a.investor_id]["perf_fee_crystallized"] += fee
            if t["type"] == "redemption":
                a.redeemed += t["amount"]
            else:
                a.distributed += t["amount"]
            if fee:
                events.append({"date": d, "investor_id": a.investor_id, "amount": fee, "reason": t["type"]})
        for t in day_txs:
            if t["type"] == "contribution" and t["investor_id"] in accts:
                a = accts[t["investor_id"]]
                a.capital += t["amount"]
                a.hwm += t["amount"]
                a.contributed += t["amount"]
                a.started = True
                day[a.investor_id]["contributions"] += t["amount"]
            elif t["type"] == "fee_payment":
                if t["amount"] > manager:
                    uncovered.append((None, f"{d}: a fee payment of {t['amount']} exceeds the manager's balance"))
                    problems.append(uncovered[-1][1])
                manager -= t["amount"]

        # 2. gross P&L, pro rata to every balance after the flows; residual to the manager.
        weights = {iid: max(a.capital, ZERO) for iid, a in accts.items()}
        total = sum(weights.values(), ZERO) + max(manager, ZERO)
        for iid, w in weights.items():
            accts[iid].weight = w / total if total > 0 else ZERO
        allocated = ZERO
        if total > 0 and gross:
            for iid, w in weights.items():
                if w:
                    share = money(gross * w / total)
                    accts[iid].capital += share
                    accts[iid].gross_pnl += share
                    day[iid]["pnl"] = share
                    allocated += share
        manager += gross - allocated

        # 3. management fee, 4. performance fee accrued; crystallized at a period end.
        mgmt_today = ZERO
        crystallize = fees.is_period_end(d, terms) or d in manual
        for iid, a in accts.items():
            if a.fee_exempt or a.capital <= 0:
                a.accrued = ZERO
                if crystallize and not terms["hwm"]:
                    a.hwm = max(a.capital, ZERO)
                continue
            base = committed[iid] if terms["mgmt_fee_basis"] == "committed" else a.capital
            fee = fees.mgmt_fee(base, terms)
            a.capital -= fee
            a.mgmt_paid += fee
            manager += fee
            mgmt_today += fee
            day[iid]["mgmt_fee"] = fee
            a.accrued = fees.perf_fee_accrued(a.capital, a.hwm, terms)
            if crystallize:
                fee = a.accrued
                if fee > 0:
                    a.capital -= fee
                    a.perf_paid += fee
                    manager += fee
                    cryst_today += fee
                    day[iid]["perf_fee_crystallized"] += fee
                    events.append({"date": d, "investor_id": iid, "amount": fee,
                                   "reason": "manual" if d in manual and not fees.is_period_end(d, terms)
                                   else "period_end"})
                    a.hwm = a.capital
                elif not terms["hwm"]:
                    a.hwm = a.capital
                a.accrued = ZERO

        for iid, a in accts.items():
            _principal(a, day[iid], [t for t in day_txs if t["investor_id"] == iid], payouts)

        # The day's rows.
        inv_value_prev = sum((a.value_prev for a in accts.values()), ZERO)
        inv_flow = ZERO
        inv_capital = ZERO
        accrued_total = ZERO
        for iid, a in accts.items():
            x = day[iid]
            flow = x["contributions"] - x["redemptions"] - x["distributions"]
            inv_flow += flow
            value = a.capital - a.accrued
            base = a.value_prev + flow
            net_pnl = value - a.value_prev - flow
            ret = (net_pnl / base) if base > 0 else ZERO
            if a.started:
                a.growth *= ONE + ret
            per_inv[iid].append({
                "date": d, "capital": a.capital, "hwm": a.hwm, "perf_fee_accrued": a.accrued, "value": value,
                "principal": a.principal,
                "committed": committed[iid], "called": max(called[iid], a.contributed),
                "net_pnl": net_pnl, "return": ret, "growth": a.growth, **x,
            })
            a.value_prev = value
            inv_capital += a.capital
            accrued_total += a.accrued
        inv_value = inv_capital - accrued_total
        base = inv_value_prev + inv_flow
        net_ret = ((inv_value - inv_value_prev - inv_flow) / base) if base > 0 else ZERO
        if inv_capital + manager != nav_by_day[d]:      # cannot happen: every step above moves exact paisa
            problems.append(f"{d}: investor capital + manager balance does not equal NAV")
        rows.append({
            "date": d, "nav": nav_by_day[d], "flows": net_flow, "gross_pnl": gross, "mgmt_fee": mgmt_today,
            "perf_fee_accrued": accrued_total, "perf_fee_crystallized": cryst_today, "net_return": net_ret,
            "investor_capital": inv_capital, "investor_value": inv_value, "investor_flows": inv_flow, "manager_balance": manager,
            "session": d in session_days,
        })
        manager_series.append(manager)
        prev_nav = nav_by_day[d]
    return Books(fund=fund, days=span, rows=rows, accounts=per_inv, totals=accts, manager=manager_series,
                 events=events, algo_equity=algo_equity, algo_pnl=algo_pnl, algo_flows=algo_flows, session_days=session_days,
                 open_pnl=sum((nav.open_profit(db, m["algo_id"], m["since"], end) for m in members), ZERO),
                 payouts=payouts, problems=problems, uncovered=uncovered)


def _principal(a: Account, day: dict, txs: list[dict], payouts: dict[int, tuple[Decimal, Decimal, Decimal]]) -> None:
    """The day's flows taken to the account's principal, with the day's P&L and fees already in ``a``.

    The profit there is to take is the larger of two: what was there at the last close, and what is there with this
    day's result. A profit made and taken out on one day is a profit, and one taken in the morning stays one when the
    day then ends lower."""
    was = a.principal
    a.principal += day["contributions"]
    out = day["redemptions"] + day["distributions"]
    if not out:
        return
    profit = left = max(a.value_prev - was, a.capital - a.accrued + out - a.principal, ZERO)
    # What the capital was worth when the money went out: less than itself at a loss, and the part of the account that
    # goes then takes its part of the loss with it.
    worth = was if profit else max(a.value_prev, ZERO)
    for t in txs:
        if t["type"] not in ("redemption", "distribution"):
            continue
        part = min(t["amount"], left)
        left -= part
        own, cut = t["amount"] - part, ZERO
        if own:
            old = min(own, worth)
            cut = was if old == worth else money(was * old / worth)
            was -= cut
            worth -= old
            cut = min(cut + own - old, a.principal)     # more than there was: out of the day's contributions
            a.principal -= cut
        payouts[t["id"]] = (part, own, cut)
    a.from_profit += profit - left


def state_before(db, fund_id: int, day: str) -> Books:
    """The books up to the close of the day before ``day`` (for checking a new redemption)."""
    from datetime import date, timedelta

    prev = (date.fromisoformat(day) - timedelta(days=1)).isoformat()
    return build(db, fund_id, end=prev)


def uncovered_by(db, fund_id: int, whose: int | None, add: dict | None = None, void: int | None = None) -> list[str]:
    """What an investor (None: the manager) would have been paid that was not there, with one more entry in the books
    or without one of them. Nothing is saved.

    A payout is checked against the close of the day before its own (state_before()). That says nothing about a second
    one on the same day, nor about one dated before others that are booked already: each passed, and together they paid
    the same money out twice. What was uncovered before is left out: it does not stand in the way of anything else."""
    txs = [t for t in models.transactions(db, fund_id=fund_id) if t["id"] != void]
    if add is not None:
        last = max((t["id"] for t in txs), default=0) + 1
        txs = sorted([*txs, {"note": "", "algo_id": None, **add, "id": last}], key=lambda t: (t["date"], t["id"]))
    then = _build(db, fund_id, models.today(), txs)      # never from the cache, nor into it: these are not the books
    new = Counter(then.uncovered) - Counter(build(db, fund_id).uncovered)
    return [what for (who, what) in new.elements() if who == whose]
