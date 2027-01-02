"""A standalone program's own output, followed into the event log.

A strategy module reports through the engine's telemetry; a program only
prints. The supervisor already captures its stdout and stderr to a file, and
this follows that file so every line the program prints — orders, fills,
rejections, its own warnings — appears in the journal and the live tape.

Nothing that matters is lost on the way:

* How far a program's output has been filed is saved with the lines themselves (read_mark()), so an API that
  starts again goes on from there. What was printed while it was down used to be skipped, an exit that failed
  included, and nobody was told.
* A burst longer than MAX_LINES_PER_POLL leaves out plain lines only, and says how many (_worth_filing()).
"""

from __future__ import annotations

import asyncio
import contextlib
import copy
import ctypes
import heapq
import json
import os
import re
import time
from typing import Any

from app import exit_rules, known_secrets, late, program_config, programs, research
from app.ledger import money_log
from app import session_close
from app.file_watch import FileWatch
from app.program_status import (
    find_status_file,
    has_figures,
    is_status_file,
    own_equity,
    program_snapshot,
    read_status,
    status_time,
)
from app.program_trades import TradeLogs, is_trade_log
from shared import event_types
from shared.db import snapshot_key
from shared.redact import redact as redact_text

ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
POLL_SECONDS = 2.0
# How long one save of a round waits for a database something else is holding. The next round tries again; one
# that waited its full 30 s would be the last to notice, and to say, that nothing can be saved.
ROUND_WAIT_SEC = 5.0
# The status file (the deck's figures) is checked this often: one stat() of the file on the event loop
# (under a microsecond), and it is read the moment that changes. Checked every 2 s with the journal, a
# figure the program had written sat here up to 2 s; read every 0.1 s, 50 ms on average.
STATUS_POLL_SECONDS = 0.02
# ...and every running program's status is read this often all the same: that is how a program that
# has just started, or a status file it has just created, is found (a stat needs a file to look at).
STATUS_READ_SECONDS = 0.1
# Both are for a system that cannot say when a file is written. On Linux the kernel does (app/file_watch.py):
# a running program's status is read when it is written, a trade booked when its row is and a line filed when
# it is printed (both used to wait up to 2 s for the round), and in between the status files are only looked
# at this often, in case a report goes missing.
QUIET_POLL_SECONDS = 0.25
LINES_GAP_SECONDS = 0.1     # trades and printed lines are taken at most this often between two rounds
MAX_LINES_PER_POLL = 200
# A round takes everything printed since the last one, up to this much. A program that prints faster than
# this every POLL_SECONDS is in a loop, and what it says now matters more than what it said a while ago.
MAX_BYTES_PER_ROUND = 2 * 1024 * 1024
MAX_LINE_BYTES = 64 * 1024      # of a longer line only this much is looked at, and its end is not waited for
MARK_EVERY_BYTES = 64 * 1024    # how far the saved position may fall behind when nothing read is worth filing
# A program's output file is only emptied at its next start. One stuck in a loop fills the disk long before
# that, and with the disk full nothing on the server can save anything, the program's own trade included. So
# what has been read is given back, but for this much (free_beginning()).
KEEP_OUTPUT_BYTES = 32 * 1024 * 1024
# The built-in engine adds a point to the equity curve once a minute; so does this.
EQUITY_SAMPLE_SEC = 60.0

# Angel's library logs its request headers when a call fails, so a program's
# output can carry the session's bearer token, the API key, the machine's IP and
# MAC address. None of it belongs in the journal, on the live tape, or in a
# screenshot of either: every line is redacted before it is filed
# (shared/redact.py; Database.add_event does it again for every other writer).


CHAIN_FILE = "gk50k_chain.json"   # written by a program that publishes its chain (v16 and later)
CHAIN_FRESH_SEC = 60.0


def redact(line: str) -> str:
    return redact_text(line)


# A program's periodic status board — framed by rows of "═", printed every
# minute — is what the deck's boxes now show. Logged line by line it buried the
# journal (1,900 of a day's 2,000 rows) and its "N REJECTED by Angel" counter
# was filed as an error every minute. Real messages are printed outside it.
_BORDER = re.compile(r"^═{20,}$")
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} IST\b")
MAX_BOARD_LINES = 80  # a "board" longer than this was not one: stop skipping
OPEN_LOOKAHEAD = 3    # lines after a border before its header must have shown


def _minute(ts) -> str:
    """'2026-10-21T11:20:07' and '2026-10-21 11:20' both as '2026-10-21 11:20'."""
    return str(ts or "")[:16].replace("T", " ")


def event_type(line: str) -> str:
    """What a printed line is (shared/event_types.py): an order, a fill, a setting, a kill switch, ..."""
    return event_types.classify_line(line)


def classify(line: str) -> str:
    """A printed line's severity: its type's, never a keyword's. A startup setting that mentions "failed"
    (``failed brk : v19: ...``) is a setting, filed as info; an order that failed is an error."""
    return event_types.severity(event_type(line))


def free_beginning(path, size: int) -> bool:
    """Give back the disk under the first ``size`` bytes of a file that another process is still writing. The
    file keeps its length and everything after them, so neither that process nor a reader notices. False where
    the system cannot (not Linux, or a file system without it)."""
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        with open(path, "r+b") as fh:           # FALLOC_FL_KEEP_SIZE | FALLOC_FL_PUNCH_HOLE
            return libc.fallocate(fh.fileno(), 0x01 | 0x02, ctypes.c_int64(0), ctypes.c_int64(size)) == 0
    except (OSError, AttributeError):
        return False


def read_mark(algo_id: str) -> str:
    """Where the database keeps how far a program's output has been filed: {"pid": whose output, "at": byte}.
    Supervisor.start() sets it to the beginning (no pid yet); every save of its lines moves it on."""
    return f"output_read:{algo_id}"


def _worth_filing(lines: list[str]) -> list[str]:
    """What a burst longer than MAX_LINES_PER_POLL leaves in the journal: its newest lines and, of those
    before them, up to as many that say something (an order, a trade, a kill switch, a warning, an error).

    One of every kind of line before a second one of any, and the more severe first, so a line repeated ten
    thousand times cannot push out the one that says an exit failed. An end-of-day block is kept whole: the
    day's report is read from it."""
    older, newest = lines[:-MAX_LINES_PER_POLL], lines[-MAX_LINES_PER_POLL:]
    kinds: dict[str, str] = {}               # a line without its numbers -> its type: a flood has few kinds
    times: dict[str, int] = {}
    found: list[tuple[int, int, int]] = []
    whole: set[int] = set()
    for i, line in enumerate(older):
        kind = event_types.normalise(line)
        t = kinds.get(kind)
        if t is None:
            t = kinds[kind] = event_type(line)
        if t == "session.eod":
            whole.update(range(i, min(len(older), i + 1 + session_close.MAX_BLOCK_LINES)))
        if t != "program.output":
            n = times[kind] = times.get(kind, -1) + 1
            found.append((n, -event_types.LEVELS.index(event_types.severity(t)), i))
    keep = whole.union(i for _, _, i in heapq.nsmallest(MAX_LINES_PER_POLL, found))
    return [older[i] for i in sorted(keep)] + newest


def _journal_line(algo_id: str, text: str) -> dict:
    """One printed line as Database.add_events() takes it."""
    t = event_type(text)
    return {"level": event_types.severity(t), "message": text[:500], "source": "program", "algo_id": algo_id, "type": t}


class ProgramOutput:
    def __init__(self, db, fleet, room=None):
        self.db = db
        self.fleet = fleet
        self.room = room                        # app/room.py: looked at in every round, whatever else fails
        self._offsets: dict[str, int] = {}      # algo -> the first byte of its output not taken yet
        self._marked: dict[str, int] = {}       # algo -> the position last saved (read_mark())
        self._freed: dict[str, int] = {}        # algo -> how much of its output's beginning was given back
        self._looked: dict[str, float | None] = {}  # algo -> the start of it already looked at (_ended_unread())
        self._status_ts: dict[str, Any] = {}      # algo -> the time of the status last published (or its file's)
        self._status_trouble: dict[str, str] = {}   # algo -> why its status cannot be shown, once said
        self._board: dict[str, dict] = {}  # algo -> where in a status board it is
        self.trade_logs = TradeLogs(db)
        self._trade_trouble: dict[str, str] = {}   # algo -> why its trade log cannot be read, once said
        self._sampled: dict[str, float] = {}
        self._eod_pending: set[str] = set()
        # The open position's premium, kept every few seconds for research.
        self.ticks = research.TickRecorder(db)
        self._rules: dict[str, dict] = {}   # algo -> the running program's exit rule set
        self._entries: dict[tuple, dict] = {}   # (algo, opened, tsym) -> the open trade's channel from its ENTER line
        self._task: asyncio.Task | None = None
        # algo -> (its status file, that file's (inode, size, mtime) when it was last read). Replaced,
        # never changed in place: the event loop reads it while a worker thread may be making the next.
        self._watched: dict[str, tuple[str, tuple[int, int, int]]] = {}
        # The programs found running by the last round (pump() or publish_statuses()), and what those
        # programs write to: read by the loop.
        self._live: frozenset[str] = frozenset()
        self._written_to: frozenset[str] = frozenset()
        self._early: dict[str, int] = {}    # algo -> lines filed since the last 2-second round, ahead of it
        self._wake: asyncio.Event | None = None           # made in _loop(); set by _heard()
        # What the kernel has reported and has not been looked into yet.
        self._status_written = self._traded = self._printed = False

    def pump(self) -> int:
        """Move any new complete lines into the event log. Returns lines moved."""
        moved = 0
        if self.room is not None:
            self.room.check()
        late.flush(self.db)                     # what the database would not take when it happened
        printed = self._printed_so_far()
        self.ingest_trades()
        live: set[str] = set()
        written_to: set[str] = set()
        for algo_id, sup in self.fleet.all().items():
            running = sup.state.running and sup.is_program(sup.state.pid)
            if running:
                live.add(algo_id)
                written_to |= self._writes_to(sup)
            if not running and algo_id not in self._offsets and not self._ended_unread(algo_id, sup):
                if algo_id in self._eod_pending:        # its lines are in; its report could not be filed then
                    self.close_session(algo_id)
                continue
            if running:
                self.publish_status(algo_id, sup)
                self.publish_chain(algo_id, sup)
            else:
                self._book(algo_id)     # what it sold on its way out, before its last words
            filed = self._file_lines(algo_id, sup, running, printed.get(algo_id))
            if filed is None:
                continue
            moved += filed
            # The end-of-day block is printed in one go; once a poll brings no
            # more of it (or the program has exited) it is complete in the journal.
            # Lines filed ahead of this round (file_new_lines) are more of it too.
            early = self._early.pop(algo_id, 0)
            if algo_id in self._eod_pending and (filed + early == 0 or not running):
                self.close_session(algo_id)
        self._keep_watching(live, written_to)
        return moved

    def file_new_lines(self, traded: bool = False) -> int:
        """The lines running programs have printed since they were last read, ahead of the 2-second round.
        A program's first lines, its last words and a flood of them are left to pump(). ``traded``: a trade
        log has been written, and is booked first, as in pump(): the dashboard re-reads the trades when the
        line that announces one arrives. Returns lines filed."""
        printed = self._printed_so_far()
        if traded:
            self.ingest_trades()
        moved = 0
        for algo_id, sup in self.fleet.all().items():
            early = self._early.get(algo_id, 0)
            if algo_id not in self._offsets or early >= MAX_LINES_PER_POLL:
                continue
            if not (sup.state.running and sup.is_program(sup.state.pid)):
                continue
            if not traded and printed.get(algo_id) != self._offsets[algo_id]:
                self._book(algo_id)     # the report of the trade a line announces can come after the line's own
            filed = self._file_lines(algo_id, sup, running=True, upto=printed.get(algo_id))
            if filed:
                self._early[algo_id] = early + filed
                moved += filed
        return moved

    def _ended_unread(self, algo_id: str, sup) -> bool:
        """Whether a program that is not running left words nobody has filed: why it stopped, what it sold. It
        ended while the API was down, or between two rounds of this. Asked once per start of it."""
        started = getattr(sup.state, "started_ts", None)
        if self._looked.get(algo_id, -1) == started:
            return False
        mark = self.db.kv_get(read_mark(algo_id), None)
        self._looked[algo_id] = started
        if not isinstance(mark, dict):
            return False
        self._offsets[algo_id] = int(mark.get("at") or 0)
        return True

    def _starts_at(self, algo_id: str, sup, size: int) -> int:
        """Where to begin with a program's output: at its first line, or, when it was already running before
        this API started, where the API before it had got to."""
        self._looked[algo_id] = getattr(sup.state, "started_ts", None)
        if not sup.state.adopted:
            return 0
        mark = self.db.kv_get(read_mark(algo_id), None)
        if isinstance(mark, dict) and mark.get("pid") in (None, sup.state.pid) and int(mark.get("at") or 0) <= size:
            return int(mark.get("at") or 0)
        return size                             # started by a version of the API that kept no mark, and filed it

    def _printed_so_far(self) -> dict[str, int]:
        """How much each program has printed: taken before the trade logs are read, and no further is its output
        read until they have been read again. A program writes its trade down before it prints the line about it, so
        every line up to here has its trade on record. (Without this limit a sale made between the two readings had
        its line filed first, and the dashboard re-read the trades without it.)"""
        printed = {}
        for algo_id, sup in self.fleet.all().items():
            with contextlib.suppress(OSError):
                printed[algo_id] = sup.outfile.stat().st_size
        return printed

    def _file_lines(self, algo_id: str, sup, running: bool, upto: int | None = None) -> int | None:
        """Read what one program has printed since the last time (while it runs, no further than ``upto``) and
        file its complete lines in the journal. Returns how many, or None when there is no output to read."""
        try:
            size = sup.outfile.stat().st_size
        except OSError:
            self._offsets.pop(algo_id, None)
            return None
        if sup.program_path is not None:
            known_secrets.of_program(sup.program_path)
        if algo_id not in self._offsets:
            self._offsets[algo_id] = self._starts_at(algo_id, sup, size)
        start = self._offsets[algo_id]
        if size < start:                        # a fresh start truncates the file
            start = 0
            self._freed.pop(algo_id, None)
            self._marked.pop(algo_id, None)
        if running and upto is not None:
            size = max(start, min(size, upto))
        skipped = max(0, size - start - MAX_BYTES_PER_ROUND)
        start += skipped
        chunk = b""
        if size > start:
            with sup.outfile.open("rb") as fh:
                fh.seek(start)
                chunk = fh.read(size - start)
        if skipped and (cut := chunk.find(b"\n") + 1):
            skipped, start, chunk = skipped + cut, start + cut, chunk[cut:]     # begin with a whole line
        if running:
            # Complete lines only. The rest stays in the file until its end is there (or it is too long to be one).
            end = chunk.rfind(b"\n") + 1
            if not end and len(chunk) >= MAX_LINE_BYTES:
                end = len(chunk)
            chunk = chunk[:end]
        # Else it has exited, and what it printed last — the traceback, the reason it refused to start — is
        # filed too, finished or not. It used to be dropped here, leaving a stopped card with no cause on it.
        board = copy.deepcopy(self._board.get(algo_id))
        try:
            filed = self._file(algo_id, sup, running, chunk, start, skipped)
        except Exception:
            # Not saved, so not taken: the next round reads the same lines again.
            self._board.pop(algo_id, None)
            if board is not None:
                self._board[algo_id] = board
            raise
        if running:
            self._offsets[algo_id] = taken = start + len(chunk)
            if taken - self._freed.get(algo_id, 0) > 2 * KEEP_OUTPUT_BYTES:
                self._freed[algo_id] = taken - KEEP_OUTPUT_BYTES
                free_beginning(sup.outfile, taken - KEEP_OUTPUT_BYTES)
        else:
            for memory in (self._offsets, self._freed, self._marked):
                memory.pop(algo_id, None)
        return filed

    def _file(self, algo_id: str, sup, running: bool, chunk: bytes, start: int, skipped: int) -> int:
        """File the lines of ``chunk``, which begins at byte ``start`` of the output, and how far that is."""
        keep: list[str] = []
        at = start
        for raw in chunk.split(b"\n"):
            line = ANSI.sub("", raw[:MAX_LINE_BYTES].decode("utf-8", "replace")).strip()
            if line:
                keep += self._filter(algo_id, line)
                if algo_id in self._board:
                    self._board[algo_id].setdefault("at", at)
            at += len(raw) + 1
        if not running:
            keep += self._board.pop(algo_id, {}).get("held", [])
        printed = len(keep)
        if printed > MAX_LINES_PER_POLL:
            keep = _worth_filing(keep)
        rows = [_journal_line(algo_id, redact(line)) for line in keep]
        left_out = printed - len(keep)
        if left_out or skipped:
            unread = f", and {skipped / 1e6:.1f} MB before them was not read at all" if skipped else ""
            rows.insert(0, {"level": "warn", "source": "api", "algo_id": algo_id, "message": (
                f"printed faster than the journal takes lines: {left_out:,} lines of this burst are left out{unread}. "
                f"Orders, trades, warnings and errors are kept before anything else. All of it is in "
                f"{sup.outfile.name} on the server (the last {KEEP_OUTPUT_BYTES // 2 ** 20} MB at least) until the "
                f"program's next start")})
        # All in one save: each line used to wait for the disk by itself, and the figures behind them too. With
        # them, how far that is: a status board not yet complete is read again from its beginning.
        begun = self._board.get(algo_id, {}).get("at", start + len(chunk))
        mark = {"pid": sup.state.pid, "at": begun} if running else None
        if rows:
            self.db.add_events(rows, mark=(read_mark(algo_id), mark))
        elif not running or begun - self._marked.setdefault(algo_id, start) >= MARK_EVERY_BYTES:
            self.db.kv_set(read_mark(algo_id), mark, wait_for_disk=not running)     # hours of nothing but boards
        else:
            return 0
        self._marked[algo_id] = begun
        if any(session_close.EOD_HEADER.search(line) for line in keep):
            self._eod_pending.add(algo_id)
        return len(keep)

    def close_session(self, algo_id: str) -> bool:
        """File the program's printed end of day as the desk's end-of-day record."""
        try:
            report = session_close.refresh(self.db, algo_id, force=True)
        except late.FAILED:                     # the database would not take it: still pending, for the next round
            raise
        except Exception as e:  # the record not updating is no reason to stop following
            self._eod_pending.discard(algo_id)
            self.db.add_event("warn", f"could not file {algo_id}'s end-of-day report: {e}",
                              source="api", algo_id=algo_id)
            return False
        self._eod_pending.discard(algo_id)
        if report:
            self.db.add_event(
                "info", f"end-of-day report filed for {report['session_date']}: "
                f"{report['trades']} trade(s), net Rs {report['net'] or 0:,.2f}",
                source="api", algo_id=algo_id,
            )
        return report is not None

    def backfill_sessions(self) -> int:
        """Every program's last end of day already in the journal, filed once at startup."""
        n = 0
        for algo in self.db.algos():
            if algo.get("kind") == "builtin":
                continue
            try:
                if session_close.refresh(self.db, algo["id"]):
                    n += 1
            except Exception as e:
                late.event(self.db, "warn", f"could not file {algo['id']}'s end-of-day report: {e}",
                           source="api", algo_id=algo["id"])
        return n

    def _filter(self, algo_id: str, line: str) -> list[str]:
        """The lines worth logging, with a periodic status board taken out.

        A board is a border, a banner, a timestamped header line, a second
        border, the body, and a closing border. Reading can start part way
        through one (after an API restart), so a line is only treated as part
        of a board once the board's timestamp line confirms it; the few lines
        seen before that are held, and logged if no confirmation comes.
        """
        board = self._board.get(algo_id)
        if _BORDER.match(line):
            if board is None:
                self._board[algo_id] = {"state": "open", "held": [], "n": 0}
                return []
            if board["state"] == "open":
                # No header since the last border: that one opened nothing.
                self._board[algo_id] = {"state": "open", "held": [], "n": 0}
                return board["held"]
            if board["state"] == "header":
                board["state"] = "body"
                return []
            del self._board[algo_id]  # the closing border
            return []
        if board is None:
            if _STAMP.match(line):
                # Started reading inside a board's header: rejoin it there.
                self._board[algo_id] = {"state": "header", "held": [], "n": 0}
                return []
            return [line]
        if board["state"] == "open":
            if _STAMP.match(line):
                board["state"], board["held"] = "header", []
                return []
            board["held"].append(line)
            if len(board["held"]) > OPEN_LOOKAHEAD:
                del self._board[algo_id]
                return board["held"]
            return []
        board["n"] += 1
        if board["n"] > MAX_BOARD_LINES:
            del self._board[algo_id]
            return [line]
        return []

    def ingest_trades(self) -> int:
        """Carry every program's trade log into the trades table, running or not."""
        return sum(self._book(algo["id"]) for algo in self.db.algos() if algo.get("kind") != "builtin")

    def _book(self, algo_id: str) -> int:
        """Carry one program's trade log into the trades table. Returns the trades added."""
        folder = programs.program_path(algo_id).parent
        if not folder.is_dir():
            return 0
        try:
            n = self.trade_logs.ingest(algo_id, folder)
            self._trade_trouble.pop(algo_id, None)
        except Exception as e:  # a bad file must not stop the follower
            if self._trade_trouble.get(algo_id) != str(e):       # once: this runs every 2 s
                self._trade_trouble[algo_id] = str(e)
                late.event(self.db, "warn", f"could not read {algo_id}'s trade log: {e}", source="api", algo_id=algo_id)
            return 0
        if n:
            self.db.add_event("info", f"{n} trade{'s' if n != 1 else ''} recorded from the program's trade log",
                              source="api", algo_id=algo_id)
        sup = self.fleet.get(algo_id) if self.fleet is not None else None
        if sup is None or not sup.state.running:
            try:
                self.settle_record(algo_id)
            except Exception as e:  # the record staying as it was is no reason to stop
                late.event(self.db, "warn", f"could not update {algo_id}'s last figures: {e}", source="api", algo_id=algo_id)
        return n

    def settle_record(self, algo_id: str) -> bool:
        """Bring a stopped program's last figures past the sale it made on the way out.

        Stop while holding sells, books the trade and exits — with no status
        written after the sale. The record kept showing the trade open and the
        equity at Angel's last mark of it (21 Oct 2026: Rs 55,632.79 and "in a
        position", where the sale left Rs 55,066.78 and flat). The trade log has
        the sale; the record takes its figures, and the day's last equity point
        follows. Returns True when the record was updated.
        """
        key = snapshot_key(algo_id)
        snap = self.db.kv_get(key, None)
        pos = snap.get("position") if isinstance(snap, dict) else None
        if not isinstance(pos, dict):
            return False
        opened = _minute(pos.get("opened_ts"))
        mode = (snap.get("engine") or {}).get("mode")
        trade = next((t for t in self.db.trades(limit=10, algo_id=algo_id)
                      if t.get("exit_ts") and _minute(t.get("entry_ts")) == opened and opened
                      and t.get("strike") == pos.get("strike") and (t.get("side") or "") == pos.get("side")
                      and (mode is None or t.get("mode") == mode)), None)
        acct = snap.get("account") or {}
        start = acct.get("start_equity")
        if trade is None or start is None:
            return False
        equity = trade.get("equity")
        if equity is None:
            if trade.get("net") is None:
                return False
            equity = start + (acct.get("realised_today") or 0.0) + trade["net"]
        equity = round(float(equity), 2)
        day = round(equity - start, 2)
        realised = round((acct.get("realised_today") or 0.0) + (trade.get("gross") or 0.0), 2)
        peak = max(acct.get("peak_equity") or 0.0, equity)
        acct.update(
            equity=equity, day_pl=day, day_pl_pct=round(100 * day / start, 2) if start else 0.0,
            realised_today=realised,
            realised_week=round((acct.get("realised_week") or 0.0) + (trade.get("net") or 0.0), 2),
            peak_equity=peak, drawdown_pct=round(100 * (equity - peak) / peak, 2) if peak else 0.0,
        )
        m = acct.get("money")
        if isinstance(m, dict):
            rec = next((r for r in reversed(money_log(algo_id))
                        if _minute(r.get("entry_ts")) == opened), None)
            day_gross = (rec or {}).get("realised_gross_today")
            day_gross = realised if day_gross is None else float(day_gross)
            from_balance = bool(rec) and str(rec.get("charges_source") or "").startswith("Angel trading balance")
            balance = (rec or {}).get("balance_after")
            m.update(
                day_gross=day_gross, realised_gross=day_gross,
                charges=round(day_gross - day, 2), charges_estimated=not from_balance,
                balance=float(balance) if balance is not None else equity,
                equity=equity, day_net=day,
            )
        snap["position"] = None
        snap["ts"] = _minute(trade["exit_ts"]).replace(" ", "T") + ":00"
        self.db.kv_set(key, snap)
        self.db.add_equity_sample(snap["ts"][:10], equity, realised, peak, day, algo_id=algo_id, mode=mode)
        self.db.add_event(
            "info", f"last figures brought past the sale of {pos.get('tsym') or 'the open trade'} "
            f"at {_minute(trade['exit_ts'])[11:]}: equity Rs {equity:,.2f}, day {day:+,.2f}",
            source="api", algo_id=algo_id,
        )
        return True

    def publish_status(self, algo_id: str, sup) -> bool:
        """Turn the program's own status file into the desk's snapshot.

        Returns True when a new snapshot was published. Never raises: the deck
        showing nothing is better than the follower dying mid-session.
        """
        if sup.program_path is None:
            return False
        try:
            self._note_status_file(algo_id, sup.program_path.parent)
            raw = read_status(sup.program_path.parent, sup.state.pid)
            if raw is None:
                return False
            # A status that does not say when it was written is told from the last one by its file.
            written = raw.get("ts") if status_time(raw) else self._watched.get(algo_id)
            if written == self._status_ts.get(algo_id):
                return False
            if not has_figures(raw):
                # Its last words ("STOPPED", no figures). Published, the missing
                # equity became Rs 0.00 over the session's real closing figures
                # (6 Nov 2026: "Equity ₹0.00" after a +₹3,847.64 day). The last
                # status with figures stays the desk's record of the session.
                self._status_ts[algo_id] = written
                prev = self.db.kv_get(snapshot_key(algo_id), None)
                if isinstance(prev, dict) and prev.get("account"):
                    return False
            algo = self.db.algo(algo_id) or {}
            started = sup.state.started_ts or time.time()
            snap = program_snapshot(
                raw, name=algo.get("name") or algo_id, mode=sup.state.mode,
                pid=sup.state.pid, uptime_sec=time.time() - started,
            )
            self._attach_exit_plan(algo, sup.state.pid, snap)
            self.db.kv_set(snapshot_key(algo_id), snap, wait_for_disk=False)   # replaced in seconds
            self._status_ts[algo_id] = written
            self._status_trouble.pop(algo_id, None)
            try:
                self.ticks.record(algo_id, snap, sup.state.mode, time.time())
            except Exception:  # a research row must never cost the desk its snapshot
                pass
            acct = snap["account"]
            # Only a value the program gave: one that was "not a number" for a moment went down as Rs 0, and
            # the day's last value is what the partners' NAV is worked out from.
            if own_equity(raw) is not None and time.time() - self._sampled.get(algo_id, 0.0) >= EQUITY_SAMPLE_SEC:
                self.db.add_equity_sample(
                    snap["market"]["session_date"], acct["equity"], acct["realised_today"],
                    acct["peak_equity"], acct["day_pl"], algo_id=algo_id,
                    spot=(snap.get("signal") or {}).get("spot"), mode=sup.state.mode,
                    unrealised=(snap.get("position") or {}).get("unrealised"),
                )
                self._sampled[algo_id] = time.time()
            return True
        except Exception as e:
            if self._status_trouble.get(algo_id) != str(e):       # once: it is read every second or two
                self._status_trouble[algo_id] = str(e)
                late.event(self.db, "warn", f"could not read {algo_id}'s status file: {e}",
                           source="api", algo_id=algo_id)
            return False

    RULES_RETRY_SEC = 30.0

    def publish_chain(self, algo_id: str, sup) -> bool:
        """A program's own option chain (``gk50k_chain.json`` beside it), for the chain and flow views.

        Only a program that writes the file (none before v16) publishes one; the desk reads it,
        never asks Angel itself while the market is open. Never raises.
        """
        try:
            from app import chain_flow
            from engine.market_feed import K_CHAIN

            path = sup.program_path.parent / CHAIN_FILE if sup.program_path else None
            if path is None or not path.exists() or time.time() - path.stat().st_mtime > CHAIN_FRESH_SEC:
                return False
            chain = json.loads(path.read_text(encoding="utf-8"))
            # A time that cannot be true is refused: kept, no later chain would ever have been newer.
            if not isinstance(chain, dict) or not chain.get("rows") or not (written := status_time(chain)):
                return False
            if (status_time(self.db.kv_get(K_CHAIN, None) or {}) or "") >= written:
                return False
            chain["publisher"] = algo_id
            self.db.kv_set(K_CHAIN, chain)
            chain_flow.record(self.db, chain)
            return True
        except Exception:
            return False

    def _rule_set(self, algo: dict, pid) -> exit_rules.RuleSet | None:
        """The exit rules the running process printed at startup (else its code's), read once per run."""
        algo_id = algo.get("id") or ""
        hit = self._rules.get(algo_id)
        if hit and hit["pid"] == pid and (hit["final"] or time.time() - hit["at"] < self.RULES_RETRY_SEC):
            return hit["rs"]
        rs, final = None, False
        try:
            # Only this run's startup block counts: an earlier run's would describe older code.
            running = program_config.running_config(self.db, algo_id, since=program_config.run_started(self.fleet, algo_id))
            code = program_config.code_config(self.db, algo) if algo.get("active_version") else None
            values = {**((code or {}).get("values") or {}), **((running or {}).get("values") or {})}
            rs = exit_rules.from_config(values, name="the running program's rules")
            # Final once this run has printed its settings; until then the code's, read again shortly.
            final = rs is not None and running is not None
        except Exception:
            rs = None
        self._rules[algo_id] = {"pid": pid, "rs": rs, "at": time.time(), "final": final}
        return rs

    def _attach_exit_plan(self, algo: dict, pid, snap: dict) -> None:
        """What the exit will do next, worked out from the program's own settings. Display only."""
        pos = snap.get("position")
        if not isinstance(pos, dict) or not pos.get("entry_premium"):
            return
        try:
            rs = self._rule_set(algo, pid)
            if rs is None:
                return
            # With lots bought at two prices the rules go by the first one; the average is what was paid.
            first = pos.get("rule_entry")
            pos["exit_plan"] = exit_rules.plan(rs, float(first or pos["entry_premium"]),
                                               float(pos.get("rule_peak_pct" if first else "peak_pct") or 0.0) / 100.0,
                                               float(pos.get("hold_min") or 0.0),
                                               paid=float(pos["entry_premium"]) if first else None,
                                               floor=(pos.get("added") or {}).get("stop") if first else None)
        except Exception:  # the card going without is better than a status not published
            pos.pop("exit_plan", None)
            return
        try:
            nifty = self._nifty_exits(algo, rs, pos)
            if nifty:
                pos["exit_plan"]["nifty"] = nifty
        except Exception:  # the premium ladder still shows without the index lines
            pass

    def _entry_info(self, algo_id: str, pos: dict) -> dict | None:
        """The open trade's channel (and v20 level) from the program's own ENTER line, read once per trade."""
        key = (algo_id, str(pos.get("opened_ts") or ""), str(pos.get("tsym") or ""))
        hit = self._entries.get(key)
        if hit is not None:
            return hit or None
        info = None
        day = str(pos.get("opened_ts") or "")[:10] or None
        for e in self.db.events(limit=5, algo_id=algo_id, day=day, text="ENTER BUY"):
            got = exit_rules.parse_entry_line(str(e.get("message") or ""))
            if got and got["side"] == pos.get("side") and got["strike"] == pos.get("strike"):
                info = got
                break
        if len(self._entries) > 200:
            self._entries.clear()
        self._entries[key] = info or {}
        return info

    def _nifty_exits(self, algo: dict, rs: exit_rules.RuleSet, pos: dict) -> dict | None:
        """Where NIFTY has to close for the program's index exits to sell the open trade. Display only."""
        if rs.failed_brk_k is None and rs.pday_k is None:
            return None
        info = self._entry_info(algo.get("id") or "", pos)
        if not info:
            return None
        side = pos.get("side")
        spot_entry = float(pos.get("spot_entry") or 0.0)
        move = pos.get("index_move_pts")
        spot = None
        if spot_entry and move is not None:
            spot = spot_entry + float(move) if side == "CE" else spot_entry - float(move)
        iv = None
        try:
            from datetime import date, datetime

            from engine import greeks as G
            g = G.greeks(float(pos.get("rule_entry") or pos["entry_premium"]), spot_entry, float(pos["strike"]),
                         G.years_to_expiry(datetime.fromisoformat(str(pos["opened_ts"])),
                                           date.fromisoformat(str(pos["expiry"])[:10])), side)
            iv = g.iv if g is not None else None
        except Exception:
            iv = None
        lines = exit_rules.nifty_lines(side, spot, info["chan_hi"], info["chan_lo"], iv,
                                       float(pos.get("hold_min") or 0.0), rs.failed_brk_k,
                                       info.get("pday_lv") if rs.pday_k is not None else None,
                                       info.get("pday_buf"), rs.pday_min_held)
        if not lines:
            return None
        armed = [x for x in lines if x["armed"] and x["room"] is not None]
        nearest = min(armed, key=lambda x: x["room"])["key"] if armed else None
        return {"spot": round(spot, 1) if spot else None, "entry_iv": round(iv, 4) if iv else None,
                "lines": lines, "nearest": nearest}

    def _briefly(self, work, *args):
        """One piece of a round, on a worker thread."""
        with self.db.brief(ROUND_WAIT_SEC):
            return work(*args)

    async def start(self) -> None:
        try:
            await asyncio.to_thread(self._briefly, self.backfill_sessions)
        except Exception as e:  # a bad record must not keep the follower from starting
            late.event(self.db, "warn", f"end-of-day backfill: {e}", source="api")
        try:
            await asyncio.to_thread(self._briefly, self.pump)      # what was printed while the API was down
        except Exception as e:                      # read again by the loop
            await asyncio.to_thread(late.event, self.db, "warn", f"program output follower: {e}", source="api")
        self._task = asyncio.create_task(self._loop(), name="meridian-program-output")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    def _note_status_file(self, algo_id: str, folder) -> None:
        """Remember which status file a program writes and how it stood when read: stat first, read
        after, so what is read is never older than what is remembered."""
        path = find_status_file(folder)
        watched = dict(self._watched)
        try:
            st = os.stat(path) if path is not None else None
        except OSError:
            st = None
        if st is None:
            watched.pop(algo_id, None)
        else:
            watched[algo_id] = (str(path), (st.st_ino, st.st_size, st.st_mtime_ns))
        self._watched = watched

    @staticmethod
    def _writes_to(sup) -> set[str]:
        """Where a running program writes: the folder of its status file, and the file its output goes to."""
        if sup.program_path is None:
            return set()
        return {str(p) for p in (sup.program_path.parent, sup.outfile) if p.exists()}

    def _keep_watching(self, live: set[str], written_to: set[str] | None = None) -> None:
        self._live, self._written_to = frozenset(live), frozenset(written_to or ())
        if any(a not in live for a in self._watched):
            self._watched = {a: v for a, v in self._watched.items() if a in live}

    def status_files_changed(self) -> bool:
        """Whether a running program's status file changed since it was last read: one stat() each.
        Cheap enough for the event loop; a file that cannot be looked at counts as changed."""
        for path, seen in self._watched.values():
            try:
                st = os.stat(path)
            except OSError:
                return True
            if (st.st_ino, st.st_size, st.st_mtime_ns) != seen:
                return True
        return False

    def publish_statuses(self) -> int:
        """The fast round: only the running programs' status files. Returns snapshots published."""
        published = 0
        live: set[str] = set()
        written_to: set[str] = set()
        for algo_id, sup in self.fleet.all().items():
            if sup.state.running and sup.is_program(sup.state.pid):
                live.add(algo_id)
                written_to |= self._writes_to(sup)
                published += bool(self.publish_status(algo_id, sup))
        self._keep_watching(live, written_to)
        return published

    def _heard(self, path: str, name: str, finished: bool) -> None:
        """The kernel's report of a write by a running program. Only the first of its kind since the last
        look wakes the loop: a program that prints without end must not keep waking it."""
        lost = not path                                   # reports were dropped: anything may have been written
        status = lost or is_status_file(name)
        printed = lost or not name                        # its output file, which is followed by itself
        # Only once the program is done writing it: half a row read as a trade would be booked for good.
        traded = finished and is_trade_log(name)
        if ((status and not self._status_written) or (printed and not self._printed)
                or (traded and not self._traded)):
            self._wake.set()
        self._status_written |= status
        self._printed |= printed
        self._traded |= traded

    async def _loop(self) -> None:
        # One loop, one worker thread at a time: everything (the status included) every POLL_SECONDS, and in
        # between a status, a trade and a line as soon as they are written. A status already published is not
        # published again. Two loops would race on the same state.
        self._wake = asyncio.Event()
        reports = FileWatch(self._heard)
        reported = False                    # whether the kernel is reporting what the running programs write
        pumped = read = filed = float("-inf")
        try:
            while True:
                again = False               # something was done: look again in a moment, whatever is reported
                self._wake.clear()          # a report from here on cuts the rest short
                try:
                    now = time.monotonic()
                    if now - pumped >= POLL_SECONDS:
                        pumped = read = filed = now
                        self._status_written = self._traded = self._printed = False
                        again = True
                        await asyncio.to_thread(self._briefly, self.pump)
                    elif self._live:
                        if (self._status_written or self.status_files_changed()
                                or (not reported and now - read >= STATUS_READ_SECONDS)):
                            read = now
                            self._status_written = False
                            again = True
                            await asyncio.to_thread(self._briefly, self.publish_statuses)
                        if (self._printed or self._traded) and now - filed >= LINES_GAP_SECONDS:
                            filed = now
                            traded, self._traded, self._printed = self._traded, False, False
                            again = True
                            await asyncio.to_thread(self._briefly, self.file_new_lines, traded)
                except Exception as e:  # following output must never take the API down
                    # late: with the database refusing, reporting it failed too, and that ended this loop: no
                    # figure, trade, line or alert came from a running program until the API was restarted.
                    await asyncio.to_thread(late.event, self.db, "warn", f"program output follower: {e}", source="api")
                reported = bool(self._live and self._written_to) and reports.follow(self._written_to)
                now = time.monotonic()
                due = pumped + POLL_SECONDS - now
                if not self._live:
                    # No program running, so no status to look at: rest until the next round, which is also how
                    # a program that has just started is found (it signs in for seconds before its first status).
                    # Checking every STATUS_POLL_SECONDS, and reading on a worker thread every STATUS_READ_SECONDS,
                    # with nothing running cost about 300 ms of CPU a minute (measured 21 Dec 2026): every evening,
                    # night and weekend.
                    reports.follow(())
                    await asyncio.sleep(max(STATUS_POLL_SECONDS, due))
                elif again or not reported:
                    await asyncio.sleep(STATUS_POLL_SECONDS)
                else:
                    if self._printed or self._traded:
                        due = min(due, filed + LINES_GAP_SECONDS - now)
                    with contextlib.suppress(asyncio.TimeoutError):
                        await asyncio.wait_for(self._wake.wait(), timeout=max(0.001, min(due, QUIET_POLL_SECONDS)))
        finally:
            reports.close()
