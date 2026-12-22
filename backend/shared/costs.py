"""What one option round trip costs at Angel One, for the estimates in this repo.

A real trade is booked with Angel's own charges; these are for what never had any: replays of a rule on a recorded
path, and paper trades of the built-in engine's strategy modules. The tax on the sale of an option (STT) has gone up
three times and the copies of it in the code had not: the replays used 0.10% and the engine 0.05%, while Angel has
charged 0.15% since 1 April 2026 (S11, docs/RISK_REGISTER.md).
"""

from __future__ import annotations

from datetime import date

# From this day, this share of the premium received (Finance Acts 2023, 2024 (No. 2) and 2026).
STT_OPTION_SALE = (("2026-04-01", 0.0015), ("2024-10-01", 0.001), ("2023-04-01", 0.000625), ("", 0.0005))
BROKERAGE_ORDER = 20.0
EXCHANGE = 0.0003503             # NSE, on the premium turnover
SEBI = 1e-6
STAMP_BUY = 0.00003
GST = 0.18


def stt_option_sale(day: str | None = None) -> float:
    """The rate on ``day`` (YYYY-MM-DD), or today's."""
    day = str(day or date.today().isoformat())[:10]
    return next(rate for since, rate in STT_OPTION_SALE if day >= since)


def option_round_trip(entry: float, exit_: float, qty: int, day: str | None = None) -> float:
    """Brokerage on two orders, exchange, SEBI, stamp duty, STT and GST, unrounded."""
    buy, sell = entry * qty, exit_ * qty
    brokerage = 2 * BROKERAGE_ORDER
    exch, sebi = (buy + sell) * EXCHANGE, (buy + sell) * SEBI
    return brokerage + exch + sebi + buy * STAMP_BUY + sell * stt_option_sale(day) + GST * (brokerage + exch + sebi)
