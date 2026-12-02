"""The pre-trade risk engine: every order is checked before it can reach a broker.

The engine is a pure function of a :class:`RiskConfig` (the limits), a
:class:`RiskContext` (the account's state when the order arrives, built by the
gateway from its own store) and the order. It decides nothing else and talks to
nothing, so every check can be tested on its own.

``RiskConfig`` has **no default values on purpose**: nobody may run the gateway on
limits they did not write down, and no production parameter is copied here. Tests
use clearly made-up numbers.

Checks, in order (an order collects every reason that applies):

=====================  =====================================================  ==============
code                   rule                                                   exits (reduce-only)
=====================  =====================================================  ==============
KILL_SWITCH            the kill switch is on: nothing from a strategy          refused too
HALTED                 entries halted (the desk's "halt new entries")          allowed
DAILY_LOSS_LOCK        the day's P&L reached the loss limit; locked till reset allowed
REDUCE_ONLY            an exit that would open or flip a position              n/a
LOT_MULTIPLE           quantity is not whole lots                              checked
MAX_LOTS               more lots in one order than allowed                     checked
MAX_POSITION           the position after this and all working orders          not checked
                       would exceed the limit
ORDER_RATE             too many orders in the last 60 seconds                  not counted
NO_REFERENCE_PRICE     no recorded price fresh enough to judge the order       allowed
PRICE_BAND             a limit price too far from the reference price          checked
=====================  =====================================================  ==============

Exits stay possible under a halt and a loss lock on purpose: a lock that also
blocked the exit would trap the losing position it exists to limit. Reduce-only
orders cannot add exposure (``REDUCE_ONLY`` counts working exits too), which is why
they are not rate-limited.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from oms.model import OrderRequest, OrderType, Side


@dataclass(frozen=True)
class RiskConfig:
    lot_size: int                    # units in one lot of the instrument
    max_lots_per_order: int
    max_position_lots: int           # absolute, per symbol, including working orders
    max_orders_per_minute: int
    price_band_pct: float            # a limit must be within this % of the reference price
    max_reference_age_sec: float     # a reference price older than this is no reference
    daily_loss_limit: float          # a positive amount; the day's P&L at or below -limit locks entries

    def __post_init__(self) -> None:
        for name in ("lot_size", "max_lots_per_order", "max_position_lots", "max_orders_per_minute"):
            v = getattr(self, name)
            if not isinstance(v, int) or isinstance(v, bool) or v <= 0:
                raise ValueError(f"RiskConfig.{name} must be a positive whole number")
        for name in ("price_band_pct", "max_reference_age_sec", "daily_loss_limit"):
            if not float(getattr(self, name)) > 0:
                raise ValueError(f"RiskConfig.{name} must be positive")


@dataclass(frozen=True)
class RiskContext:
    position: int = 0                # signed units held in the symbol now
    working: int = 0                 # signed units of the symbol's working orders, not yet filled
    working_reduce: int = 0          # signed units of working reduce-only orders in the symbol
    sent_last_minute: int = 0        # orders that passed risk in the last 60 s (this account)
    reference_price: float | None = None
    reference_age_sec: float | None = None
    day_pnl: float = 0.0             # realised + marked, this session
    halted: bool = False
    killed: bool = False
    loss_locked: bool = False


@dataclass(frozen=True)
class RiskReason:
    code: str
    message: str


@dataclass(frozen=True)
class RiskDecision:
    ok: bool
    reasons: tuple[RiskReason, ...] = field(default_factory=tuple)
    lock_now: bool = False           # the gateway must persist the daily loss lock

    @property
    def codes(self) -> tuple[str, ...]:
        return tuple(r.code for r in self.reasons)

    def text(self) -> str:
        return "; ".join(f"{r.code}: {r.message}" for r in self.reasons)


class RiskEngine:
    def __init__(self, config: RiskConfig):
        if not isinstance(config, RiskConfig):
            raise TypeError("RiskEngine needs an explicit RiskConfig")
        self.config = config

    def loss_breached(self, day_pnl: float) -> bool:
        return day_pnl <= -float(self.config.daily_loss_limit)

    def check(self, req: OrderRequest, ctx: RiskContext) -> RiskDecision:
        cfg = self.config
        out: list[RiskReason] = []
        signed = req.quantity if Side(req.side) is Side.BUY else -req.quantity
        exit_ = bool(req.reduce_only)
        lock_now = (not ctx.loss_locked) and self.loss_breached(ctx.day_pnl)
        locked = ctx.loss_locked or lock_now

        if ctx.killed:
            out.append(RiskReason("KILL_SWITCH", "the kill switch is on; the gateway accepts no strategy orders"))
        if ctx.halted and not exit_:
            out.append(RiskReason("HALTED", "new entries are halted; only exits are accepted"))
        if locked and not exit_:
            out.append(RiskReason("DAILY_LOSS_LOCK",
                                  f"the day's P&L {ctx.day_pnl:.2f} reached the loss limit "
                                  f"-{cfg.daily_loss_limit:.2f}; only exits until the lock is reset"))

        if exit_:
            # What the position will be once every working exit and this one fill.
            after = ctx.position + ctx.working_reduce + signed
            if ctx.position == 0 or (ctx.position > 0 and (signed > 0 or after < 0)) \
                    or (ctx.position < 0 and (signed < 0 or after > 0)):
                out.append(RiskReason("REDUCE_ONLY",
                                      f"an exit of {signed:+d} against a position of {ctx.position:+d} "
                                      f"(working exits {ctx.working_reduce:+d}) would open or flip it"))

        if req.quantity % cfg.lot_size:
            out.append(RiskReason("LOT_MULTIPLE", f"{req.quantity} is not a whole number of {cfg.lot_size}-unit lots"))
        lots = req.quantity / cfg.lot_size
        if lots > cfg.max_lots_per_order:
            out.append(RiskReason("MAX_LOTS", f"{lots:g} lots in one order; the limit is {cfg.max_lots_per_order}"))

        if not exit_:
            projected = ctx.position + ctx.working + signed
            cap = cfg.max_position_lots * cfg.lot_size
            if abs(projected) > cap:
                out.append(RiskReason("MAX_POSITION",
                                      f"position with working orders would be {projected:+d} units; "
                                      f"the limit is {cap} ({cfg.max_position_lots} lots)"))
            if ctx.sent_last_minute >= cfg.max_orders_per_minute:
                out.append(RiskReason("ORDER_RATE",
                                      f"{ctx.sent_last_minute} orders in the last minute; "
                                      f"the limit is {cfg.max_orders_per_minute}"))

        fresh = (ctx.reference_price is not None and ctx.reference_price > 0
                 and ctx.reference_age_sec is not None and ctx.reference_age_sec <= cfg.max_reference_age_sec)
        if not fresh and not exit_:
            out.append(RiskReason("NO_REFERENCE_PRICE",
                                  "no recorded price fresh enough to judge the order "
                                  f"(at most {cfg.max_reference_age_sec:g} s old)"))
        if fresh and OrderType(req.order_type) is OrderType.LIMIT and req.limit_price is not None:
            ref = float(ctx.reference_price)
            dev = abs(float(req.limit_price) - ref) / ref * 100.0
            if dev > cfg.price_band_pct:
                out.append(RiskReason("PRICE_BAND",
                                      f"limit {float(req.limit_price):.2f} is {dev:.2f}% from the reference "
                                      f"{ref:.2f}; the band is {cfg.price_band_pct:g}%"))

        return RiskDecision(ok=not out, reasons=tuple(out), lock_now=lock_now)
