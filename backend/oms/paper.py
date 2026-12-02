"""PaperBroker: fills orders against recorded real market prices, deterministically.

Fill rules (the same input always gives the same fills):

* An order can fill only on a recorded minute **strictly after** the minute it was
  submitted in, and only once that minute is over (a minute's reading is its last
  one). So an order never fills at a price that was not yet known when it was sent.
* **MARKET**: fills at the first such minute's recorded price.
* **LIMIT BUY at L**: fills at the first such minute whose price is at or below L;
  at the recorded price if that is the very first eligible minute (the order was
  marketable on arrival), otherwise at L (a resting order fills at its limit).
  SELL is the mirror image.
* ``fill_units_per_minute`` (optional) caps how much fills per minute, for partial
  fills; by default an order fills whole.
* A DAY order still working at :meth:`end_session` expires.
* An order for a symbol with **no recorded price that day is rejected**. The broker
  never invents a price (ground rule 4).

Failure injection for tests: :meth:`lose_next_reply` makes the next submit take the
order but lose the reply (the gateway must then reconcile with :meth:`lookup`), and
:meth:`refuse_next` makes it refuse outright.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from oms.model import Order, OrderType, Side
from oms.recorded import RecordedMinutes, hhmm_of, minute_end


class BrokerTimeout(Exception):
    """The broker did not answer: whether it took the order is unknown."""


@dataclass(frozen=True)
class BrokerAck:
    accepted: bool
    broker_order_id: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class BrokerEvent:
    kind: str                         # "fill" | "cancelled" | "expired"
    broker_order_id: str
    order_id: str
    ts: str
    qty: int = 0
    price: float | None = None
    fill_id: str | None = None
    reason: str | None = None


@dataclass
class _Working:
    order: Order
    broker_order_id: str
    submitted_hhmm: str
    filled: int = 0
    fills: int = 0
    status: str = "OPEN"              # OPEN | FILLED | CANCELLED | EXPIRED
    seen: set[str] = field(default_factory=set)   # minutes already considered


class PaperBroker:
    name = "paper"

    def __init__(self, market: RecordedMinutes, *, fill_units_per_minute: int | None = None):
        self.market = market
        self.fill_units_per_minute = fill_units_per_minute
        self._by_order: dict[str, _Working] = {}
        self._by_broker: dict[str, _Working] = {}
        self._seq = 0
        self._lose_reply = False
        self._refuse: str | None = None

    # ── failure injection (tests only) ─────────────────────────────────────────
    def lose_next_reply(self) -> None:
        self._lose_reply = True

    def refuse_next(self, reason: str) -> None:
        self._refuse = reason

    # ── orders ────────────────────────────────────────────────────────────────
    def submit(self, order: Order, ts: str) -> BrokerAck:
        """Take an order. Idempotent by the OMS order id: a second submit of the same order
        returns the first acknowledgement and places nothing new."""
        known = self._by_order.get(order.order_id)
        if known is not None:
            return BrokerAck(True, known.broker_order_id)
        if self._refuse:
            reason, self._refuse = self._refuse, None
            return BrokerAck(False, reason=reason)
        if str(ts)[:10] != self.market.day:
            return BrokerAck(False, reason=f"the paper broker has recordings for {self.market.day} only")
        if not self.market.has(order.symbol):
            return BrokerAck(False, reason=f"no recorded prices for {order.symbol} on {self.market.day}; "
                                           "the paper broker never invents a price")
        self._seq += 1
        w = _Working(order=order, broker_order_id=f"PB-{self.market.day}-{self._seq:05d}",
                     submitted_hhmm=hhmm_of(ts))
        self._by_order[order.order_id] = w
        self._by_broker[w.broker_order_id] = w
        if self._lose_reply:
            self._lose_reply = False
            raise BrokerTimeout(f"no reply for {order.order_id}")
        return BrokerAck(True, w.broker_order_id)

    def lookup(self, order_id: str) -> dict | None:
        """What the broker knows of an OMS order (for reconciling an UNKNOWN send)."""
        w = self._by_order.get(order_id)
        if w is None:
            return None
        return {"broker_order_id": w.broker_order_id, "status": w.status, "filled": w.filled}

    def cancel(self, broker_order_id: str, ts: str) -> BrokerEvent | None:
        w = self._by_broker.get(broker_order_id)
        if w is None or w.status != "OPEN":
            return None
        w.status = "CANCELLED"
        return BrokerEvent("cancelled", w.broker_order_id, w.order.order_id, str(ts)[:19], reason="cancelled")

    def advance(self, now: str) -> list[BrokerEvent]:
        """Every fill that the recorded minutes completed by ``now`` produce, oldest first."""
        now_dt = datetime.fromisoformat(str(now)[:19])
        events: list[BrokerEvent] = []
        for w in sorted(self._by_broker.values(), key=lambda x: x.broker_order_id):
            if w.status != "OPEN":
                continue
            eligible = self.market.first_after(w.order.symbol, w.submitted_hhmm)
            arrival_minute = eligible[0][0] if eligible else None
            for hhmm, price in eligible:
                if minute_end(self.market.day, hhmm) > now_dt:
                    break
                if hhmm in w.seen:
                    continue
                w.seen.add(hhmm)
                fill_price = self._fill_price(w.order, price, hhmm == arrival_minute)
                if fill_price is None:
                    continue
                remaining = w.order.quantity - w.filled
                qty = remaining if self.fill_units_per_minute is None else min(remaining, self.fill_units_per_minute)
                w.filled += qty
                w.fills += 1
                events.append(BrokerEvent("fill", w.broker_order_id, w.order.order_id,
                                          f"{self.market.day}T{hhmm}:59", qty=qty, price=fill_price,
                                          fill_id=f"{w.broker_order_id}-F{w.fills}"))
                if w.filled >= w.order.quantity:
                    w.status = "FILLED"
                    break
        events.sort(key=lambda e: (e.ts, e.broker_order_id))
        return events

    def end_session(self, ts: str) -> list[BrokerEvent]:
        out = []
        for w in sorted(self._by_broker.values(), key=lambda x: x.broker_order_id):
            if w.status == "OPEN":
                w.status = "EXPIRED"
                out.append(BrokerEvent("expired", w.broker_order_id, w.order.order_id, str(ts)[:19],
                                       reason="end of session (DAY order)"))
        return out

    @staticmethod
    def _fill_price(order: Order, price: float, arrival: bool) -> float | None:
        if order.order_type is OrderType.MARKET:
            return price
        limit = float(order.limit_price)
        if order.side is Side.BUY:
            if price <= limit:
                return price if arrival else limit
            return None
        if price >= limit:
            return price if arrival else limit
        return None
