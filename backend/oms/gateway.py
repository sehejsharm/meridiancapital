"""The gateway: the one door an order would go through between a strategy and a broker.

``submit`` stores the request under its idempotency key, runs the pre-trade risk
checks, and only then hands the order to the broker. Broker events (fills,
cancels, expiries) come back through ``on_clock`` and are applied through the state
machine and the store, each fill exactly once.

Kill switch interplay (ADR 0001):

* **halt** — entries refused, exits accepted, working orders left alone;
* **kill** — every strategy order refused, every working order cancelled and, by
  default, every open position closed by the gateway's own reduce-only market orders;
  it stays on until two different people reset it (maker-checker);
* **daily loss lock** — set the first time the day's P&L (realised + marked at the last
  recorded price) reaches the limit; entries refused and working entries cancelled,
  exits accepted; reset by two different people;
* an optional ``upstream`` callable reports the control plane's own switches
  (``{"halted": bool, "killed": bool}``); either side being on is enough. In this
  prototype it is a test double: nothing reads the live control plane.

Paper only: the gateway takes the broker it is given, and the only broker in this
package is :class:`oms.paper.PaperBroker`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from oms.model import WORKING, Order, OrderRequest, OrderType, Side, State, apply_fill, transition
from oms.paper import BrokerEvent, BrokerTimeout
from oms.recorded import RecordedMinutes
from oms.risk import RiskContext, RiskDecision, RiskEngine
from oms.store import OrderStore

KILLED, HALTED, LOSS_LOCK = "killed", "halted", "loss_lock"


def iso(ts) -> str:
    """Timestamps are naive IST 'YYYY-MM-DDTHH:MM:SS' strings, so they sort as text."""
    if isinstance(ts, datetime):
        return ts.replace(microsecond=0).isoformat()
    return datetime.fromisoformat(str(ts)[:19]).isoformat()


@dataclass(frozen=True)
class SubmitResult:
    order: Order
    created: bool                     # False: the key was seen before; nothing new happened
    decision: RiskDecision | None = None


class ApprovalRequired(Exception):
    """A reset needs a second, different person (maker-checker)."""


class Gateway:
    def __init__(self, store: OrderStore, risk: RiskEngine, broker, market: RecordedMinutes,
                 upstream: Callable[[], dict] | None = None):
        self.store = store
        self.risk = risk
        self.broker = broker
        self.market = market
        self.upstream = upstream

    # ── switches ──────────────────────────────────────────────────────────────
    def _flag(self, key: str) -> dict | None:
        v = self.store.state_get(key)
        return v if isinstance(v, dict) and v.get("on") else None

    def switches(self) -> dict:
        up = (self.upstream() if self.upstream else None) or {}
        return {"halted": bool(self._flag(HALTED)) or bool(up.get("halted")),
                "killed": bool(self._flag(KILLED)) or bool(up.get("killed")),
                "loss_locked": bool(self._flag(LOSS_LOCK))}

    def halt(self, now, actor: str, reason: str = "") -> None:
        self.store.state_set(HALTED, {"on": True, "by": actor, "reason": reason}, iso(now))

    def resume(self, now, actor: str) -> None:
        self.store.state_set(HALTED, {"on": False, "by": actor}, iso(now))

    def kill(self, now, actor: str, reason: str, flatten: bool = True) -> list[Order]:
        """Refuse everything from strategies, cancel every working order, and (by default)
        close every open position. Returns the gateway's own closing orders."""
        now = iso(now)
        self.store.state_set(KILLED, {"on": True, "by": actor, "reason": reason}, now)
        for o in self.store.orders(states=WORKING):
            self.cancel(o.order_id, now, reason=f"kill switch: {reason}")
        if not flatten:
            return []
        out = []
        for account, books in self._books_by_account(now).items():
            for symbol, b in sorted(books.items()):
                if b["qty"] == 0:
                    continue
                # In chunks no larger than one order may be, so the risk check passes them.
                chunk = self.risk.config.max_lots_per_order * self.risk.config.lot_size
                left, n = abs(b["qty"]), 0
                while left > 0:
                    qty, n = min(left, chunk), n + 1
                    req = OrderRequest(account=account, strategy_id="gateway-kill",
                                       client_order_id=f"KILL-{symbol}-{now}-{n}", symbol=symbol,
                                       side=Side.SELL if b["qty"] > 0 else Side.BUY, quantity=qty,
                                       reduce_only=True)
                    out.append(self._submit(req, now, internal=True).order)
                    left -= qty
        return out

    def _reset(self, key: str, now, maker: str, checker: str) -> None:
        flag = self._flag(key)
        if not flag:
            return
        if not maker or not checker or maker == checker:
            raise ApprovalRequired(f"resetting {key} needs two different people (maker {maker!r}, checker {checker!r})")
        self.store.state_set(key, {"on": False, "by": maker, "approved_by": checker, "was": flag}, iso(now))

    def reset_kill(self, now, maker: str, checker: str) -> None:
        self._reset(KILLED, now, maker, checker)

    def reset_loss_lock(self, now, maker: str, checker: str) -> None:
        self._reset(LOSS_LOCK, now, maker, checker)

    # ── orders ────────────────────────────────────────────────────────────────
    def submit(self, req: OrderRequest, now) -> SubmitResult:
        return self._submit(req, iso(now), internal=False)

    def _submit(self, req: OrderRequest, now: str, internal: bool) -> SubmitResult:
        order, created = self.store.insert_new(req, now)
        if not created:
            return SubmitResult(order, False)
        decision = self.risk.check(req, self.context(req, now, internal=internal))
        if decision.lock_now:
            self._lock_loss(now, "pre-trade check")
        if not decision.ok:
            done = self.store.save(order, transition(order, State.RISK_REJECTED, now, reason=decision.text()),
                                   {"risk": list(decision.codes)})
            return SubmitResult(done, True, decision)
        accepted = self.store.save(order, transition(order, State.ACCEPTED, now), {"risk": "passed"})
        return SubmitResult(self._send(accepted, now), True, decision)

    def _send(self, order: Order, now: str) -> Order:
        sent = self.store.save(order, transition(order, State.SENT, now), {"broker": getattr(self.broker, "name", "")})
        try:
            ack = self.broker.submit(sent, now)
        except BrokerTimeout as exc:
            return self.store.save(sent, transition(sent, State.UNKNOWN, now, reason=str(exc)),
                                   {"broker": "no reply; reconcile before anything else"})
        if not ack.accepted:
            return self.store.save(sent, transition(sent, State.REJECTED, now, reason=ack.reason),
                                   {"broker": "refused"})
        return self.store.save(sent, transition(sent, State.OPEN, now, broker_order_id=ack.broker_order_id),
                               {"broker_order_id": ack.broker_order_id})

    def cancel(self, order_id: str, now, reason: str = "cancelled") -> Order | None:
        now = iso(now)
        o = self.store.get(order_id)
        if o is None or o.terminal:
            return o
        if o.state is State.ACCEPTED:
            return self.store.save(o, transition(o, State.CANCELLED, now, reason=reason))
        if o.state is State.UNKNOWN:
            o = self.reconcile_one(o, now)
            if o.terminal:
                return o
        if o.state in (State.OPEN, State.PARTIALLY_FILLED) and o.broker_order_id:
            pending = self.store.save(o, transition(o, State.CANCEL_PENDING, now, reason=reason))
            ev = self.broker.cancel(o.broker_order_id, now)
            if ev is not None:
                return self.store.save(pending, transition(pending, State.CANCELLED, ev.ts, reason=reason))
            return pending
        return o

    def reconcile(self, now) -> list[Order]:
        """Settle every UNKNOWN order by asking the broker, never by resending."""
        return [self.reconcile_one(o, iso(now)) for o in self.store.orders(states={State.UNKNOWN})]

    def reconcile_one(self, o: Order, now: str) -> Order:
        seen = self.broker.lookup(o.order_id)
        if seen is None:
            return self.store.save(o, transition(o, State.REJECTED, now,
                                                 reason="the broker never received it (reconciled); safe to resend"
                                                        " under a new key"))
        to = {"CANCELLED": State.CANCELLED, "EXPIRED": State.EXPIRED}.get(seen.get("status"), State.OPEN)
        return self.store.save(o, transition(o, to, now, broker_order_id=seen["broker_order_id"]),
                               {"reconciled": seen})

    def on_clock(self, now) -> list[BrokerEvent]:
        """Apply what the broker did up to ``now``, then check the daily loss limit."""
        now = iso(now)
        events = self.broker.advance(now)
        for ev in events:
            self._apply(ev)
        if not self._flag(LOSS_LOCK) and self.risk.loss_breached(self.day_pnl(now)):
            self._lock_loss(now, "marked P&L")
        return events

    def end_session(self, now) -> list[BrokerEvent]:
        now = iso(now)
        events = self.on_clock(now) + self.broker.end_session(now)
        for ev in events:
            if ev.kind == "expired":
                self._apply(ev)
        return events

    def _apply(self, ev: BrokerEvent) -> None:
        o = self.store.get(ev.order_id)
        if o is None:
            return
        if ev.kind == "fill":
            if self.store.has_fill(ev.fill_id):
                return                    # a repeated message: already applied
            self.store.save_fill(o, apply_fill(o, ev.qty, float(ev.price), ev.ts), ev.fill_id, ev.qty,
                                 float(ev.price), ev.ts)
        elif ev.kind == "expired" and not o.terminal:
            self.store.save(o, transition(o, State.EXPIRED, ev.ts, reason=ev.reason))
        elif ev.kind == "cancelled" and not o.terminal:
            self.store.save(o, transition(o, State.CANCELLED, ev.ts, reason=ev.reason))

    def _lock_loss(self, now: str, why: str) -> None:
        if self._flag(LOSS_LOCK):
            return
        self.store.state_set(LOSS_LOCK, {"on": True, "why": why, "day_pnl": round(self.day_pnl(now), 2)}, now)
        for o in self.store.orders(states=WORKING):
            if not o.reduce_only:
                self.cancel(o.order_id, now, reason="daily loss lock")

    # ── books ─────────────────────────────────────────────────────────────────
    def context(self, req: OrderRequest, now: str, internal: bool = False) -> RiskContext:
        sw = self.switches()
        books = self._books_by_account(now).get(req.account, {})
        pos = books.get(req.symbol.upper(), {}).get("qty", 0)
        working = working_reduce = 0
        for o in self.store.orders(account=req.account, states=WORKING):
            if o.symbol != req.symbol.upper():
                continue
            rest = o.remaining if o.side is Side.BUY else -o.remaining
            working += rest
            if o.reduce_only:
                working_reduce += rest
        since = iso(datetime.fromisoformat(now) - timedelta(seconds=60))
        ref = self.market.last_known(req.symbol, now)
        return RiskContext(
            position=pos, working=working, working_reduce=working_reduce,
            sent_last_minute=self.store.orders_sent_since(req.account, since),
            reference_price=ref[0] if ref else None, reference_age_sec=ref[1] if ref else None,
            day_pnl=self.day_pnl(now, account=req.account),
            halted=sw["halted"] and not internal, killed=sw["killed"] and not internal,
            loss_locked=sw["loss_locked"] and not internal)

    def _books_by_account(self, now: str) -> dict[str, dict[str, dict]]:
        """Per account and symbol: signed quantity, average cost, realised P&L, from today's fills."""
        day = now[:10]
        out: dict[str, dict[str, dict]] = {}
        for f in self.store.fills():
            if str(f["ts"])[:10] != day:
                continue
            b = out.setdefault(f["account"], {}).setdefault(f["symbol"], {"qty": 0, "avg": 0.0, "realised": 0.0})
            q = int(f["quantity"]) * (1 if f["side"] == "BUY" else -1)
            px = float(f["price"])
            if b["qty"] == 0 or (b["qty"] > 0) == (q > 0):
                total = b["qty"] + q
                b["avg"] = (b["avg"] * abs(b["qty"]) + px * abs(q)) / abs(total)
                b["qty"] = total
                continue
            closing = min(abs(q), abs(b["qty"]))
            sign = 1 if b["qty"] > 0 else -1
            b["realised"] += (px - b["avg"]) * closing * sign
            left = q + closing * sign            # what is left of this fill after closing
            b["qty"] += -closing * sign
            if left:
                b["qty"], b["avg"] = left, px
            elif b["qty"] == 0:
                b["avg"] = 0.0
        return out

    def positions(self, now, account: str | None = None) -> dict:
        books = self._books_by_account(iso(now))
        if account is not None:
            return {s: b["qty"] for s, b in books.get(account, {}).items()}
        return {a: {s: b["qty"] for s, b in bs.items()} for a, bs in books.items()}

    def day_pnl(self, now, account: str | None = None) -> float:
        """Realised + open positions marked at the newest recorded price known at ``now``."""
        now = iso(now)
        total = 0.0
        for acc, books in self._books_by_account(now).items():
            if account is not None and acc != account:
                continue
            for symbol, b in books.items():
                total += b["realised"]
                if b["qty"]:
                    ref = self.market.last_known(symbol, now)
                    if ref:
                        total += (ref[0] - b["avg"]) * b["qty"]
        return round(total, 6)


__all__ = ["Gateway", "SubmitResult", "ApprovalRequired", "iso", "OrderType"]
