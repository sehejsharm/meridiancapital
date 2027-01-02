"""SQLite persistence shared by the engine process and the API process.

SQLite in WAL mode is the message bus between the two processes: the engine is
the only writer of market/trade state, the API is the only writer of commands,
and both read freely. This keeps the engine alive and trading even when the API
is restarted, and survives a crash of either side without losing a trade record.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import sqlite3
import threading
import time
import weakref
from array import array
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable, Iterator

from engine.clock import now_ist
from shared import audit_chain, db_watch, event_types
from shared.redact import redact_extra, safe_redact

_SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;

CREATE TABLE IF NOT EXISTS kv (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    rev         INTEGER NOT NULL DEFAULT 1,
    updated_ts  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,
    level   TEXT NOT NULL,
    source  TEXT NOT NULL DEFAULT 'engine',
    message TEXT NOT NULL,
    extra   TEXT,
    algo_id TEXT NOT NULL DEFAULT 'gk50k'
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts);

CREATE TABLE IF NOT EXISTS trades (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    entry_ts    TEXT NOT NULL,
    exit_ts     TEXT,
    session_date TEXT NOT NULL,
    mode        TEXT NOT NULL,
    view        TEXT,
    side        TEXT,
    strike      INTEGER,
    expiry      TEXT,
    tsym        TEXT,
    lots        INTEGER,
    qty         INTEGER,
    entry_prem  REAL,
    exit_prem   REAL,
    spot_entry  REAL,
    spot_exit   REAL,
    peak_pct    REAL,
    gross       REAL,
    charges     REAL,
    net         REAL,
    reason      TEXT,
    hold_min    REAL,
    equity      REAL,
    pnl_source  TEXT,
    algo_id TEXT NOT NULL DEFAULT 'gk50k'
);
CREATE INDEX IF NOT EXISTS idx_trades_session ON trades(session_date);

CREATE TABLE IF NOT EXISTS equity_samples (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    ts              TEXT NOT NULL,
    session_date    TEXT NOT NULL,
    equity          REAL NOT NULL,
    realised_today  REAL,
    peak_equity     REAL,
    day_pl          REAL,
    algo_id TEXT NOT NULL DEFAULT 'gk50k'
);
CREATE INDEX IF NOT EXISTS idx_equity_ts ON equity_samples(ts);

CREATE TABLE IF NOT EXISTS commands (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    created_ts  TEXT NOT NULL,
    action      TEXT NOT NULL,
    payload     TEXT,
    issued_by   TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',
    claimed_ts  TEXT,
    done_ts     TEXT,
    result      TEXT,
    algo_id TEXT NOT NULL DEFAULT 'gk50k'
);
CREATE INDEX IF NOT EXISTS idx_commands_status ON commands(status);

CREATE TABLE IF NOT EXISTS engine_runs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    started_ts  TEXT NOT NULL,
    stopped_ts  TEXT,
    pid         INTEGER,
    mode        TEXT,
    trigger     TEXT,
    exit_code   INTEGER,
    reason      TEXT,
    algo_id TEXT NOT NULL DEFAULT 'gk50k',
    version_id  INTEGER
);

CREATE TABLE IF NOT EXISTS holidays (
    day     TEXT PRIMARY KEY,
    label   TEXT,
    source  TEXT NOT NULL DEFAULT 'operator'
);

CREATE TABLE IF NOT EXISTS algos (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    kind            TEXT NOT NULL DEFAULT 'uploaded',
    mode            TEXT NOT NULL DEFAULT 'paper',
    active_version  INTEGER,
    enabled         INTEGER NOT NULL DEFAULT 0,
    created_ts      TEXT NOT NULL,
    notes           TEXT,
    shadow_of       TEXT
);

CREATE TABLE IF NOT EXISTS algo_versions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    algo_id         TEXT NOT NULL,
    version         INTEGER NOT NULL,
    created_ts      TEXT NOT NULL,
    uploaded_by     TEXT,
    source          TEXT NOT NULL,
    sha256          TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending',
    gate_report     TEXT,
    paper_sessions  INTEGER NOT NULL DEFAULT 0,
    UNIQUE(algo_id, version)
);
CREATE INDEX IF NOT EXISTS idx_versions_algo ON algo_versions(algo_id);

CREATE TABLE IF NOT EXISTS passkeys (
    credential_id   TEXT PRIMARY KEY,
    public_key      TEXT NOT NULL,
    sign_count      INTEGER NOT NULL DEFAULT 0,
    label           TEXT NOT NULL DEFAULT '',
    transports      TEXT,
    created_ts      TEXT NOT NULL,
    last_used_ts    TEXT
);

-- The open position's premium as the program itself read it, every few seconds:
-- each live and paper trade's price path, for research and for the trade page.
CREATE TABLE IF NOT EXISTS position_ticks (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ts           TEXT NOT NULL,
    session_date TEXT NOT NULL,
    algo_id      TEXT NOT NULL,
    mode         TEXT,
    tsym         TEXT,
    side         TEXT,
    strike       INTEGER,
    expiry       TEXT,
    opened_ts    TEXT NOT NULL,
    entry        REAL,
    premium      REAL NOT NULL,
    peak_pct     REAL,
    stop_price   REAL,
    spot         REAL
);
CREATE INDEX IF NOT EXISTS idx_ticks_trade ON position_ticks(algo_id, opened_ts, id);
CREATE INDEX IF NOT EXISTS idx_ticks_day ON position_ticks(session_date, id);

-- The option chain once a minute (the last reading of each minute), for the option-flow view.
-- snap: {token: [ltp, day volume, open interest, strike, "CE"|"PE"]}. Kept for a few days only.
CREATE TABLE IF NOT EXISTS chain_minutes (
    day     TEXT NOT NULL,
    hhmm    TEXT NOT NULL,
    snap    TEXT NOT NULL,
    updated REAL NOT NULL,
    PRIMARY KEY (day, hhmm)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id      INTEGER PRIMARY KEY AUTOINCREMENT,
    ts      TEXT NOT NULL,
    actor   TEXT NOT NULL,
    action  TEXT NOT NULL,
    detail  TEXT,
    ip      TEXT
);

-- Devices an operator approved for sign-in, and those still waiting (app/devices.py).
-- A device is known only by the SHA-256 of the random secret in its httpOnly cookie.
-- Times are epoch milliseconds: session cut-offs are compared with token issue times.
CREATE TABLE IF NOT EXISTS devices (
    id               TEXT PRIMARY KEY,
    secret_hash      TEXT NOT NULL UNIQUE,
    label            TEXT NOT NULL DEFAULT '',
    status           TEXT NOT NULL,
    created_ms       INTEGER NOT NULL,
    first_ip         TEXT,
    last_ip          TEXT,
    last_seen_ms     INTEGER,
    approved_ms      INTEGER,
    approved_by      TEXT,
    approved_via     TEXT,
    code_hash        TEXT,
    code_expires_ms  INTEGER,
    code_attempts    INTEGER NOT NULL DEFAULT 0,
    pin_ok_ms        INTEGER,
    sessions_after_ms INTEGER NOT NULL DEFAULT 0
);
"""

# Everything written before multi-algo belongs to the built-in build.
DEFAULT_ALGO = "gk50k"
K_BUILTIN_RETIRED = "builtin:retired"
K_SEARCHES = "journal:searches"               # Database.keep_searches()
# Events that belong to the desk rather than to one algorithm: the API starting,
# the scheduler, an emergency stop. They used to default to the built-in's id,
# which filed every one of them in its journal.
SYSTEM_ALGO = "system"

_init_lock = threading.Lock()
_initialised: set[str] = set()


# How long a write waits for a database that another write is holding, before it fails. On the thread that
# answers every request (an event loop's) it is shorter: while it waits there, nothing at all is answered.
# A database held for a minute used to freeze the whole desk, the stops included (22 Dec 2026).
BUSY_MS = 30_000
LOOP_BUSY_MS = 3_000

# The write-ahead file (-wal) is reused from its start once everything in it is in the database, and stays as
# large as it once was. A long read while much is written makes it large: 113 MB in 25 minutes of heavy load
# (measured 22 Dec 2026), kept for good. It is cut back to this when it is next reused.
WAL_KEEP_BYTES = 32 * 1024 * 1024


class Damaged(sqlite3.OperationalError):
    """The database file itself is damaged: what it held there can be neither read nor written until a backup is
    put back (docs/RUNBOOK.md, section 5). A kind of OperationalError, so whatever goes on when the database cannot
    be written (a stop, a loop: app/late.py) goes on then too: SQLite's own error for it is none."""


# Told of it, with SQLite's words, on whatever thread met it (app/notify.py database_damaged).
on_damage: Callable[[str], Any] | None = None


def _check_damage(e: sqlite3.DatabaseError) -> None:
    """Raises Damaged in place of the plain error SQLite gives for a damaged file. Any other is its caller's."""
    if type(e) is sqlite3.DatabaseError and ("malformed" in str(e) or "not a database" in str(e)):
        if on_damage is not None:
            with contextlib.suppress(Exception):
                on_damage(str(e))
        raise Damaged(str(e)) from e


class _Connection(sqlite3.Connection):
    """A connection that remembers the cursors it hands out (weakly), so the pool below can close
    any a caller left open before the connection is used again. Every query goes through cursor():
    the C execute() would make its cursor without it."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.cursors: weakref.WeakSet[sqlite3.Cursor] = weakref.WeakSet()
        self.wait_ms = BUSY_MS
        self._sql: str | None = None                       # the statement being timed (shared/db_watch.py)
        self._since = 0.0

    def wait_at_most(self, ms: int) -> None:
        """How long a write on this connection waits for a database another write is holding."""
        if ms != self.wait_ms:
            self.execute(f"PRAGMA busy_timeout={ms}")
            self.wait_ms = ms

    def timed(self, sql: str | None) -> None:
        """The statement before this one is over; this one begins (None: the block is over)."""
        now = time.perf_counter()
        if self._sql is not None:
            db_watch.book(self._sql, now - self._since)
        self._sql, self._since = sql, now

    def cursor(self, factory: Any = sqlite3.Cursor) -> sqlite3.Cursor:  # type: ignore[override]
        cur = super().cursor(factory)
        self.cursors.add(cur)
        return cur

    def execute(self, sql: str, parameters: Any = (), /) -> sqlite3.Cursor:  # type: ignore[override]
        self.timed(sql)
        return self.cursor().execute(sql, parameters)

    def executemany(self, sql: str, parameters: Any, /) -> sqlite3.Cursor:  # type: ignore[override]
        self.timed(sql)
        return self.cursor().executemany(sql, parameters)

    def executescript(self, script: str, /) -> sqlite3.Cursor:  # type: ignore[override]
        if self.in_transaction:                 # Python would save the open block so far before running it
            raise sqlite3.ProgrammingError("a script cannot run inside a block that is saved as one")
        self.timed(script)
        return self.cursor().executescript(script)


def _connect(path: Path) -> _Connection:
    conn = sqlite3.connect(str(path), timeout=30.0, isolation_level=None, factory=_Connection)
    conn.row_factory = sqlite3.Row
    try:
        for setting in (f"busy_timeout={BUSY_MS}", "foreign_keys=ON", f"journal_size_limit={WAL_KEEP_BYTES}"):
            conn.cursor().execute(f"PRAGMA {setting}")     # through a cursor: no part of a request's statements
    except sqlite3.DatabaseError as e:
        conn.close()
        _check_damage(e)
        raise
    return conn


_FORKED_AWAY: list[sqlite3.Connection] = []


class _Slot:
    """One thread's reusable connection to one database. A plain object held in a thread-local, so a
    block that ends on another thread (a generator resumed elsewhere) still puts back the slot of the
    thread it began on."""

    __slots__ = ("conn", "in_use", "pid", "tx", "wait_ms")

    def __init__(self) -> None:
        self.conn: _Connection | None = None
        self.in_use = False
        self.tx: _Connection | None = None      # the connection of the tx() block this thread is in
        self.pid = 0
        self.wait_ms: int | None = None        # set inside brief()


def _settled(c: _Connection) -> bool:
    """Put a connection back as a fresh one would be: no statement still open (an open one keeps its
    read snapshot, so the next query would see the database as it was), no transaction. False when
    that cannot be done, and the connection is then closed instead of reused."""
    try:
        for cur in list(c.cursors):
            cur.close()
        return not c.in_transaction
    except Exception:
        return False


# Columns added after the first release. CREATE TABLE IF NOT EXISTS will not add
# a column to a table that already exists, so a database created before
# multi-algo needs them applied by hand. Existing rows take the DEFAULT, which
# attaches all prior history to the built-in build.
_ADDED_COLUMNS = (
    ("events", "algo_id", "TEXT NOT NULL DEFAULT 'gk50k'"),
    ("trades", "algo_id", "TEXT NOT NULL DEFAULT 'gk50k'"),
    ("equity_samples", "algo_id", "TEXT NOT NULL DEFAULT 'gk50k'"),
    ("commands", "algo_id", "TEXT NOT NULL DEFAULT 'gk50k'"),
    ("engine_runs", "algo_id", "TEXT NOT NULL DEFAULT 'gk50k'"),
    ("algos", "shadow_of", "TEXT"),
    ("holidays", "source", "TEXT NOT NULL DEFAULT 'operator'"),
    # The index at each sample, so a past session can be replayed against it.
    ("equity_samples", "spot", "REAL"),
    # Which uploaded version a run was: paper sessions are counted per version.
    ("engine_runs", "version_id", "INTEGER"),
    # Which algorithm an audited action was about (app/audit.py); NULL for desk-wide ones.
    ("audit_log", "algo_id", "TEXT"),
    # The journal's structured type (shared/event_types.py) and the key repeats are collapsed by.
    # NULL on rows from before; app/journal.py fills them in, a batch at a time.
    ("events", "type", "TEXT"),
    ("events", "fp", "TEXT"),
    # The audit log's hash chain (shared/audit_chain.py): NULL until sealed.
    ("audit_log", "prev_hash", "TEXT"),
    ("audit_log", "hash", "TEXT"),
    # A pending sign-in request: who typed the password, from which browser and where
    # (app/devices.py). Location only from the hosting platform's own headers.
    ("devices", "user_agent", "TEXT"),
    ("devices", "geo", "TEXT"),
    ("devices", "requested_by", "TEXT"),
    # Paper or real money, for each balance: on paper the balance has a trade in it that never happened
    # (fund/nav.py). NULL on rows from before that a real-money run wrote.
    ("equity_samples", "mode", "TEXT"),
    # What the trade open at that moment added to the balance: the partners' unrealised profit (fund/nav.py). NULL: flat.
    ("equity_samples", "unrealised", "REAL"),
)

# The balances stored before that column, by the run that wrote them. Only days with a paper run are looked at.
_PAPER_SAMPLES = """UPDATE equity_samples SET mode = 'paper'
    WHERE session_date IN (SELECT substr(started_ts, 1, 10) FROM engine_runs WHERE mode = 'paper')
      AND (SELECT r.mode FROM engine_runs r WHERE r.algo_id = equity_samples.algo_id AND r.started_ts <= equity_samples.ts
           ORDER BY r.id DESC LIMIT 1) = 'paper'"""


def _migrate(conn: sqlite3.Connection) -> None:
    for table, column, decl in _ADDED_COLUMNS:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
        if not cols:  # table absent entirely; the schema script owns it
            continue
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
            if (table, column) == ("equity_samples", "mode"):
                conn.execute(_PAPER_SAMPLES)
    for table in ("events", "trades", "equity_samples", "commands"):
        conn.execute(
            f"CREATE INDEX IF NOT EXISTS idx_{table}_algo ON {table}(algo_id)"
        )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_events_type ON events(type)")
    # Each session's first and last sample per algorithm (the opening and
    # closing balances the ledger reads) and a day's curve. Without these every
    # read scanned the whole table once per sample: two seconds a request with
    # three weeks of samples, growing every day, holding up every other request.
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_equity_algo_session ON equity_samples(algo_id, session_date, id)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_equity_session ON equity_samples(session_date, id)"
    )
    # The books and the ledger read real-money balances only (fund/nav.py). An algorithm that runs on paper has a
    # sample a minute that is not one: without this each read walked all of them to find that out.
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_equity_real ON equity_samples(algo_id, session_date, id) "
        "WHERE mode IS NOT 'paper'"
    )


# tick_trades' grouping, per database and limit, with the position_ticks id range it was computed at.
_TICK_TRADES: dict[tuple[str, int], tuple[tuple, list[dict]]] = {}


# Database.events() over a long period reads the journal's newest lines first (see there).
NEWEST_FIRST_MIN_DAYS = 7          # shorter periods: the ts index is already cheap (a day: under 1 ms)
NEWEST_FIRST_FACTOR = 10           # how many of the newest lines to look through, per line wanted
NEWEST_FIRST_MIN_ROWS = 5000
# ...and at most this many: a search that finds too few among them (a rare text, 20,000 lines wanted) has read
# them for nothing before the ts index answers (200,000 lines: 39 ms; 50,000: 10 ms; measured 20 Dec 2026).
NEWEST_FIRST_MAX_ROWS = 50000


# Database.events_containing() remembers this many matching lines at most (8 bytes each); past that the texts
# are not rare, and it searches as events() does from then on.
CONTAINING_MAX_IDS = 200_000

# Database.event_groups() over a long period does the same: a short one is cheap through the ts index (30 days
# of journal grouped: 77 ms a year in), a long one is not (a year: 970 ms).
GROUPS_NEWEST_FIRST_MIN_DAYS = 31
GROUPS_NEWEST_FIRST_FACTOR = 250      # lines looked through per group wanted: repeats collapse many into one
GROUPS_NEWEST_FIRST_MIN_ROWS = 20000
_KV_SET = """INSERT INTO kv(key, value, rev, updated_ts) VALUES(?,?,1,?)
             ON CONFLICT(key) DO UPDATE SET value=excluded.value, rev=kv.rev+1, updated_ts=excluded.updated_ts"""
_EVENT_INSERT = "INSERT INTO events(ts, level, source, message, extra, algo_id, type, fp) VALUES(?,?,?,?,?,?,?,?)"

# A journal group: one algorithm's IST day of lines with the same type and fingerprint (event_groups()).
_GROUP_KEY = "algo_id, substr(ts, 1, 10), COALESCE(type, ''), COALESCE(fp, 'id:' || id)"
_GROUP_COLUMNS = ("algo_id AS g_algo, substr(ts, 1, 10) AS g_day, COALESCE(type, '') AS g_type, "
                  "COALESCE(fp, 'id:' || id) AS g_fp")


def _span_days(date_from: str | None, date_to: str | None) -> int:
    """Calendar days from ``date_from`` to ``date_to`` inclusive (open ends: the journal's start, today)."""
    if not date_from:
        return 1_000_000
    try:
        lo = date.fromisoformat(date_from[:10])
        hi = date.fromisoformat(date_to[:10]) if date_to else now_ist().date()
    except ValueError:
        return 0
    return (hi - lo).days + 1


class Database:
    """Safe across threads and processes: each thread keeps its own connection (see conn())."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        # newest_event_containing(): how far each search has read, and what it found.
        self._newest: dict[tuple[str, str], tuple[int, int | None]] = {}
        self._newest_lock = threading.Lock()
        # events_containing(): how far each set of texts has been read, and the ids of the lines holding each
        # (None: too many to remember).
        self._containing: dict[tuple[str, ...], tuple[int, list[array] | None]] = {}
        self._containing_lock = threading.Lock()
        self._kept: dict | None = None               # what the process before this one had read: keep_searches()
        self.init()

    def _slot(self) -> _Slot:
        slot = getattr(self._local, "slot", None)
        if slot is None:
            slot = self._local.slot = _Slot()
        return slot

    def init(self) -> None:
        key = str(self.path.resolve())
        with _init_lock:
            if key in _initialised:
                return
            try:
                with contextlib.closing(_connect(self.path)) as conn, conn:
                    conn.executescript(_SCHEMA)
                    _migrate(conn)
                    # The audit log's chain: triggers, and sealing rows from before it (once; then a no-op).
                    audit_chain.ensure(conn)
                    audit_chain.backfill(conn)
            except sqlite3.DatabaseError as e:
                _check_damage(e)
                raise
            _initialised.add(key)

    @contextmanager
    def conn(self) -> Iterator[sqlite3.Connection]:
        """A connection for one block of work: the calling thread's own, reused from block to block.

        Every call used to open a connection and close it after. Opening is cheap, but the first query
        on a new connection reads the whole schema, and closing tears the connection down: together
        about 0.13 ms on every call against 0.002 ms for the query itself, and two thirds of the API's
        CPU under load (measured 20 Dec 2026). A reused connection behaves as a fresh one would: a
        block that raised, or left a transaction or a statement open, has its connection closed
        (rolling back, as a close always did) or its cursors closed, and the next block starts clean.
        A block opened inside another on the same thread gets a connection of its own, as before; inside
        a tx() block it is part of that one."""
        slot = self._slot()
        if slot.tx is not None:
            if not slot.tx.in_transaction:      # SQLite gave the whole block up when one of its writes failed
                raise sqlite3.OperationalError("the save this belongs to has failed")
            yield slot.tx
            return
        wait_ms = slot.wait_ms
        if wait_ms is None:
            wait_ms = BUSY_MS if asyncio._get_running_loop() is None else LOOP_BUSY_MS
        if slot.in_use:
            c = _connect(self.path)
            try:
                c.wait_at_most(wait_ms)
                yield c
            except sqlite3.DatabaseError as e:
                _check_damage(e)
                raise
            finally:
                c.timed(None)
                c.close()
            return
        c = slot.conn
        if c is None or slot.pid != os.getpid():
            if c is not None:
                # Made before this process was forked from its parent: never used or closed here.
                _FORKED_AWAY.append(c)
            c = slot.conn = _connect(self.path)
            slot.pid = os.getpid()
        slot.in_use = True
        ok = False
        try:
            c.wait_at_most(wait_ms)
            yield c
            ok = True
        except sqlite3.DatabaseError as e:
            _check_damage(e)
            raise
        finally:
            c.timed(None)
            slot.in_use = False
            if not (ok and _settled(c)):
                slot.conn = None
                with contextlib.suppress(Exception):
                    c.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        """conn() for writes that belong together: all of them, or none when the block raises or the process dies.

        In conn() every statement is saved by itself. A fund whose second write failed was left without its fee
        terms, and charged the usual ones. Whatever the block calls on this thread (conn(), another tx(),
        audit()) is part of the same save and sees what the block has written. Keep it short, since other
        writers wait for it, and never ``await`` inside: another request's work would join it
        (tests/test_all_or_nothing.py checks)."""
        slot = self._slot()
        if slot.tx is not None:
            with self.conn() as c:
                yield c
            return
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            slot.tx = c  # type: ignore[assignment]
            try:
                yield c
            finally:
                slot.tx = None
            c.execute("COMMIT")

    @contextmanager
    def brief(self, seconds: float) -> Iterator[None]:
        """Inside the block, what this thread writes waits ``seconds`` at most for a database that another
        write is holding, not BUSY_MS, and then fails. For what must not be held up by its own record."""
        slot = self._slot()
        before, slot.wait_ms = slot.wait_ms, max(0, int(seconds * 1000))
        try:
            yield
        finally:
            slot.wait_ms = before

    # ── key/value (engine snapshot + operator settings) ──────────────────────
    def kv_set(self, key: str, value: Any, *, wait_for_disk: bool = True) -> int:
        """Store a value; returns its revision.

        ``wait_for_disk`` False is for a value that is replaced every few seconds anyway (a running program's
        live figures, the feed's status), never for a record. Every reader sees it at once, but the save does
        not wait for the disk to confirm it, which is most of what a live figure waits for on a slow disk. A
        power cut or a crash of the machine in the next seconds can lose it, and then the value before it is
        what is read; the rest of the database is not at risk (SQLite's NORMAL mode, for this one save), and
        the next ordinary save puts it on the disk along with its own."""
        payload = json.dumps(value, default=str)
        with self.conn() as c:
            if not wait_for_disk:
                usual = c.execute("PRAGMA synchronous").fetchone()[0]
                c.execute("PRAGMA synchronous=NORMAL")
            c.execute(_KV_SET, (key, payload, now_ist().isoformat(timespec="seconds")))
            if not wait_for_disk:                 # had the save failed, conn() would close this connection
                c.execute(f"PRAGMA synchronous={int(usual)}")
            row = c.execute("SELECT rev FROM kv WHERE key=?", (key,)).fetchone()
        return int(row["rev"]) if row else 1

    def kv_get(self, key: str, default: Any = None) -> Any:
        with self.conn() as c:
            row = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
        if not row:
            return default
        try:
            return json.loads(row["value"])
        except json.JSONDecodeError:
            return default

    def kv_rev(self, key: str) -> int:
        with self.conn() as c:
            row = c.execute("SELECT rev FROM kv WHERE key=?", (key,)).fetchone()
        return int(row["rev"]) if row else 0

    # ── events ───────────────────────────────────────────────────────────────
    def add_event(
        self,
        level: str,
        message: str,
        extra: dict | None = None,
        source: str = "engine",
        algo_id: str = SYSTEM_ALGO,
        type: str | None = None,  # noqa: A002 (the journal's column name)
    ) -> int:
        """File one journal line.

        The writer is where secrets stop: the message and ``extra`` are redacted before they are stored
        (shared/redact.py), so a credential or an address a program printed never reaches the table, the
        live tape or the archive. The line's structured type is inferred when the caller gives none
        (shared/event_types.py). Neither step can stop the line being written."""
        values = self._event_values(level, message, extra, source, algo_id, type)
        with self.conn() as c:
            cur = c.execute(_EVENT_INSERT, values)
        return int(cur.lastrowid)

    def add_events(self, lines: list[dict], mark: tuple[str, Any] | None = None) -> int:
        """File several journal lines, in order, in one save; each is the arguments add_event() takes.
        Returns how many. All of them wait for the disk once, not once each: a program prints in bursts
        (its start, an exit, the end of the day), and a burst of 100 lines took 100 waits. If the save
        fails, none is filed.

        ``mark``: a (key, value) for kv_get() stored in the same save, so that how far a source has been
        read and the lines read from it are always both there or neither."""
        rows = [self._event_values(**line) for line in lines]
        if rows or mark:
            with self.conn() as c:
                c.execute("BEGIN IMMEDIATE")
                if rows:
                    c.executemany(_EVENT_INSERT, rows)
                if mark:
                    c.execute(_KV_SET, (mark[0], json.dumps(mark[1], default=str), now_ist().isoformat(timespec="seconds")))
                c.execute("COMMIT")
        return len(rows)

    @staticmethod
    def _event_values(level: str, message: str, extra: dict | None = None, source: str = "engine",
                      algo_id: str = SYSTEM_ALGO, type: str | None = None) -> tuple:  # noqa: A002
        """The row add_event() describes, redacted and typed."""
        message = safe_redact(message)
        if extra:
            try:
                extra = redact_extra(extra)
            except Exception:
                extra = {"redacted": True}
        try:
            etype = type or event_types.infer_type(level, source, message)
            fp = event_types.fingerprint(etype, message)
        except Exception:
            etype, fp = None, None
        return (now_ist().isoformat(timespec="seconds"), level, source, message,
                json.dumps(extra, default=str) if extra else None, algo_id, etype, fp)

    @staticmethod
    def _event_where(
        after_id: int | None = None,
        before_id: int | None = None,
        levels: list[str] | None = None,
        algo_id: str | None = None,
        day: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        types: list[str] | None = None,
        text: str | None = None,
        fp: str | None = None,
    ) -> tuple[list[str], list]:
        where: list[str] = []
        args: list = []
        if date_from:
            where.append("ts >= ?")
            args.append(date_from[:10])
        if date_to:
            # Inclusive of the whole IST day, like ``day`` below.
            where.append("ts < ?")
            args.append((date.fromisoformat(date_to[:10]) + timedelta(days=1)).isoformat())
        if day:
            # One IST calendar day: ts is a naive IST ISO string, so a range on the
            # ts index is the day exactly ("2026-11-06" <= ts < "2026-11-07").
            nxt = (date.fromisoformat(day[:10]) + timedelta(days=1)).isoformat()
            where.append("ts >= ? AND ts < ?")
            args.extend([day[:10], nxt])
        if after_id is not None:
            where.append("id > ?")
            args.append(after_id)
        if before_id is not None:
            where.append("id < ?")
            args.append(before_id)
        if levels:
            where.append(f"level IN ({','.join('?' * len(levels))})")
            args.extend(levels)
        if algo_id:
            # With a closed date range, the ts index must answer: offered algo_id's index (there are no statistics
            # to say otherwise), the planner walked back through every line the algorithm ever wrote looking for
            # the period's (one day of one algorithm: 56-200 ms a year in, against 2 ms; measured 20 Dec 2026).
            # "+" only steers the plan; the rows are the same.
            where.append("+algo_id = ?" if (day or (date_from and date_to)) else "algo_id = ?")
            args.append(algo_id)
        if types:
            # "order" or "order.*" is the whole area; "order.rejected" is one type.
            parts = []
            for t in types:
                t = t.rstrip("*").rstrip(".")
                parts.append("type = ? OR type LIKE ? ESCAPE '\\'")
                args.extend([t, _like_escape(t) + ".%"])
            where.append("(" + " OR ".join(parts) + ")")
        if text:
            where.append("message LIKE ? ESCAPE '\\'")
            args.append("%" + _like_escape(text) + "%")
        if fp:
            where.append("fp = ?")
            args.append(fp)
        return where, args

    def events(
        self,
        limit: int = 200,
        after_id: int | None = None,
        levels: list[str] | None = None,
        algo_id: str | None = None,
        day: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        before_id: int | None = None,
        types: list[str] | None = None,
        text: str | None = None,
        fp: str | None = None,
    ) -> list[dict]:
        """Journal lines, newest first. ``before_id`` pages back (the last page's smallest id)."""
        where, args = self._event_where(after_id=after_id, before_id=before_id, levels=levels, algo_id=algo_id,
                                        day=day, date_from=date_from, date_to=date_to, types=types, text=text,
                                        fp=fp)
        if (date_from or date_to) and not day and after_id is None and before_id is None \
                and _span_days(date_from, date_to) > NEWEST_FIRST_MIN_DAYS:
            # A long period (Reports defaults to the whole history): its newest lines are usually among the
            # journal's newest. Read those first; if enough of them match, they are the answer exactly (every
            # other match has a smaller id). A year of journal sorted for its newest 2,000 took 400 ms; this
            # takes 2 ms (measured 20 Dec 2026). Otherwise the ts index below, as before.
            probe = (f"SELECT * FROM (SELECT * FROM events ORDER BY id DESC LIMIT ?) WHERE {' AND '.join(where)} "
                     "ORDER BY id DESC LIMIT ?")
            with self.conn() as c:
                window = min(max(NEWEST_FIRST_FACTOR * limit, NEWEST_FIRST_MIN_ROWS), NEWEST_FIRST_MAX_ROWS)
                rows = c.execute(probe, [window, *args, limit]).fetchall()
            if len(rows) == limit:
                return [_event_row(r) for r in rows]
        sql = "SELECT * FROM events"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        if date_from or date_to or day:
            # A date range is answered from the ts index. Sorting the matching ids alone, then reading
            # only the rows kept, halves a long period's cost: the sort used to carry every matching
            # row's text (a year of journal into a temporary b-tree for the newest 2,000).
            sql = f"SELECT * FROM events WHERE id IN ({sql.replace('SELECT *', 'SELECT id', 1)}) ORDER BY id DESC"
        with self.conn() as c:
            rows = c.execute(sql, args).fetchall()
        return [_event_row(r) for r in rows]

    def event_groups(
        self,
        limit: int = 200,
        before_id: int | None = None,
        levels: list[str] | None = None,
        algo_id: str | None = None,
        day: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        types: list[str] | None = None,
        text: str | None = None,
    ) -> list[dict]:
        """Journal lines with repeats collapsed, newest group first.

        A group is one algorithm's IST day of lines with the same type and fingerprint (shared/event_types.py);
        a line with no fingerprint is a group of one. Each row is the group's newest line, with ``count``,
        ``first_ts``/``last_ts`` and ``first_id``. ``before_id`` pages back: the last page's smallest
        group id (a group's id is its newest line's)."""
        filters = {"levels": levels, "algo_id": algo_id, "types": types, "text": text}
        groups = None
        if before_id is None and (date_from or date_to) and not day \
                and _span_days(date_from, date_to) > GROUPS_NEWEST_FIRST_MIN_DAYS:
            groups = self._newest_groups(limit, date_from, date_to, filters)
        if groups is None:
            where, args = self._event_where(day=day, date_from=date_from, date_to=date_to, **filters)
            sql = ("SELECT MAX(id) AS last_id, MIN(id) AS first_id, COUNT(*) AS n, MIN(ts) AS first_ts, "
                   "MAX(ts) AS last_ts FROM events")
            if where:
                sql += " WHERE " + " AND ".join(where)
            sql += f" GROUP BY {_GROUP_KEY}"
            if before_id is not None:
                sql += " HAVING MAX(id) < ?"
                args.append(before_id)
            sql += " ORDER BY last_id DESC LIMIT ?"
            args.append(limit)
            with self.conn() as c:
                groups = c.execute(sql, args).fetchall()
        with self.conn() as c:
            ids = [int(g["last_id"]) for g in groups]
            rows = {}
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                for r in c.execute(f"SELECT * FROM events WHERE id IN ({','.join('?' * len(chunk))})", chunk):
                    rows[int(r["id"])] = r
        out = []
        for g in groups:
            r = rows.get(int(g["last_id"]))
            if r is None:
                continue
            d = _event_row(r)
            d.update(count=int(g["n"]), first_ts=g["first_ts"], last_ts=g["last_ts"], first_id=int(g["first_id"]))
            out.append(d)
        return out

    def _newest_groups(self, limit: int, date_from: str | None, date_to: str | None, filters: dict) -> list | None:
        """event_groups() over a long period, from the journal's newest lines; None when they cannot say.

        Grouping a year of journal for its newest 200 groups took 970 ms (measured 20 Dec 2026). A group's id is
        its newest line's, and every line newer than the oldest one read is read, so a group with any line
        among the newest has its true id there, and a group with none ranks below all of those. With enough
        groups among the newest lines, those are the answer; their counts and first lines are then read over
        their own days only (a group is one day's), so they are exact."""
        where, args = self._event_where(date_from=date_from, date_to=date_to, **filters)
        window = max(GROUPS_NEWEST_FIRST_FACTOR * limit, GROUPS_NEWEST_FIRST_MIN_ROWS)
        with self.conn() as c:
            picked = c.execute(
                f"SELECT MAX(id) AS last_id, {_GROUP_COLUMNS} FROM (SELECT * FROM events ORDER BY id DESC LIMIT ?) "
                f"WHERE {' AND '.join(where)} GROUP BY g_algo, g_day, g_type, g_fp ORDER BY last_id DESC LIMIT ?",
                [window, *args, limit]).fetchall()
        if len(picked) < limit:
            return None
        try:
            days = sorted({date.fromisoformat(p["g_day"]) for p in picked})
        except (TypeError, ValueError):
            return None
        want = {(p["g_algo"], p["g_day"], p["g_type"], p["g_fp"]) for p in picked}
        where, args = self._event_where(date_from=days[0].isoformat(), date_to=days[-1].isoformat(), **filters)
        with self.conn() as c:
            rows = c.execute(
                "SELECT MAX(id) AS last_id, MIN(id) AS first_id, COUNT(*) AS n, MIN(ts) AS first_ts, MAX(ts) AS last_ts, "
                f"{_GROUP_COLUMNS} FROM events WHERE {' AND '.join(where)} GROUP BY g_algo, g_day, g_type, g_fp",
                args).fetchall()
        groups = sorted((r for r in rows if (r["g_algo"], r["g_day"], r["g_type"], r["g_fp"]) in want),
                        key=lambda r: r["last_id"], reverse=True)
        return groups if len(groups) == len(want) else None

    def untyped_events(self, limit: int = 2000) -> list[dict]:
        """Journal lines written before lines carried a type, oldest first (for the backfill)."""
        with self.conn() as c:
            rows = c.execute("SELECT id, level, source, message FROM events WHERE type IS NULL ORDER BY id LIMIT ?",
                             (limit,)).fetchall()
        return [dict(r) for r in rows]

    def set_event_types(self, rows: list[tuple]) -> int:
        """(type, fp, level, id) for each line, in one transaction."""
        if not rows:
            return 0
        with self.conn() as c:
            c.executemany("UPDATE events SET type = ?, fp = ?, level = ? WHERE id = ?", rows)
        return len(rows)

    def find_events(self, algo_id: str, contains: str, limit: int = 1) -> list[dict]:
        """One algorithm's events whose text contains ``contains``, newest first."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM events WHERE algo_id = ? AND message LIKE ? ORDER BY id DESC LIMIT ?",
                (algo_id, f"%{contains}%", limit),
            ).fetchall()
        return [_event_row(r) for r in rows]

    def keep_searches(self) -> None:
        """How far the two searches below have read, kept for the next process (app/upkeep.py daily, app/main.py at
        its end). Each new one began with the whole journal, once per program and text: a third of what the service
        needs before it answers, and seconds more on the first page (a year of journal: 0.3 s of processor a search,
        four times that on the server's share of one; 31 Dec 2026)."""
        kept = self._kept_searches()
        newest = {a: dict(t) for a, t in kept["newest"].items()}
        with self._newest_lock:
            for (algo_id, contains), (seen, hit) in self._newest.items():
                newest.setdefault(algo_id, {})[contains] = [seen, hit]
        containing = {texts: (seen, ids) for texts, seen, ids in kept["containing"]}
        with self._containing_lock:
            containing.update(self._containing)
        self.kv_set(K_SEARCHES, {"newest": newest, "containing": [
            [texts, seen, [x.tolist() for x in ids]] for texts, (seen, ids) in containing.items() if ids is not None]})

    def _kept_searches(self) -> dict:
        """What the last process kept, read once. Anything unreadable counts as nothing: the journal is read again."""
        if self._kept is None:
            try:
                raw = self.kv_get(K_SEARCHES, None) or {}
                self._kept = {
                    "newest": {str(a): {str(t): (int(seen), None if hit is None else int(hit))
                                        for t, (seen, hit) in texts.items()} for a, texts in raw["newest"].items()},
                    "containing": [(tuple(map(str, texts)), int(seen), [array("q", x) for x in ids])
                                   for texts, seen, ids in raw["containing"] if len(texts) == len(ids)]}
            except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
                self._kept = {"newest": {}, "containing": []}
        return self._kept

    def newest_event_containing(self, algo_id: str, contains: str) -> dict | None:
        """One algorithm's newest journal line containing ``contains``: ``find_events(algo_id, contains)[0]``,
        reading only what was written since the last call.

        A text search cannot use an index, so it walked back through the algorithm's lines until one matched.
        For a text the journal does not hold (a program that never prints it), that was every line the
        algorithm ever wrote, on every call: about 130 ms a year in (measured 20 Dec 2026), asked by the Desk
        every minute and by the status path while a position is open. Line ids only grow (AUTOINCREMENT), so
        what was read once is not read again, by this process or the next: each call reads the lines after the
        last one it saw."""
        key = (algo_id, contains)
        like = f"%{contains}%"
        with self._newest_lock:
            seen, hit = self._newest.get(key) or self._kept_searches()["newest"].get(algo_id, {}).get(contains, (0, None))
            with self.conn() as c:
                top = int(c.execute("SELECT IFNULL(MAX(id), 0) FROM events").fetchone()[0])
                if top < seen:                       # the database was replaced (a restore): read it all again
                    seen, hit = 0, None
                if top > seen:
                    r = c.execute("SELECT id FROM events WHERE algo_id = ? AND id > ? AND id <= ? AND message LIKE ? "
                                  "ORDER BY id DESC LIMIT 1", (algo_id, seen, top, like)).fetchone()
                    if r is not None:
                        hit = int(r[0])
                row = c.execute("SELECT * FROM events WHERE id = ?", (hit,)).fetchone() if hit is not None else None
                if hit is not None and row is None:  # removed since (journal retention): the next newest, if any
                    row = c.execute("SELECT * FROM events WHERE algo_id = ? AND id <= ? AND message LIKE ? "
                                    "ORDER BY id DESC LIMIT 1", (algo_id, top, like)).fetchone()
                    hit = int(row["id"]) if row is not None else None
            self._newest[key] = (top, hit)
        return _event_row(row) if row is not None else None

    def events_containing(self, texts: tuple[str, ...], *, algo_id: str | None = None, date_from: str | None = None,
                          date_to: str | None = None, limit: int = 200) -> list[list[dict]]:
        """For each of ``texts``, what ``events(text=..., algo_id=..., date_from=..., date_to=..., limit=...)`` gives:
        the period's lines containing it, newest first. For texts few lines hold (Reports' SLIPPAGE and
        ENTER BUY lines).

        A text search reads every line of the period: a year of journal, about 225 ms a text (measured 20 Dec
        2026), on every Reports page. Which lines hold each text is remembered instead: a line's text never
        changes and ids only grow, so each call reads only the lines written since the last one, then fetches
        the remembered lines by id, filtered by period and algorithm as the plain search would be."""
        texts = tuple(texts)
        likes = ["%" + _like_escape(t) + "%" for t in texts]
        with self._containing_lock:
            seen, ids = self._containing.get(texts) or next(
                ((seen, ids) for t, seen, ids in self._kept_searches()["containing"] if t == texts),
                (0, [array("q") for _ in texts]))
            if ids is not None:
                with self.conn() as c:
                    # Two subqueries: MIN and MAX together in one would read the whole table.
                    low, top = (int(v) for v in c.execute("SELECT (SELECT IFNULL(MIN(id), 0) FROM events), "
                                                          "(SELECT IFNULL(MAX(id), 0) FROM events)").fetchone())
                    if top < seen:                   # the database was replaced (a restore): read it all again
                        seen, ids = 0, [array("q") for _ in texts]
                    if top > seen:
                        flags = ", ".join("message LIKE ? ESCAPE '\\'" for _ in texts)
                        holds = " OR ".join("message LIKE ? ESCAPE '\\'" for _ in texts)
                        # A new copy (readers outside the lock keep theirs), without the lines retention removed
                        # (app/retention.py removes the oldest).
                        ids = [array("q", (i for i in x if i >= low)) for x in ids]
                        for r in c.execute(f"SELECT id, {flags} FROM events WHERE id > ? AND id <= ? AND ({holds})",
                                           [*likes, seen, top, *likes]):
                            for k in range(len(texts)):
                                if r[k + 1]:
                                    ids[k].append(r[0])
                if sum(len(x) for x in ids) > CONTAINING_MAX_IDS:
                    ids = None                       # not rare texts: searched as before from now on
                self._containing[texts] = (top, ids)
        if ids is None:
            return [self.events(limit=limit, algo_id=algo_id, date_from=date_from, date_to=date_to, text=t)
                    for t in texts]
        where, args = self._event_where(algo_id=algo_id, date_from=date_from, date_to=date_to)
        cond = "".join(f" AND {w}" for w in where)
        wanted = sorted({i for x in ids for i in x}, reverse=True)
        rows: dict[int, dict] = {}
        with self.conn() as c:
            for i in range(0, len(wanted), 500):
                chunk = wanted[i:i + 500]
                for r in c.execute(f"SELECT * FROM events WHERE id IN ({','.join('?' * len(chunk))}){cond}",
                                   [*chunk, *args]):
                    rows[int(r["id"])] = _event_row(r)
        return [[rows[i] for i in sorted(x, reverse=True) if i in rows][:limit] for x in ids]

    def events_after(self, after_id: int, limit: int) -> list[dict]:
        """Journal lines after ``after_id``, oldest first: for a reader that follows the journal and must miss
        none. (events() gives the newest, which is what a page shows: of a burst longer than its limit, a
        reader going by it never sees the first lines.)"""
        with self.conn() as c:
            rows = c.execute("SELECT * FROM events WHERE id > ? ORDER BY id ASC LIMIT ?", (after_id, limit)).fetchall()
        return [_event_row(r) for r in rows]

    def events_following(self, algo_id: str, after_id: int, limit: int = 60) -> list[dict]:
        """One algorithm's events after ``after_id``, oldest first: a printed block in order."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM events WHERE algo_id = ? AND id > ? ORDER BY id ASC LIMIT ?",
                (algo_id, after_id, limit),
            ).fetchall()
        return [_event_row(r) for r in rows]

    def events_before(self, cutoff: str, limit: int = 5000) -> list[dict]:
        """Journal lines dated before ``cutoff`` (an ISO date or timestamp), oldest first."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM events WHERE ts < ? ORDER BY id ASC LIMIT ?", (cutoff, limit)
            ).fetchall()
        return [_event_row(r) for r in rows]

    def delete_events(self, ids: list[int]) -> int:
        """Remove journal lines by id (log retention: only after they are archived)."""
        removed = 0
        with self.conn() as c:
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                cur = c.execute(f"DELETE FROM events WHERE id IN ({','.join('?' * len(chunk))})", chunk)
                removed += cur.rowcount or 0
        return removed

    # ── trades ───────────────────────────────────────────────────────────────
    def add_trade(self, trade: dict) -> int:
        cols = [
            "entry_ts", "exit_ts", "session_date", "mode", "view", "side", "strike", "expiry",
            "tsym", "lots", "qty", "entry_prem", "exit_prem", "spot_entry", "spot_exit",
            "peak_pct", "gross", "charges", "net", "reason", "hold_min", "equity", "pnl_source",
            "algo_id",
        ]
        vals = [trade.get(k) if k != "algo_id" else trade.get(k, DEFAULT_ALGO) for k in cols]
        with self.conn() as c:
            cur = c.execute(
                f"INSERT INTO trades({','.join(cols)}) VALUES({','.join('?' * len(cols))})", vals
            )
        return int(cur.lastrowid)

    def has_trade(self, algo_id: str, entry_ts: str, side: str | None, strike: int | None,
                  mode: str) -> bool:
        """Whether this trade is already recorded — so a program's trade log can
        be read again without doubling its trades."""
        with self.conn() as c:
            row = c.execute(
                """SELECT 1 FROM trades WHERE algo_id = ? AND entry_ts = ? AND side IS ?
                   AND strike IS ? AND mode = ? LIMIT 1""",
                (algo_id, entry_ts, side, strike, mode),
            ).fetchone()
        return row is not None

    def latest_equity_session(self, algo_id: str | None = None) -> str | None:
        """The most recent session that has equity marks."""
        return (self.last_equity_mark(algo_id) or (None, False))[0]

    def last_equity_mark(self, algo_id: str | None = None, session_date: str | None = None) -> tuple[str, bool] | None:
        """(session, whether it is a paper account's) of the newest equity mark, or of one session's newest."""
        where, args = ["1"], []
        if algo_id:
            where.append("algo_id = ?")
            args.append(algo_id)
        if session_date:
            where.append("session_date = ?")
            args.append(session_date)
        with self.conn() as c:
            row = c.execute(f"SELECT session_date, mode FROM equity_samples WHERE {' AND '.join(where)} "
                            "ORDER BY id DESC LIMIT 1", args).fetchone()
        return (row[0], row[1] == "paper") if row else None

    def trades(
        self,
        limit: int = 500,
        session_date: str | None = None,
        algo_id: str | None = None,
    ) -> list[dict]:
        sql = "SELECT * FROM trades"
        where, args = [], []
        if session_date:
            where.append("session_date = ?")
            args.append(session_date)
        if algo_id:
            where.append("algo_id = ?")
            args.append(algo_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self.conn() as c:
            rows = c.execute(sql, args).fetchall()
        return [dict(r) for r in rows]

    # ── equity curve ─────────────────────────────────────────────────────────
    def add_equity_sample(self, session_date: str, equity: float, realised_today: float | None,
                          peak_equity: float | None, day_pl: float | None,
                          algo_id: str = DEFAULT_ALGO, spot: float | None = None, mode: str | None = None,
                          unrealised: float | None = None) -> None:
        with self.conn() as c:
            c.execute(
                """INSERT INTO equity_samples(ts, session_date, equity, realised_today,
                                              peak_equity, day_pl, algo_id, spot, mode, unrealised)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (now_ist().isoformat(timespec="seconds"), session_date, equity,
                 realised_today, peak_equity, day_pl, algo_id, spot, mode, unrealised),
            )

    # ── position ticks (research recorder) ───────────────────────────────────
    def add_tick(self, tick: dict) -> None:
        cols = ("ts", "session_date", "algo_id", "mode", "tsym", "side", "strike", "expiry", "opened_ts",
                "entry", "premium", "peak_pct", "stop_price", "spot")
        with self.conn() as c:
            c.execute(f"INSERT INTO position_ticks({','.join(cols)}) VALUES({','.join('?' * len(cols))})",
                      [tick.get(k) for k in cols])

    def ticks(self, algo_id: str, opened_ts: str) -> list[dict]:
        """One trade's recorded price path, oldest first."""
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM position_ticks WHERE algo_id = ? AND opened_ts = ? ORDER BY id",
                (algo_id, opened_ts)).fetchall()
        return [dict(r) for r in rows]

    def tick_path(self, algo_id: str, opened_ts: str) -> list[tuple[str, float, float | None]]:
        """One trade's price path as (ts, premium, stop_price), oldest first: the three fields the research
        reports read. A fraction of the cost of ticks() (all columns, as dicts) over a year of trades."""
        with self.conn() as c:
            return [tuple(r) for r in c.execute(
                "SELECT ts, premium, stop_price FROM position_ticks WHERE algo_id = ? AND opened_ts = ? ORDER BY id",
                (algo_id, opened_ts)).fetchall()]

    def first_tick_entry(self, algo_id: str, opened_ts: str) -> float | None:
        """The entry price on the first reading of the trade opened in this minute: what its first lots cost, before
        any were added. The trade log and the status file may write that minute's seconds differently."""
        with self.conn() as c:
            for sep in "T ":
                minute = f"{opened_ts[:10]}{sep}{opened_ts[11:16]}"
                r = c.execute("SELECT entry FROM position_ticks WHERE algo_id = ? AND opened_ts >= ? AND opened_ts < ? "
                              "AND entry > 0 ORDER BY opened_ts, id LIMIT 1", (algo_id, minute, minute + "~")).fetchone()
                if r:
                    return float(r["entry"])
        return None

    # ── the option chain, one row a minute (option-flow view) ────────────────
    def chain_minute_put(self, day: str, hhmm: str, snap: dict) -> None:
        with self.conn() as c:
            c.execute("INSERT INTO chain_minutes(day, hhmm, snap, updated) VALUES(?,?,?,?) "
                      "ON CONFLICT(day, hhmm) DO UPDATE SET snap=excluded.snap, updated=excluded.updated",
                      (day, hhmm, json.dumps(snap, separators=(",", ":")), time.time()))

    def chain_minute_last(self, day: str) -> tuple[str, dict] | None:
        with self.conn() as c:
            r = c.execute("SELECT hhmm, snap FROM chain_minutes WHERE day = ? ORDER BY hhmm DESC LIMIT 1",
                          (day,)).fetchone()
        return (r["hhmm"], json.loads(r["snap"])) if r else None

    def chain_minutes(self, day: str, since: float = 0.0) -> list[tuple[str, dict]]:
        """The day's minutes in order; with ``since``, those added or replaced at or after that write."""
        with self.conn() as c:
            rows = c.execute("SELECT hhmm, snap FROM chain_minutes WHERE day = ? AND updated >= ? ORDER BY hhmm",
                             (day, since)).fetchall()
        return [(r["hhmm"], json.loads(r["snap"])) for r in rows]

    def chain_minutes_version(self, day: str) -> tuple[int, float]:
        """Changes whenever a minute of ``day`` is added or replaced: (rows, latest write)."""
        with self.conn() as c:
            r = c.execute("SELECT COUNT(*) AS n, MAX(updated) AS u FROM chain_minutes WHERE day = ?", (day,)).fetchone()
        return int(r["n"] or 0), float(r["u"] or 0.0)

    def chain_minutes_prune(self, before_day: str) -> int:
        """Drops the minutes of days before ``before_day``, and the one-blob-a-day copies kept before the table."""
        with self.conn() as c:
            n = c.execute("DELETE FROM chain_minutes WHERE day < ?", (before_day,)).rowcount
            n += c.execute("DELETE FROM kv WHERE key LIKE 'market:chain:flow:%' AND key < ?",
                           (f"market:chain:flow:{before_day}",)).rowcount
        return n

    def ticks_between(self, date_from: str, date_to: str, limit: int = 400_000) -> list[dict]:
        with self.conn() as c:
            rows = c.execute(
                "SELECT * FROM position_ticks WHERE session_date >= ? AND session_date <= ? ORDER BY id LIMIT ?",
                (date_from[:10], date_to[:10], limit)).fetchall()
        return [dict(r) for r in rows]

    def tick_trades(self, limit: int = 2000) -> list[dict]:
        """Each recorded path: its algorithm, opening time, contract and how many ticks it has.

        The grouping reads every tick (230,000 in a year: about 60 ms, more on the VM's two cores) and the research
        pages ask for it on every visit, though ticks only change while a trade is open. Kept until the table's
        first or last row id moves (both answered from the primary key, instantly)."""
        with self.conn() as c:
            stamp = tuple(c.execute("SELECT (SELECT MIN(id) FROM position_ticks), (SELECT MAX(id) FROM position_ticks)").fetchone())
            key = (str(getattr(self, "path", "")), limit)
            hit = _TICK_TRADES.get(key)
            if hit is not None and hit[0] == stamp:
                return [dict(r) for r in hit[1]]
            rows = [dict(r) for r in c.execute(
                """SELECT algo_id, opened_ts, session_date, mode, tsym, COUNT(*) AS ticks,
                          MIN(ts) AS first_ts, MAX(ts) AS last_ts
                   FROM position_ticks GROUP BY algo_id, opened_ts ORDER BY MIN(id) DESC LIMIT ?""",
                (limit,)).fetchall()]
        _TICK_TRADES[key] = (stamp, rows)
        return [dict(r) for r in rows]

    def trade_by_id(self, trade_id: int) -> dict | None:
        with self.conn() as c:
            row = c.execute("SELECT * FROM trades WHERE id = ?", (trade_id,)).fetchone()
        return dict(row) if row else None

    def session_samples(self, session_date: str, algo_id: str) -> list[dict]:
        """One algorithm's samples for one session, oldest first, with the index."""
        with self.conn() as c:
            rows = c.execute(
                """SELECT ts, equity, day_pl, realised_today, spot FROM equity_samples
                   WHERE algo_id = ? AND session_date = ? ORDER BY id""",
                (algo_id, session_date),
            ).fetchall()
        return [dict(r) for r in rows]

    def sample_sessions(self, algo_id: str, limit: int = 90) -> list[str]:
        """The sessions an algorithm has samples for, newest first."""
        with self.conn() as c:
            rows = c.execute(
                """SELECT DISTINCT session_date FROM equity_samples WHERE algo_id = ?
                   ORDER BY session_date DESC LIMIT ?""",
                (algo_id, limit),
            ).fetchall()
        return [r["session_date"] for r in rows]

    def equity_curve(
        self,
        limit: int = 1000,
        session_date: str | None = None,
        algo_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        paper: bool | None = None,
    ) -> list[dict]:
        """``paper``: only a paper account's marks (True) or only real money's (False). An algorithm that ran on both in
        one day has two accounts, and one line through the two of them is neither."""
        sql = "SELECT ts, equity, realised_today, peak_equity, day_pl FROM equity_samples"
        where, args = [], []
        if paper is not None:
            where.append("mode IS 'paper'" if paper else "mode IS NOT 'paper'")
        if session_date:
            where.append("session_date = ?")
            args.append(session_date)
        if date_from:
            where.append("session_date >= ?")
            args.append(date_from)
        if date_to:
            where.append("session_date <= ?")
            args.append(date_to)
        if algo_id:
            where.append("algo_id = ?")
            args.append(algo_id)
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self.conn() as c:
            rows = c.execute(sql, args).fetchall()
        return [dict(r) for r in reversed(rows)]

    # ── commands (API writes, engine consumes) ───────────────────────────────
    def enqueue_command(self, action: str, payload: dict | None = None, issued_by: str = "api",
                        algo_id: str = DEFAULT_ALGO) -> int:
        with self.conn() as c:
            cur = c.execute(
                "INSERT INTO commands(created_ts, action, payload, issued_by, algo_id) "
                "VALUES(?,?,?,?,?)",
                (now_ist().isoformat(timespec="seconds"), action,
                 json.dumps(payload or {}, default=str), issued_by, algo_id),
            )
        return int(cur.lastrowid)

    def claim_commands(self, algo_id: str = DEFAULT_ALGO) -> list[dict]:
        """Atomically take this algorithm's pending commands. Engine-side only.

        Scoped by algo_id: with several engines sharing the bus, an unscoped
        claim would let one engine swallow another's halt or flatten and then
        act on it against the wrong position.
        """
        with self.conn() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = c.execute(
                "SELECT * FROM commands WHERE status='pending' AND algo_id=? ORDER BY id",
                (algo_id,),
            ).fetchall()
            if rows:
                ids = [r["id"] for r in rows]
                c.execute(
                    f"UPDATE commands SET status='claimed', claimed_ts=? "
                    f"WHERE id IN ({','.join('?' * len(ids))})",
                    [now_ist().isoformat(timespec="seconds"), *ids],
                )
            c.execute("COMMIT")
        out = []
        for r in rows:
            d = dict(r)
            try:
                d["payload"] = json.loads(d.get("payload") or "{}")
            except json.JSONDecodeError:
                d["payload"] = {}
            out.append(d)
        return out

    def finish_command(self, command_id: int, result: str, status: str = "done") -> None:
        with self.conn() as c:
            c.execute(
                "UPDATE commands SET status=?, done_ts=?, result=? WHERE id=?",
                (status, now_ist().isoformat(timespec="seconds"), result[:500], command_id),
            )

    def recent_commands(self, limit: int = 50, algo_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM commands", []
        if algo_id:
            sql += " WHERE algo_id = ?"
            args.append(algo_id)
        with self.conn() as c:
            rows = c.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
        return [dict(r) for r in rows]

    def expire_stale_commands(self, algo_id: str | None = None) -> int:
        """Commands left claimed by an engine that died never re-run.

        Scoped to the engine that stopped. Unscoped, one algorithm stopping
        expired every other algorithm's queue — including a flatten the
        emergency stop had just queued for an engine still holding a position.
        """
        sql = (
            "UPDATE commands SET status='expired', done_ts=?, result='engine stopped before execution' "
            "WHERE status IN ('pending','claimed')"
        )
        args: list[Any] = [now_ist().isoformat(timespec="seconds")]
        if algo_id:
            sql += " AND algo_id = ?"
            args.append(algo_id)
        with self.conn() as c:
            cur = c.execute(sql, args)
        return cur.rowcount or 0

    # ── engine runs ──────────────────────────────────────────────────────────
    def start_run(self, pid: int, mode: str, trigger: str, algo_id: str = DEFAULT_ALGO,
                  version_id: int | None = None) -> int:
        with self.conn() as c:
            cur = c.execute(
                """INSERT INTO engine_runs(started_ts, pid, mode, trigger, algo_id, version_id)
                   VALUES(?,?,?,?,?,?)""",
                (now_ist().isoformat(timespec="seconds"), pid, mode, trigger, algo_id, version_id),
            )
        return int(cur.lastrowid)

    def end_run(self, run_id: int, exit_code: int | None, reason: str, at: str | None = None) -> None:
        with self.conn() as c:
            c.execute(
                "UPDATE engine_runs SET stopped_ts=?, exit_code=?, reason=? WHERE id=?",
                (at or now_ist().isoformat(timespec="seconds"), exit_code, reason[:300], run_id),
            )

    def open_runs(self, algo_id: str) -> list[dict]:
        """Its runs with no end on record, newest first, each with when it was started next (``next_ts``)."""
        with self.conn() as c:
            rows = c.execute(
                """SELECT r.*, (SELECT MIN(n.started_ts) FROM engine_runs n
                                WHERE n.algo_id = r.algo_id AND n.id > r.id) AS next_ts
                   FROM engine_runs r WHERE r.algo_id = ? AND r.stopped_ts IS NULL ORDER BY r.id DESC""",
                (algo_id,)).fetchall()
        return [dict(r) for r in rows]

    def run_mode_at(self, algo_id: str, ts: str) -> str | None:
        """The mode of the run that was up at ``ts`` ("2026-12-22 10:41:00", with or without seconds), if any."""
        at = str(ts).strip().replace(" ", "T")[:19]
        at += ":59" if len(at) == 16 else ""
        with self.conn() as c:
            row = c.execute("""SELECT mode FROM engine_runs WHERE algo_id = ? AND started_ts <= ?
                               AND (stopped_ts IS NULL OR stopped_ts >= ?) ORDER BY id DESC LIMIT 1""",
                            (algo_id, at, at[:16])).fetchone()
        return row[0] if row else None

    def recent_runs(self, limit: int = 25, algo_id: str | None = None) -> list[dict]:
        sql, args = "SELECT * FROM engine_runs", []
        if algo_id:
            sql += " WHERE algo_id = ?"
            args.append(algo_id)
        with self.conn() as c:
            rows = c.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit)).fetchall()
        return [dict(r) for r in rows]

    # ── holiday calendar ─────────────────────────────────────────────────────
    def holidays(self) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT day, label, source FROM holidays ORDER BY day").fetchall()
        return [dict(r) for r in rows]

    def add_holiday(self, day: str, label: str = "", source: str = "operator") -> None:
        with self.conn() as c:
            c.execute(
                "INSERT INTO holidays(day, label, source) VALUES(?,?,?) "
                "ON CONFLICT(day) DO UPDATE SET label=excluded.label, source=excluded.source",
                (day, label, source),
            )

    def seed_holidays(self, days: dict[str, str], source: str) -> list[str]:
        """Load a published holiday list, each date once. Returns the dates added.

        A date already loaded is not loaded again, so one the operator removed
        (say, a closure the exchange called off) stays removed, while dates
        new to the list are added on the next start.
        """
        loaded = set(self.kv_get(K_HOLIDAYS_SEEDED, []) or [])
        fresh = sorted(d for d in days if d not in loaded)
        for day in fresh:
            self.add_holiday(day, days[day], source=source)
        if fresh:
            self.kv_set(K_HOLIDAYS_SEEDED, sorted(loaded | set(fresh)))
        return fresh

    def remove_holiday(self, day: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM holidays WHERE day=?", (day,))

    # ── audit ────────────────────────────────────────────────────────────────
    # ── passkeys (Face ID / Touch ID / security keys) ────────────────────────
    def add_passkey(self, credential_id: str, public_key: str, sign_count: int,
                    label: str, transports: str = "") -> None:
        with self.conn() as c:
            c.execute(
                """INSERT INTO passkeys(credential_id, public_key, sign_count, label,
                                        transports, created_ts)
                   VALUES(?,?,?,?,?,?)
                   ON CONFLICT(credential_id) DO UPDATE SET
                     public_key=excluded.public_key, label=excluded.label,
                     transports=excluded.transports""",
                (credential_id, public_key, sign_count, label, transports,
                 now_ist().isoformat(timespec="seconds")),
            )

    def passkeys(self) -> list[dict]:
        with self.conn() as c:
            return [
                dict(r)
                for r in c.execute(
                    """SELECT credential_id, label, transports, created_ts, last_used_ts,
                              sign_count
                       FROM passkeys ORDER BY created_ts"""
                )
            ]

    def passkey(self, credential_id: str) -> dict | None:
        with self.conn() as c:
            r = c.execute(
                "SELECT * FROM passkeys WHERE credential_id=?", (credential_id,)
            ).fetchone()
            return dict(r) if r else None

    def touch_passkey(self, credential_id: str, sign_count: int) -> None:
        with self.conn() as c:
            c.execute(
                "UPDATE passkeys SET sign_count=?, last_used_ts=? WHERE credential_id=?",
                (sign_count, now_ist().isoformat(timespec="seconds"), credential_id),
            )

    def delete_passkey(self, credential_id: str) -> None:
        with self.conn() as c:
            c.execute("DELETE FROM passkeys WHERE credential_id=?", (credential_id,))

    # ── algo registry ────────────────────────────────────────────────────────
    def builtin_retired(self) -> bool:
        """The built-in engine (GANESH KAVACH 50K) is retired: removed from the desk
        at the operator's request (7 Nov 2026). It never starts and is listed
        nowhere; its past trades stay in the record. The engine code stays as the
        acceptance gate's reference strategy. Retired unless the database says
        otherwise; MERIDIAN_BUILTIN_RETIRED=0 changes that default (the tests that
        exercise the built-in engine's machinery set it)."""
        stored = self.kv_get(K_BUILTIN_RETIRED, None)
        if stored is not None:
            return bool(stored)
        return os.environ.get("MERIDIAN_BUILTIN_RETIRED", "1").strip().lower() not in ("0", "false", "no")

    def algos(self, include_retired: bool = False) -> list[dict]:
        with self.conn() as c:
            rows = [dict(r) for r in c.execute("SELECT * FROM algos ORDER BY created_ts")]
        if not include_retired and self.builtin_retired():
            rows = [r for r in rows if r["id"] != DEFAULT_ALGO]
        return rows

    def algo(self, algo_id: str) -> dict | None:
        with self.conn() as c:
            r = c.execute("SELECT * FROM algos WHERE id=?", (algo_id,)).fetchone()
            return dict(r) if r else None

    def upsert_algo(self, algo_id: str, name: str, kind: str = "uploaded", notes: str = "") -> None:
        with self.conn() as c:
            c.execute(
                """INSERT INTO algos(id, name, kind, created_ts, notes) VALUES(?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET name=excluded.name, notes=excluded.notes""",
                (algo_id, name, kind, now_ist().isoformat(timespec="seconds"), notes),
            )

    def set_algo_fields(self, algo_id: str, **fields: Any) -> None:
        allowed = {"name", "mode", "active_version", "enabled", "notes", "shadow_of"}
        cols = {k: v for k, v in fields.items() if k in allowed}
        if not cols:
            return
        sets = ", ".join(f"{k}=?" for k in cols)
        with self.conn() as c:
            c.execute(f"UPDATE algos SET {sets} WHERE id=?", (*cols.values(), algo_id))

    def delete_algo(self, algo_id: str) -> None:
        with self.tx() as c:
            c.execute("DELETE FROM algo_versions WHERE algo_id=?", (algo_id,))
            c.execute("DELETE FROM algos WHERE id=?", (algo_id,))

    # ── algo versions ────────────────────────────────────────────────────────
    def add_version(self, algo_id: str, source: str, sha256: str, uploaded_by: str) -> int:
        with self.conn() as c:
            nxt = c.execute(
                "SELECT COALESCE(MAX(version), 0) + 1 FROM algo_versions WHERE algo_id=?",
                (algo_id,),
            ).fetchone()[0]
            cur = c.execute(
                """INSERT INTO algo_versions(algo_id, version, created_ts, uploaded_by, source, sha256)
                   VALUES(?,?,?,?,?,?)""",
                (algo_id, nxt, now_ist().isoformat(timespec="seconds"), uploaded_by,
                 _seal_source(algo_id, int(nxt), source), sha256),
            )
            return int(cur.lastrowid)

    def versions(self, algo_id: str, limit: int = 50) -> list[dict]:
        """Version metadata without the source blob, which is large and rarely needed."""
        with self.conn() as c:
            return [
                dict(r)
                for r in c.execute(
                    """SELECT id, algo_id, version, created_ts, uploaded_by, sha256,
                              status, gate_report, paper_sessions
                       FROM algo_versions WHERE algo_id=? ORDER BY version DESC LIMIT ?""",
                    (algo_id, limit),
                )
            ]

    def version(self, version_id: int) -> dict | None:
        """One version with its source in plaintext: decrypted here when it is stored
        sealed (app/crypto_store.py), so every reader gets the bytes that were uploaded."""
        with self.conn() as c:
            r = c.execute("SELECT * FROM algo_versions WHERE id=?", (version_id,)).fetchone()
        return _open_version(dict(r), self) if r else None

    def version_meta(self, version_id: int) -> dict | None:
        """One version without its source. A program's source is ~200 KB; the pages
        that list algorithms are polled every few seconds and never show it."""
        with self.conn() as c:
            r = c.execute(
                """SELECT id, algo_id, version, created_ts, uploaded_by, sha256,
                          status, gate_report, paper_sessions
                   FROM algo_versions WHERE id=?""",
                (version_id,),
            ).fetchone()
            return dict(r) if r else None

    def set_version_status(self, version_id: int, status: str, gate_report: Any = None) -> None:
        with self.conn() as c:
            if gate_report is None:
                c.execute("UPDATE algo_versions SET status=? WHERE id=?", (status, version_id))
            else:
                c.execute(
                    "UPDATE algo_versions SET status=?, gate_report=? WHERE id=?",
                    (status, json.dumps(gate_report, default=str), version_id),
                )

    def audit(self, actor: str, action: str, detail: str = "", ip: str = "", algo_id: str | None = None) -> None:
        """Append one entry to the hash-chained, append-only audit log (shared/audit_chain.py)."""
        with self.conn() as c:
            audit_chain.append(c, now_ist().isoformat(timespec="seconds"), actor, action, (detail or "")[:500],
                               ip, algo_id)

    def audit_tail(self, limit: int = 100) -> list[dict]:
        with self.conn() as c:
            rows = c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]


def _seal_source(algo_id: str, version: int, source: str) -> str:
    """Sealed with MERIDIAN_DATA_KEY when it is set; the plaintext unchanged otherwise."""
    from app import crypto_store

    return crypto_store.seal_source(algo_id, version, source)


def _open_version(row: dict, db: "Database") -> dict:
    from app import crypto_store

    return crypto_store.open_version_row(row, db)


def _like_escape(text: str) -> str:
    """``text`` for a LIKE pattern with ESCAPE '\\': its own % and _ match only themselves."""
    return str(text).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _event_row(r: sqlite3.Row) -> dict:
    d = dict(r)
    if d.get("extra"):
        try:
            d["extra"] = json.loads(d["extra"])
        except json.JSONDecodeError:
            d["extra"] = None
    return d


# Well-known kv keys
K_SNAPSHOT = "engine:snapshot"


def snapshot_key(algo_id: str = DEFAULT_ALGO) -> str:
    """Where an engine publishes its live state for the dashboard."""
    return K_SNAPSHOT if algo_id == DEFAULT_ALGO else f"{K_SNAPSHOT}:{algo_id}"
K_MODE = "settings:mode"  # "paper" | "live"
K_SCHEDULE = "settings:schedule_enabled"  # bool
K_TUNING = "settings:tuning"  # dashboard overrides of the strategy parameters
K_HOLIDAYS_SEEDED = "calendar:seeded_days"  # published holidays already loaded once
