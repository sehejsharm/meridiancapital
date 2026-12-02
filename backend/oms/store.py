"""The order store: one SQLite file of its own, every table prefixed ``oms_``.

* **Idempotent intake.** ``(account, client_order_id)`` is unique. The same request
  sent again returns the order already stored; the same key with a different
  request is refused (:class:`IdempotencyConflict`), because that is a client bug
  that would otherwise trade the wrong thing.
* **Idempotent fills.** A fill is stored once per ``fill_id``; a broker that repeats
  a fill message cannot double a position.
* **No lost updates.** Every order row carries a version; a write against an old
  version is refused (:class:`StaleWrite`) instead of overwriting a newer state.
* **An audit trail.** Every change appends a row to ``oms_order_events``; nothing is
  updated in place there or deleted.

It refuses to open the control plane's own database (a file with ``algo_versions``
in it): this store is never the VM's record of real trading.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from oms.model import Order, OrderRequest, OrderType, Side, State

_SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS oms_orders (
    order_id         TEXT PRIMARY KEY,
    account          TEXT NOT NULL,
    strategy_id      TEXT NOT NULL,
    client_order_id  TEXT NOT NULL,
    fingerprint      TEXT NOT NULL,
    symbol           TEXT NOT NULL,
    side             TEXT NOT NULL,
    quantity         INTEGER NOT NULL,
    order_type       TEXT NOT NULL,
    limit_price      REAL,
    reduce_only      INTEGER NOT NULL DEFAULT 0,
    state            TEXT NOT NULL,
    filled_qty       INTEGER NOT NULL DEFAULT 0,
    avg_fill_price   REAL,
    broker_order_id  TEXT,
    reason           TEXT,
    created_ts       TEXT NOT NULL,
    updated_ts       TEXT NOT NULL,
    version          INTEGER NOT NULL DEFAULT 1,
    UNIQUE (account, client_order_id)
);
CREATE INDEX IF NOT EXISTS idx_oms_orders_state ON oms_orders(account, state);
CREATE INDEX IF NOT EXISTS idx_oms_orders_created ON oms_orders(account, created_ts);
CREATE UNIQUE INDEX IF NOT EXISTS idx_oms_orders_broker ON oms_orders(broker_order_id)
    WHERE broker_order_id IS NOT NULL;
CREATE TABLE IF NOT EXISTS oms_order_events (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id  TEXT NOT NULL,
    ts        TEXT NOT NULL,
    from_state TEXT,
    to_state  TEXT NOT NULL,
    detail    TEXT
);
CREATE INDEX IF NOT EXISTS idx_oms_events_order ON oms_order_events(order_id, id);
CREATE TABLE IF NOT EXISTS oms_fills (
    fill_id   TEXT PRIMARY KEY,
    order_id  TEXT NOT NULL,
    account   TEXT NOT NULL,
    symbol    TEXT NOT NULL,
    side      TEXT NOT NULL,
    quantity  INTEGER NOT NULL,
    price     REAL NOT NULL,
    ts        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_oms_fills_account ON oms_fills(account, ts);
CREATE TABLE IF NOT EXISTS oms_state (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL,
    ts     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS oms_seq (
    name   TEXT PRIMARY KEY,
    value  INTEGER NOT NULL
);
"""


class IdempotencyConflict(Exception):
    """The same idempotency key arrived with a different order."""


class StaleWrite(Exception):
    """An order was written from an older copy than the one stored."""


class NotPaperStore(Exception):
    """The path is the control plane's own database; the OMS prototype never writes there."""


def _row_order(r: sqlite3.Row) -> Order:
    return Order(order_id=r["order_id"], account=r["account"], strategy_id=r["strategy_id"],
                 client_order_id=r["client_order_id"], symbol=r["symbol"], side=Side(r["side"]),
                 quantity=int(r["quantity"]), order_type=OrderType(r["order_type"]),
                 limit_price=r["limit_price"], reduce_only=bool(r["reduce_only"]), state=State(r["state"]),
                 created_ts=r["created_ts"], updated_ts=r["updated_ts"], filled_qty=int(r["filled_qty"]),
                 avg_fill_price=r["avg_fill_price"], broker_order_id=r["broker_order_id"], reason=r["reason"],
                 version=int(r["version"]))


class OrderStore:
    def __init__(self, path: Path | str):
        self.path = Path(path)
        if self.path.exists() and self.path.stat().st_size:
            with sqlite3.connect(f"file:{self.path}?mode=ro", uri=True) as probe:
                names = {r[0] for r in probe.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "algo_versions" in names or "engine_runs" in names:
                raise NotPaperStore(f"{self.path} is a control-plane database; give the OMS its own file")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        with self.conn() as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            yield c
        finally:
            c.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """One write transaction, taken before reading so two writers cannot interleave."""
        with self._lock, self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                yield c
            except BaseException:
                c.execute("ROLLBACK")
                raise
            c.execute("COMMIT")

    # ── intake ────────────────────────────────────────────────────────────────
    def insert_new(self, req: OrderRequest, ts: str) -> tuple[Order, bool]:
        """Store a new order, or return the one already stored under its key. ``(order, created)``."""
        req.validate()
        fp = req.fingerprint()
        with self.tx() as c:
            r = c.execute("SELECT * FROM oms_orders WHERE account = ? AND client_order_id = ?",
                          (req.account, req.client_order_id)).fetchone()
            if r is not None:
                if r["fingerprint"] != fp:
                    raise IdempotencyConflict(
                        f"client_order_id {req.client_order_id!r} was already used for a different order")
                return _row_order(r), False
            n = c.execute("INSERT INTO oms_seq(name, value) VALUES('order', 1) "
                          "ON CONFLICT(name) DO UPDATE SET value = value + 1 RETURNING value").fetchone()[0]
            order = Order.from_request(f"OMS-{int(n):08d}", req, ts)
            c.execute(
                "INSERT INTO oms_orders(order_id, account, strategy_id, client_order_id, fingerprint, symbol, side,"
                " quantity, order_type, limit_price, reduce_only, state, filled_qty, avg_fill_price,"
                " broker_order_id, reason, created_ts, updated_ts, version)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (order.order_id, order.account, order.strategy_id, order.client_order_id, fp, order.symbol,
                 order.side.value, order.quantity, order.order_type.value, order.limit_price,
                 int(order.reduce_only), order.state.value, 0, None, None, None, ts, ts, order.version))
            self._event(c, order.order_id, ts, None, order.state, {"request": req.client_order_id})
            return order, True

    # ── changes ───────────────────────────────────────────────────────────────
    def save(self, before: Order, after: Order, detail: dict | None = None) -> Order:
        """Write ``after`` over ``before``; refused if the stored row is no longer ``before``."""
        with self.tx() as c:
            self._update(c, before, after)
            self._event(c, after.order_id, after.updated_ts, before.state, after.state, detail)
        return after

    def save_fill(self, before: Order, after: Order, fill_id: str, qty: int, price: float, ts: str) -> bool:
        """Record a fill and the order it moved, together. False (and nothing written) if the
        fill was already recorded: a repeated broker message changes nothing."""
        with self.tx() as c:
            if c.execute("SELECT 1 FROM oms_fills WHERE fill_id = ?", (fill_id,)).fetchone():
                return False
            c.execute("INSERT INTO oms_fills(fill_id, order_id, account, symbol, side, quantity, price, ts)"
                      " VALUES(?,?,?,?,?,?,?,?)",
                      (fill_id, after.order_id, after.account, after.symbol, after.side.value, qty, price, ts))
            self._update(c, before, after)
            self._event(c, after.order_id, ts, before.state, after.state,
                        {"fill_id": fill_id, "qty": qty, "price": price})
        return True

    def _update(self, c: sqlite3.Connection, before: Order, after: Order) -> None:
        cur = c.execute(
            "UPDATE oms_orders SET state=?, filled_qty=?, avg_fill_price=?, broker_order_id=?, reason=?,"
            " updated_ts=?, version=? WHERE order_id=? AND version=?",
            (after.state.value, after.filled_qty, after.avg_fill_price, after.broker_order_id, after.reason,
             after.updated_ts, after.version, after.order_id, before.version))
        if cur.rowcount != 1:
            raise StaleWrite(f"{after.order_id}: stored version is not {before.version}")

    @staticmethod
    def _event(c, order_id: str, ts: str, frm: State | None, to: State, detail: dict | None) -> None:
        c.execute("INSERT INTO oms_order_events(order_id, ts, from_state, to_state, detail) VALUES(?,?,?,?,?)",
                  (order_id, ts, frm.value if frm else None, to.value,
                   json.dumps(detail, sort_keys=True) if detail else None))

    # ── reading ───────────────────────────────────────────────────────────────
    def get(self, order_id: str) -> Order | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM oms_orders WHERE order_id = ?", (order_id,)).fetchone()
        return _row_order(r) if r else None

    def by_client_id(self, account: str, client_order_id: str) -> Order | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM oms_orders WHERE account = ? AND client_order_id = ?",
                          (account, client_order_id)).fetchone()
        return _row_order(r) if r else None

    def by_broker_id(self, broker_order_id: str) -> Order | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM oms_orders WHERE broker_order_id = ?", (broker_order_id,)).fetchone()
        return _row_order(r) if r else None

    def orders(self, account: str | None = None, states: set[State] | frozenset[State] | None = None) -> list[Order]:
        q, args = "SELECT * FROM oms_orders WHERE 1=1", []
        if account is not None:
            q += " AND account = ?"
            args.append(account)
        if states:
            q += f" AND state IN ({','.join('?' * len(states))})"
            args.extend(s.value for s in states)
        with self.conn() as c:
            return [_row_order(r) for r in c.execute(q + " ORDER BY order_id", args)]

    def events(self, order_id: str) -> list[dict]:
        with self.conn() as c:
            return [dict(r) for r in c.execute(
                "SELECT ts, from_state, to_state, detail FROM oms_order_events WHERE order_id = ? ORDER BY id",
                (order_id,))]

    def fills(self, account: str | None = None) -> list[dict]:
        q, args = "SELECT * FROM oms_fills", []
        if account is not None:
            q, args = q + " WHERE account = ?", [account]
        with self.conn() as c:
            return [dict(r) for r in c.execute(q + " ORDER BY ts, fill_id", args)]

    def orders_sent_since(self, account: str, since_ts: str) -> int:
        """Orders that passed risk (were or will be sent) created at or after ``since_ts``.
        An order still NEW is being checked right now and does not count against itself."""
        with self.conn() as c:
            return int(c.execute(
                "SELECT COUNT(*) FROM oms_orders WHERE account = ? AND created_ts >= ? AND state NOT IN (?, ?)",
                (account, since_ts, State.RISK_REJECTED.value, State.NEW.value)).fetchone()[0])

    def has_fill(self, fill_id: str) -> bool:
        with self.conn() as c:
            return c.execute("SELECT 1 FROM oms_fills WHERE fill_id = ?", (fill_id,)).fetchone() is not None

    # ── gateway state (kill switch, halt, loss lock) ───────────────────────────
    def state_get(self, key: str, default=None):
        with self.conn() as c:
            r = c.execute("SELECT value FROM oms_state WHERE key = ?", (key,)).fetchone()
        return json.loads(r["value"]) if r else default

    def state_set(self, key: str, value, ts: str) -> None:
        with self.tx() as c:
            c.execute("INSERT INTO oms_state(key, value, ts) VALUES(?,?,?) "
                      "ON CONFLICT(key) DO UPDATE SET value=excluded.value, ts=excluded.ts",
                      (key, json.dumps(value, sort_keys=True), ts))
