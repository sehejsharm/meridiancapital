"""Replay one recorded day through the paper gateway, minute by minute.

    python -m oms.replay --db <a COPY of the control-plane database> --day 2026-11-10 \\
        --plan plan.json --risk risk.json --store /tmp/oms-replay.db --out result.json

``plan.json`` is a list of ``{"at": "HH:MM:SS", "symbol": ..., "side": "BUY"|"SELL",
"quantity": n, "type": "MARKET"|"LIMIT", "limit": price?, "reduce_only": bool?, "key": id?}``.
``risk.json`` holds every :class:`oms.risk.RiskConfig` field: there are no defaults.

The clock steps through every recorded minute of the day (and one minute past the
last); at each step the plan's orders that are due are submitted, then the broker
is advanced. The database is only read (``mode=ro``); the order store must be a
separate file. Nothing here can reach a broker or a live program.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
from pathlib import Path

from oms.gateway import Gateway
from oms.model import OrderRequest, OrderType, Side
from oms.paper import PaperBroker
from oms.recorded import RecordedMinutes
from oms.risk import RiskConfig, RiskEngine
from oms.store import OrderStore


@dataclass(frozen=True)
class Intent:
    at: str                           # "HH:MM:SS"
    request: OrderRequest


def plan_from_json(items: list[dict], account: str = "PAPER", strategy: str = "replay") -> list[Intent]:
    out = []
    for i, it in enumerate(items, 1):
        kind = OrderType(str(it.get("type", "MARKET")).upper())
        out.append(Intent(str(it["at"]), OrderRequest(
            account=account, strategy_id=strategy, client_order_id=str(it.get("key") or f"plan-{i}"),
            symbol=str(it["symbol"]), side=Side(str(it["side"]).upper()), quantity=int(it["quantity"]),
            order_type=kind, limit_price=float(it["limit"]) if kind is OrderType.LIMIT else None,
            reduce_only=bool(it.get("reduce_only", False)))))
    return out


def replay_day(market: RecordedMinutes, plan: list[Intent], risk: RiskConfig, store_path: Path | str,
               *, fill_units_per_minute: int | None = None) -> dict:
    """Run ``plan`` against ``market``; the result is plain data (orders, fills, positions, P&L)."""
    store = OrderStore(store_path)
    gw = Gateway(store, RiskEngine(risk), PaperBroker(market, fill_units_per_minute=fill_units_per_minute), market)
    day = market.day
    minutes = market.all_minutes()
    if not minutes:
        return {"day": day, "error": "no recorded minutes for this day", "orders": [], "fills": []}
    steps = sorted({datetime.fromisoformat(f"{day}T{m}:00") for m in minutes}
                   | {datetime.fromisoformat(f"{day}T{minutes[-1]}:00") + timedelta(minutes=1)}
                   | {datetime.fromisoformat(f"{day}T{it.at}") for it in plan})
    pending = sorted(plan, key=lambda it: it.at)
    for step in steps:
        now = step.isoformat()
        gw.on_clock(now)
        while pending and f"{day}T{pending[0].at}" <= now:
            gw.submit(pending.pop(0).request, now)
    end = steps[-1].isoformat()
    gw.end_session(end)
    orders = store.orders()
    return {
        "day": day,
        "orders": [{**asdict(o), "side": o.side.value, "order_type": o.order_type.value, "state": o.state.value}
                   for o in orders],
        "fills": store.fills(),
        "positions": gw.positions(end),
        "day_pnl": gw.day_pnl(end),
        "switches": gw.switches(),
        "sources": {s: market.sources.get(s) for s in sorted({o.symbol for o in orders}) if market.has(s)},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True, help="a copy of the control-plane database (read only)")
    ap.add_argument("--day", required=True)
    ap.add_argument("--plan", required=True)
    ap.add_argument("--risk", required=True)
    ap.add_argument("--store", required=True, help="the OMS's own SQLite file (created)")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if Path(a.store).resolve() == Path(a.db).resolve():
        ap.error("the order store must be a separate file")
    market = RecordedMinutes.from_control_plane(a.db, a.day)
    result = replay_day(market, plan_from_json(json.loads(Path(a.plan).read_text())),
                        RiskConfig(**json.loads(Path(a.risk).read_text())), a.store)
    text = json.dumps(result, indent=2, default=str)
    if a.out:
        Path(a.out).write_text(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
