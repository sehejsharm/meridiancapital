"""Shared pieces of the OMS prototype tests (tests/test_oms_*.py).

Prices: only the real one-minute option closes in ``fixtures/exit_paths.json`` (a
public archive of NIFTY weekly options, already used by test_exit_rules.py). They
are written into a scratch database in exactly the shape the control plane records
(``chain_minutes``), so the paper broker reads them the way it would read the VM's
own recordings. No price in these tests is made up (ground rule 4).

Risk limits: ``MADE_UP`` is invented for the tests and deliberately odd (a 7-unit lot).
It is not, and must not become, any production value.
"""

from __future__ import annotations

import json
from pathlib import Path

from oms.model import OrderRequest, OrderType, Side
from oms.recorded import RecordedMinutes
from oms.risk import RiskConfig

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "exit_paths.json").read_text())
TRADES = {t["day"]: t for t in FIXTURE["trades"]}

MADE_UP = RiskConfig(lot_size=7, max_lots_per_order=3, max_position_lots=5, max_orders_per_minute=4,
                     price_band_pct=15.0, max_reference_age_sec=150.0, daily_loss_limit=123.0)

HARD_STOP_DAY = "2021-06-09"          # a CE that rose then fell through its stop


def symbol(day: str) -> str:
    t = TRADES[day]
    return f"REC{day.replace('-', '')}{t['right']}"


def write_recording(db_path: Path, days: list[str] | None = None) -> None:
    """Write the fixture's real minute closes into ``chain_minutes`` the way the control plane does."""
    import sqlite3

    from shared.db import Database

    Database(db_path)                 # the control plane's own schema
    rows = []
    for day in days or list(TRADES):
        t = TRADES[day]
        for hhmm, price in t["bars"]:
            snap = {"tok1": [price, None, None, None, t["right"], symbol(day)], "_spot": [None]}
            rows.append((day, hhmm, json.dumps(snap, separators=(",", ":")), 0.0))
    with sqlite3.connect(db_path) as c:   # one transaction: chain_minute_put commits per row
        c.executemany("INSERT INTO chain_minutes(day, hhmm, snap, updated) VALUES(?,?,?,?)", rows)
    with sqlite3.connect(db_path) as c:   # into the main file, so a plain file copy carries the rows
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")


def market(tmp_path: Path, day: str = HARD_STOP_DAY) -> RecordedMinutes:
    db_path = tmp_path / "recorded.db"
    if not db_path.exists():
        write_recording(db_path)
    return RecordedMinutes.from_control_plane(db_path, day)


def bars(day: str = HARD_STOP_DAY) -> list[tuple[str, float]]:
    return [(h, float(p)) for h, p in TRADES[day]["bars"]]


def req(key: str, side: Side = Side.BUY, qty: int = 14, *, day: str = HARD_STOP_DAY, account: str = "PAPER-A",
        kind: OrderType = OrderType.MARKET, limit: float | None = None, reduce_only: bool = False,
        sym: str | None = None) -> OrderRequest:
    return OrderRequest(account=account, strategy_id="toy", client_order_id=key, symbol=sym or symbol(day),
                        side=side, quantity=qty, order_type=kind, limit_price=limit, reduce_only=reduce_only)


def at(hhmmss: str, day: str = HARD_STOP_DAY) -> str:
    return f"{day}T{hhmmss}"
