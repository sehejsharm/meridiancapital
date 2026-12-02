"""The order: what a strategy asks for, and the states it can be in.

An order moves only along the arrows in ``TRANSITIONS``. Anything else raises
:class:`InvalidTransition`, so a late or duplicated broker message can never move a
filled order back to open, or a cancelled order to filled.

::

    NEW ──risk fails──▶ RISK_REJECTED
     │
     ▼ risk passes
    ACCEPTED ──────────────────────────────▶ CANCELLED (kill switch before send)
     │
     ▼ handed to the broker
    SENT ──timeout / lost reply──▶ UNKNOWN ──reconciled──▶ OPEN | FILLED | REJECTED | ...
     │
     ├─▶ REJECTED (broker refused)
     ▼ acknowledged
    OPEN ─▶ PARTIALLY_FILLED ─▶ FILLED
     │            │
     ├─▶ CANCEL_PENDING ─▶ CANCELLED (a fill can still arrive while pending)
     └─▶ EXPIRED (end of the session for a DAY order)

``UNKNOWN`` is the important one: when the gateway cannot tell whether the broker
took an order, it must ask the broker (by the order's idempotency key) before doing
anything else. Resending blind is how a strategy ends up with two positions.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, replace
from enum import Enum


class State(str, Enum):
    NEW = "NEW"
    RISK_REJECTED = "RISK_REJECTED"
    ACCEPTED = "ACCEPTED"
    SENT = "SENT"
    UNKNOWN = "UNKNOWN"
    OPEN = "OPEN"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCEL_PENDING = "CANCEL_PENDING"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    EXPIRED = "EXPIRED"


class Side(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"


TERMINAL = frozenset({State.RISK_REJECTED, State.FILLED, State.CANCELLED, State.REJECTED, State.EXPIRED})
WORKING = frozenset({State.ACCEPTED, State.SENT, State.UNKNOWN, State.OPEN, State.PARTIALLY_FILLED,
                     State.CANCEL_PENDING})

_FILLABLE = {State.PARTIALLY_FILLED, State.FILLED}

TRANSITIONS: dict[State, frozenset[State]] = {
    State.NEW: frozenset({State.RISK_REJECTED, State.ACCEPTED}),
    State.ACCEPTED: frozenset({State.SENT, State.CANCELLED}),
    State.SENT: frozenset({State.OPEN, State.REJECTED, State.UNKNOWN} | _FILLABLE),
    State.UNKNOWN: frozenset({State.OPEN, State.REJECTED, State.CANCELLED, State.EXPIRED} | _FILLABLE),
    State.OPEN: frozenset({State.CANCEL_PENDING, State.CANCELLED, State.EXPIRED} | _FILLABLE),
    State.PARTIALLY_FILLED: frozenset({State.CANCEL_PENDING, State.CANCELLED, State.EXPIRED} | _FILLABLE),
    State.CANCEL_PENDING: frozenset({State.CANCELLED, State.EXPIRED} | _FILLABLE),
    State.RISK_REJECTED: frozenset(),
    State.FILLED: frozenset(),
    State.CANCELLED: frozenset(),
    State.REJECTED: frozenset(),
    State.EXPIRED: frozenset(),
}


class InvalidTransition(Exception):
    """An order was asked to move along an arrow that does not exist."""


class InvalidOrder(ValueError):
    """A request that is not an order at all (missing symbol, zero quantity, a limit with no price)."""


@dataclass(frozen=True)
class OrderRequest:
    """What a strategy sends. ``client_order_id`` is the idempotency key: the same key
    sent twice is the same order, whatever happened in between."""

    account: str
    strategy_id: str
    client_order_id: str
    symbol: str
    side: Side
    quantity: int                    # units (lots x lot size), as the broker counts them
    order_type: OrderType = OrderType.MARKET
    limit_price: float | None = None
    reduce_only: bool = False        # an exit: may only shrink the position, never open or flip it

    def validate(self) -> None:
        for name in ("account", "strategy_id", "client_order_id", "symbol"):
            if not str(getattr(self, name) or "").strip():
                raise InvalidOrder(f"{name} is required")
        if len(self.client_order_id) > 64:
            raise InvalidOrder("client_order_id is longer than 64 characters")
        if not isinstance(self.quantity, int) or isinstance(self.quantity, bool) or self.quantity <= 0:
            raise InvalidOrder("quantity must be a positive whole number")
        try:
            Side(self.side)
            kind = OrderType(self.order_type)
        except ValueError as exc:
            raise InvalidOrder("side must be BUY or SELL and order_type MARKET or LIMIT") from exc
        if kind is OrderType.LIMIT:
            if self.limit_price is None or not float(self.limit_price) > 0:
                raise InvalidOrder("a limit order needs a positive limit price")
        elif self.limit_price is not None:
            raise InvalidOrder("a market order takes no limit price")

    def fingerprint(self) -> str:
        """A hash of everything that makes the order what it is. Two requests with the same
        key and different fingerprints are a client bug, and the gateway refuses the second."""
        body = asdict(self)
        body["side"] = Side(self.side).value
        body["order_type"] = OrderType(self.order_type).value
        body["limit_price"] = None if self.limit_price is None else round(float(self.limit_price), 4)
        raw = json.dumps(body, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True)
class Order:
    order_id: str
    account: str
    strategy_id: str
    client_order_id: str
    symbol: str
    side: Side
    quantity: int
    order_type: OrderType
    limit_price: float | None
    reduce_only: bool
    state: State
    created_ts: str
    updated_ts: str
    filled_qty: int = 0
    avg_fill_price: float | None = None
    broker_order_id: str | None = None
    reason: str | None = None        # why it was rejected, cancelled or expired
    version: int = 1                 # bumped on every change; the store refuses a stale write

    @classmethod
    def from_request(cls, order_id: str, req: OrderRequest, ts: str) -> "Order":
        return cls(order_id=order_id, account=req.account, strategy_id=req.strategy_id,
                   client_order_id=req.client_order_id, symbol=req.symbol.upper(), side=Side(req.side),
                   quantity=req.quantity, order_type=OrderType(req.order_type),
                   limit_price=None if req.limit_price is None else float(req.limit_price),
                   reduce_only=bool(req.reduce_only), state=State.NEW, created_ts=ts, updated_ts=ts)

    @property
    def remaining(self) -> int:
        return self.quantity - self.filled_qty

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL

    @property
    def signed_quantity(self) -> int:
        return self.quantity if self.side is Side.BUY else -self.quantity


def transition(order: Order, to: State, ts: str, **changes) -> Order:
    """The order in state ``to``, or InvalidTransition. Fills go through :func:`apply_fill`."""
    to = State(to)
    if to not in TRANSITIONS[order.state]:
        raise InvalidTransition(f"{order.order_id}: {order.state.value} -> {to.value} is not allowed")
    if to in _FILLABLE:
        raise InvalidTransition("fills change state through apply_fill, which also records quantity and price")
    return replace(order, state=to, updated_ts=ts, version=order.version + 1, **changes)


def apply_fill(order: Order, qty: int, price: float, ts: str) -> Order:
    """The order after a fill of ``qty`` at ``price``: PARTIALLY_FILLED or FILLED, average price kept."""
    if not isinstance(qty, int) or qty <= 0:
        raise InvalidTransition("a fill needs a positive whole quantity")
    if not price > 0:
        raise InvalidTransition("a fill needs a positive price")
    if qty > order.remaining:
        raise InvalidTransition(f"{order.order_id}: fill of {qty} exceeds the {order.remaining} remaining")
    filled = order.filled_qty + qty
    to = State.FILLED if filled == order.quantity else State.PARTIALLY_FILLED
    if to not in TRANSITIONS[order.state]:
        raise InvalidTransition(f"{order.order_id}: a fill is not allowed in {order.state.value}")
    prev = (order.avg_fill_price or 0.0) * order.filled_qty
    avg = round((prev + price * qty) / filled, 6)
    return replace(order, state=to, filled_qty=filled, avg_fill_price=avg, updated_ts=ts,
                   version=order.version + 1)
