"""Fee arithmetic: the management fee's daily accrual, the performance fee against a
high-water mark, and the period ends at which it crystallizes.

Every amount that moves between an investor's capital and the manager's account
is rounded half-up to the paisa here, once, and moved exactly: so the two always
add back up to the fund's NAV.
"""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from app.fund.models import ZERO, money

DAYS_IN_YEAR = Decimal(365)
HUNDRED = Decimal(100)


def pct(v) -> Decimal:
    return Decimal(str(v)) / HUNDRED


def mgmt_fee(base: Decimal, terms: dict) -> Decimal:
    """One calendar day's management fee on ``base`` (capital, or commitment): pct / 365."""
    if base <= 0:
        return ZERO
    return money(base * pct(terms["mgmt_fee_pct"]) / DAYS_IN_YEAR)


def perf_fee_accrued(capital: Decimal, hwm: Decimal, terms: dict) -> Decimal:
    """perf_fee_pct x max(0, capital - HWM x (1 + hurdle)): what would crystallize now."""
    if hwm <= 0 and capital <= 0:
        return ZERO
    over = capital - hwm * (1 + pct(terms["hurdle_pct"]))
    if over <= 0:
        return ZERO
    return money(over * pct(terms["perf_fee_pct"]))


def is_period_end(day: str, terms: dict) -> bool:
    """The last calendar day of a crystallization period: of the year ending with
    ``year_end_month`` (annual), or of every third month from it (quarterly)."""
    d = date.fromisoformat(day)
    if d.day != calendar.monthrange(d.year, d.month)[1]:
        return False
    yem = int(terms.get("year_end_month", 3))
    if terms.get("crystallization") == "quarterly":
        return (d.month - yem) % 3 == 0
    return d.month == yem


def redemption_split(capital: Decimal, accrued: Decimal, cash: Decimal) -> tuple[Decimal, Decimal]:
    """A redemption of ``cash`` (what leaves the fund) from a capital account with
    ``accrued`` performance fee: (fraction of the account redeemed, fee crystallized).

    The fee crystallizes pro rata: redeeming a fraction f of the account's value
    after the accrued fee takes f of that fee too, so the capital left carries
    exactly (1 - f) of the accrued fee and (1 - f) of the HWM."""
    net = capital - accrued
    if net <= 0:
        return Decimal(1), ZERO
    f = cash / net
    fee = money(accrued * min(f, Decimal(1))) if accrued > 0 else ZERO
    return f, fee
