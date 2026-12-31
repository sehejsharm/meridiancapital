"""Engine process lifecycle.

The engine runs as a detached child in its own session, so restarting or
redeploying the API never kills a process that is holding a live position. A new
API process re-adopts a running engine through the pidfile instead of starting a
second one, and refuses to start an engine while another is alive.
"""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from datetime import time as clock_time
from pathlib import Path

from app import child_env, known_secrets, late
from app.config import settings
from app.program_output import read_mark, redact
from engine.clock import IST, now_ist
from engine.config import DATA_DIR
from shared.db import K_MODE, Database

DEFAULT_ALGO = "gk50k"
log = logging.getLogger("meridian.supervisor")


def pidfile_for(algo_id: str) -> Path:
    """The built-in keeps the original path so an engine that was already
    running when this upgrade landed is still adopted rather than orphaned."""
    if algo_id == DEFAULT_ALGO:
        return DATA_DIR / "engine.pid"
    return DATA_DIR / f"engine-{algo_id}.pid"


def outfile_for(algo_id: str) -> Path:
    """Where this algorithm's engine writes stdout and stderr."""
    return DATA_DIR / f"engine-{algo_id}.out"


STOP_GRACE_SEC = 25.0
# A program squares off on Ctrl-C before it exits: cancel its resting exit
# orders, confirm, sell, book. On a slow broker day that takes longer than an
# engine's shutdown, and cutting it short with SIGTERM leaves the trade open
# with nothing watching it. 75 s was too short: against a broker that answers
# late or not at all, the program needed up to 104 s to finish its sale.
PROGRAM_STOP_GRACE_SEC = 150.0
# After SIGTERM, before SIGKILL (which only a forced stop sends).
TERM_GRACE_SEC = 15.0
# When a run whose end nobody saw is taken to have ended, at the latest.
SESSION_OVER = clock_time(15, 30)
# How long a program just started may take to print its first line before it is told to stop all the same.
YOUNG_SEC = 5.0
# How often what the disk would not take (the pid file, the day's hold) is written again.
UNSAVED_AGAIN_SEC = 5.0
OUTPUT_TAIL_LINES = 20
OUTPUT_TAIL_BYTES = 8192


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _mode_told(pid: int) -> str | None:
    """Paper or live, as _start() told the process in its environment. None when that cannot be read."""
    try:
        told = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
    except OSError:
        return None
    mode = next((v[len(b"MERIDIAN_TRADING_MODE="):] for v in told if v.startswith(b"MERIDIAN_TRADING_MODE=")), b"")
    return mode.decode() if mode in (b"paper", b"live") else None


def _tail(path: Path, max_bytes: int = OUTPUT_TAIL_BYTES, max_lines: int = OUTPUT_TAIL_LINES) -> list[str]:
    """The last few lines the engine wrote, for a crash that never reached the
    event log. Reads from the end so a long-running engine's output costs the
    same as a short one's. Shown to every account, so blanked like the journal:
    a crash in a login prints what it logged in with."""
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            raw = fh.read()
    except OSError:
        return []
    text = raw.decode("utf-8", "replace")
    if size > max_bytes:
        # The read started mid-line; that fragment is not a line.
        _, _, text = text.partition("\n")
    return [redact(line) for line in text.splitlines() if line.strip()][-max_lines:]


def _cmdline(pid: int) -> str:
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode()
    except OSError:
        return ""


def _is_engine(pid: int) -> bool:
    """Guard against a recycled PID belonging to some unrelated process.

    A standalone program counts too: without this, an API restart would not
    recognise a running program, and the scheduler would start a second copy
    of it trading the same account.
    """
    from app.programs import is_program_cmdline

    cmdline = _cmdline(pid)
    return "engine.runner" in cmdline or is_program_cmdline(cmdline)



class StagingOnly(ValueError):
    """Real money was asked of a staging copy (MERIDIAN_STAGING=1): it runs paper only."""

    def __init__(self) -> None:
        super().__init__("this is the staging copy of the desk: it runs on paper only and cannot trade real money")


# The scheduler looks every 15 s, so a start whose wait is over follows within that.
RESTART_OVERDUE_SEC = 20.0


@dataclass
class SupervisorState:
    running: bool = False
    pid: int | None = None
    mode: str = "paper"
    started_ts: float | None = None
    run_id: int | None = None
    last_exit_code: int | None = None
    last_stop_reason: str = ""
    restarts_this_session: int = 0
    adopted: bool = False
    last_start_error: str = ""
    last_exit_ts: float | None = None
    blocked_until: float = 0.0     # when the scheduler may start it again after a crash; a person's Start never waits
    # The last crash: already counted, and past the session's budget (``Supervisor.note_crash``).
    crash_noted: bool = False
    gave_up: bool = False
    manual_override: bool = False  # operator stopped it; scheduler must not restart
    stdout_tail: list[str] = field(default_factory=list)
    # Why a stop was asked for, until the process is gone: the run's record then
    # says the exit was requested, so a signal's exit code is not read as a crash.
    stop_requested: str = ""


@dataclass
class _Stop:
    """One stop in hand. Whoever asks again meanwhile waits for this one."""

    pid: int
    force: bool = False
    done: threading.Event = field(default_factory=threading.Event)
    result: dict | None = None


class Supervisor:
    def __init__(
        self,
        db: Database,
        algo_id: str = DEFAULT_ALGO,
        mode_provider=None,
        strategy_path: Path | None = None,
    ):
        self.algo_id = algo_id
        self.pidfile = pidfile_for(algo_id)
        self.outfile = outfile_for(algo_id)
        # How this algorithm's paper/live mode is decided. The built-in reads
        # the operator setting in kv; uploaded algorithms carry their own.
        self._mode_provider = mode_provider
        self.strategy_path = strategy_path
        # Set when this algorithm is a standalone program rather than a
        # strategy module: its path, and the arguments that select each mode.
        self.program_path: Path | None = None
        self.program_args: dict[str, list[str]] = {}
        # Held for the short steps that change what is running, never while waiting for a process to go: requests,
        # the scheduler and the live feed all reach this object from their own threads. Without it two starts at
        # once each found nothing running and each started a copy, on one Angel account.
        self._lock = threading.RLock()
        self._stop_lock = threading.Lock()
        self._stop: _Stop | None = None
        # The process last told to stop: {"pid", "ts"} and, once SIGTERM has gone too, "term". Also in the database.
        self._asked: dict = {}
        # What is in memory and not on the disk yet, because the disk or the database refused it (_save()).
        self._unsaved: set[str] = set()
        self._tried_at = 0.0
        self._save_lock = threading.Lock()
        self._init(db)

    def _init(self, db: Database):
        self.db = db
        self.proc: subprocess.Popen | None = None
        self.state = SupervisorState(mode=self.desired_mode())
        self.state.manual_override = self.db.kv_get(self._hold_key, None) == now_ist().date().isoformat()
        self._settle_runs(self.adopt())

    # ── mode ─────────────────────────────────────────────────────────────────
    def desired_mode(self) -> str:
        if settings.staging:
            # A staging copy never trades real money, whatever its records say.
            return "paper"
        if self._mode_provider is not None:
            return "live" if self._mode_provider() == "live" else "paper"
        return self._stored_mode()

    def _stored_mode(self) -> str:
        """The algorithm's own record is the one source of truth for its mode.

        The built-in used to read a separate global setting while the run
        dialog wrote the record, so choosing real money for it started the
        engine on paper. The global setting now only mirrors the built-in's
        record, and is read only where no record exists yet.
        """
        algo = self.db.algo(self.algo_id)
        mode = (algo or {}).get("mode") or self.db.kv_get(K_MODE, settings.default_mode)
        return "live" if mode == "live" else "paper"

    def set_mode(self, mode: str) -> None:
        if mode not in ("paper", "live"):
            raise ValueError("mode must be 'paper' or 'live'")
        if mode == "live" and settings.staging:
            raise StagingOnly()
        if self.db.algo(self.algo_id):
            self.db.set_algo_fields(self.algo_id, mode=mode)
        if self.algo_id == DEFAULT_ALGO:
            self.db.kv_set(K_MODE, mode)
        if not self.state.running:              # a running one holds the mode it was started in
            self.state.mode = mode

    # ── the operator's stop, for the rest of the day ─────────────────────────
    @property
    def _hold_key(self) -> str:
        return f"stopped_for_today:{self.algo_id}"

    def hold_for_today(self, held: bool = True) -> None:
        """Keep the scheduler from bringing this back today, or let it. Written down: "off for today" used to
        live in memory only, so an API restart later that day started the program again."""
        was, self.state.manual_override = self.state.manual_override, held
        if held or was:
            self._save("hold")

    # ── what an API that starts again needs to know ──────────────────────────
    def _save(self, what: str) -> None:
        """Write down one thing this memory already goes by. Never raises: with the disk full or the database
        held by something else, a stop is still given and a program that runs is still known to run, and
        refresh() writes it down as soon as there is room (UNSAVED_AGAIN_SEC)."""
        with self._save_lock:                   # what is written is what holds now, never what held before
            try:
                with late.trying(self.db):
                    if what == "hold":
                        held = self.state.manual_override
                        self.db.kv_set(self._hold_key, now_ist().date().isoformat() if held else None)
                    elif what == "asked":
                        self.db.kv_set(self._asked_key, self._asked or None)
                    elif self.state.running and self.state.pid:            # "pid"
                        self.pidfile.write_text(str(self.state.pid))
                self._unsaved.discard(what)
            except late.FAILED as e:
                self._unsaved.add(what)
                self._tried_at = time.time()
                log.error("%s: the %s could not be saved (%s); trying again", self.algo_id, what, e)

    # ── discovery ────────────────────────────────────────────────────────────
    def adopt(self) -> int | None:
        """Take over the program that was running when the API stopped. Returns its pid when it is gone."""
        if not self.pidfile.exists():
            return None
        try:
            pid = int(self.pidfile.read_text().strip())
        except (ValueError, OSError):
            self.pidfile.unlink(missing_ok=True)
            return None
        self._asked = self.db.kv_get(self._asked_key, None) or {}
        if _alive(pid) and _is_engine(pid):
            self.state.running = True
            self.state.pid = pid
            self.state.adopted = True
            self.state.started_ts = self.pidfile.stat().st_mtime
            # What it was told when it started, not what its record says now: that may have been changed since,
            # or come from a backup.
            self.state.mode = _mode_told(pid) or self.state.mode
            # A standalone program keeps its status file and trade log beside
            # itself. Without its path the follower cannot read them, and the
            # deck froze for the rest of the session after an API restart while
            # the program went on trading.
            from app.programs import is_program_cmdline, program_path

            cmdline = _cmdline(pid)
            if self.program_path is None and is_program_cmdline(cmdline):
                path = program_path(self.algo_id)
                if str(path) in cmdline:
                    self.program_path = path
            late.event(
                self.db, "info", f"API adopted running engine pid {pid}", source="supervisor",
                algo_id=self.algo_id,
            )
            return None
        self.pidfile.unlink(missing_ok=True)
        return pid

    def _settle_runs(self, gone: int | None) -> None:
        """What is on record as running when the API starts. The run of the program taken over is taken over too, so
        that it gets its end; every other is over, and ``gone`` is the one that ended meanwhile, which is said.

        A run left without an end counted as running ever since: in the uptime, and every later day as one of the
        full paper sessions a version needs before real money."""
        said = "it ended while the API was down"
        if gone is not None:
            self._say_ended(gone, None, self._requested(gone) + said)
        try:
            runs = self.db.open_runs(self.algo_id)
        except late.FAILED:
            return
        for r in runs:
            if self.state.run_id is None and r["pid"] == self.state.pid:
                self.state.run_id = r["id"]
                continue
            begun = datetime.fromisoformat(str(r["started_ts"])[:19])
            end = datetime.combine(begun.date(), SESSION_OVER)        # the scheduler lets none run longer
            why = "its end was not recorded"
            if r["pid"] == gone:
                gone, why = None, self._requested(r["pid"]) + said
                with contextlib.suppress(OSError):                    # its last output
                    end = datetime.fromtimestamp(self.outfile.stat().st_mtime, IST).replace(tzinfo=None)
            elif r["next_ts"]:
                end = min(end, datetime.fromisoformat(str(r["next_ts"])[:19]))
            late.end_run(self.db, r["id"], None, why, at=max(begun, end).isoformat(timespec="seconds"))

    def _requested(self, pid: int | None) -> str:
        """How the record of a run begins when the program had been told to stop: never read as a crash."""
        asked = self.state.stop_requested or ("before the API restarted" if self._asked.get("pid") == pid else "")
        return f"stopped on request ({asked}); " if asked else ""

    def refresh(self) -> None:
        """Reap the child or notice an adopted engine has gone."""
        if self._unsaved and time.time() - self._tried_at >= UNSAVED_AGAIN_SEC:
            for what in list(self._unsaved):
                self._save(what)
        if not self.state.running:
            return
        with self._lock:
            if not self.state.running:
                return
            if self.proc is not None:
                code = self.proc.poll()
                if code is None:
                    return
                self._mark_stopped(code, "process exited")
                return
            if self.state.pid and not (_alive(self.state.pid) and _is_engine(self.state.pid)):
                self._mark_stopped(None, "it was gone, and the API has been restarted since its start")

    def _mark_stopped(self, code: int | None, reason: str) -> None:
        pid, run_id = self.state.pid, self.state.run_id
        reason = self._requested(pid) + reason
        self.state.stop_requested = ""
        # What is known first, then what is written down about it: with the disk full the record failed here,
        # and a program that had gone was still shown running, with every status an error.
        self.state.running = False
        self.state.pid = None
        self.state.last_exit_code = code
        self.state.last_exit_ts = time.time()
        self.state.crash_noted = self.state.gave_up = False
        self.state.last_stop_reason = reason
        self.state.run_id = None
        self.proc = None
        with contextlib.suppress(OSError):
            self.pidfile.unlink(missing_ok=True)
        self._unsaved.discard("pid")
        if run_id:
            late.end_run(self.db, run_id, code, reason)
        with contextlib.suppress(*late.FAILED), late.trying(self.db):
            self.db.expire_stale_commands(self.algo_id)
        self._say_ended(pid, code, reason)

    def _say_ended(self, pid: int | None, code: int | None, reason: str) -> None:
        """The journal's line. How a program ended is known only to the API that started it: without that, and
        without a stop it had been told of, it is treated as an error. It used to pass without an alert."""
        bad = code != 0 and not (code is None and reason.startswith("stopped on request"))
        if bad:
            from app.programs import program_path

            known_secrets.of_program(self.program_path or program_path(self.algo_id))
        self.state.stdout_tail = _tail(self.outfile) if bad else []
        # The last line of a traceback is the exception itself, which is the one
        # line an operator needs to see without opening a shell on the box.
        cause = f" — last output: {self.state.stdout_tail[-1][:300]}" if self.state.stdout_tail else ""
        late.event(
            self.db, "error" if bad else "info",
            f"engine stopped (pid {pid}, exit {'unknown' if code is None else code}): {reason}{cause}",
            source="supervisor", algo_id=self.algo_id,
        )

    # ── start / stop ─────────────────────────────────────────────────────────
    def start(self, trigger: str = "manual") -> dict:
        with self._lock:
            return self._start(trigger)

    def _start(self, trigger: str) -> dict:
        self.refresh()
        if self.state.running:
            return {"ok": False, "detail": f"engine already running (pid {self.state.pid})"}

        mode = self.desired_mode()
        # Everything the program had before, minus the API's own secrets (the
        # dashboard's signing key, PIN hash, relay and backup secrets): it never
        # needed them. Broker credentials are untouched.
        try:
            env = child_env.for_program(algo_id=self.algo_id)
        except child_env.LoginIncomplete as e:
            self.state.last_start_error = str(e)
            return {"ok": False, "detail": f"not started: {e}"}
        env["MERIDIAN_TRADING_MODE"] = mode
        env["PYTHONUNBUFFERED"] = "1"
        python = settings.python_bin or sys.executable
        cwd = str(settings.backend_dir)
        quick = False
        if self.program_path is not None:
            # A complete program, run as it would be by hand, told its mode.
            cmd = [python, "-u", str(self.program_path), *self.program_args.get(mode, [])]
            if quick := child_env.on_angel_line(mode, settings.angel_line):
                env = child_env.with_angel_line(env, self.program_path.parent)
            known_secrets.of_program(self.program_path)    # before its first line can reach the journal or a phone
            cwd = str(self.program_path.parent)
        else:
            cmd = [python, "-m", "engine.runner", "--mode", mode, "--algo", self.algo_id]
            if self.strategy_path is not None:
                cmd += ["--strategy", str(self.strategy_path)]
        env["MERIDIAN_ALGO_ID"] = self.algo_id
        # Asked of the disk before anything runs. A program whose run cannot be written down is not started:
        # it would trade without a journal, and an API that started again would not know it and start another.
        self._asked = {}                           # a recycled pid must not look like one already told to stop
        try:
            with self.db.brief(late.WAIT_SEC):
                self.db.kv_set(self._asked_key, None)
                if self.program_path is not None:
                    self.db.kv_set(read_mark(self.algo_id), {"pid": None, "at": 0})
        except late.FAILED as e:
            self.state.last_start_error = f"the server cannot write to its database ({e})"
            late.event(self.db, "error", f"engine not started: {self.state.last_start_error}", source="supervisor",
                       algo_id=self.algo_id)
            return {"ok": False, "detail": f"not started: {self.state.last_start_error}. Is its disk full?"}
        # An engine that dies before telemetry is up — a bad credential, a
        # failed import — writes its only explanation to stderr. Discarding it
        # leaves a crash loop with no cause anywhere, so it goes to a file that
        # is truncated per start and read back when the process exits.
        try:
            out = self.outfile.open("wb")
        except OSError as e:
            late.event(
                self.db, "warn", f"cannot write {self.outfile} ({e}) — engine output will be discarded",
                source="supervisor", algo_id=self.algo_id,
            )
            out = None

        try:
            proc = subprocess.Popen(
                cmd,
                cwd=cwd,
                env=env,
                stdout=out or subprocess.DEVNULL,
                stderr=subprocess.STDOUT if out else subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as e:
            self.state.last_start_error = str(e)
            late.event(self.db, "error", f"engine start failed: {e}", source="supervisor", algo_id=self.algo_id)
            return {"ok": False, "detail": f"spawn failed: {e}"}
        finally:
            # The child holds its own duplicate of the descriptor; this one has
            # to go or every restart leaks a file handle.
            if out is not None:
                out.close()

        # It runs from here on, so it is known before anything is written down: nothing below may raise.
        self.proc = proc
        self.state.running = True
        self.state.pid = proc.pid
        self.state.mode = mode
        self.state.adopted = False
        self.state.started_ts = time.time()
        self.state.last_start_error = ""
        if trigger != "schedule":
            self.state.restarts_this_session = 0   # a person has looked at it: a fresh budget
        self.state.stop_requested = ""
        self.state.run_id = None
        self._save("pid")
        self.hold_for_today(False)
        with contextlib.suppress(*late.FAILED), late.trying(self.db):
            self.state.run_id = self.db.start_run(proc.pid, mode, trigger, algo_id=self.algo_id,
                                                  version_id=getattr(self, "version_id", None))
        late.event(
            self.db, "ok", f"engine started in {mode.upper()} mode (pid {proc.pid}, trigger {trigger}"
                           + (", quick line to Angel)" if quick else ")")
                           + (" with its own Angel login" if child_env.login_of(self.algo_id) == "own" else ""),
            source="supervisor", algo_id=self.algo_id,
        )
        return {"ok": True, "pid": proc.pid, "mode": mode}

    @property
    def _asked_key(self) -> str:
        return f"stop_asked:{self.algo_id}"

    def stop(self, reason: str = "manual", force: bool = False, trigger: str = "manual") -> dict:
        """Stop the process and wait for it to end.

        A process that is already being stopped is never signalled again: a
        program told to stop is selling, and a second Ctrl-C landing in the
        middle of that sale killed it with the trade open and its resting stop
        cancelled. Stop pressed twice, Emergency stop after Stop, and the
        session's end during a Stop all did exactly that. Each now waits for
        the stop in hand and gets its answer.
        """
        self.refresh()
        pid = self.state.pid
        if not self.state.running or not pid:
            return {"ok": True, "detail": "engine was not running"}

        with self._stop_lock:
            stop = self._stop if self._stop is not None and self._stop.pid == pid else None
            joined = stop is not None
            if stop is None:
                stop = self._stop = _Stop(pid)
            stop.force = stop.force or force
        if joined:
            late.event(
                self.db, "info", f"already being stopped (pid {pid}) — asked again ({reason}); waiting for it, "
                                 f"not interrupting it", source="supervisor", algo_id=self.algo_id,
            )
            stop.done.wait(PROGRAM_STOP_GRACE_SEC + 60)
            return dict(stop.result or {"ok": False, "detail": "still stopping"})
        try:
            stop.result = self._stop_process(stop, reason, trigger)
            return dict(stop.result)
        finally:
            with self._stop_lock:
                self._stop = None
            stop.done.set()

    def _asked_before(self) -> dict:
        """What the database says was last told to stop. adopt() has read it too, so one that can no longer be read
        (damaged) does not hold up a stop."""
        with contextlib.suppress(*late.FAILED):
            return self.db.kv_get(self._asked_key, None) or {}
        return {}

    def _gone_by(self, deadline: float) -> bool:
        """Waits for the program to end, and says so the moment it has. Only looks: what it was told, and how long it
        has, are the caller's. Every 20 ms at first, for one without a trade is gone within that; it used to be every
        half second, so "stopped" came up to half a second after the end."""
        often = time.time() + 5.0
        while (now := time.time()) < deadline:
            time.sleep(0.02 if now < often else 0.5)
            self.refresh()
            if not self.state.running:
                return True
        return False

    def _stop_process(self, stop: _Stop, reason: str, trigger: str) -> dict:
        pid = stop.pid
        live = self.state.mode == "live"
        grace = STOP_GRACE_SEC
        self.state.stop_requested = str(reason or "stop")[:120]
        if self.is_program(pid):
            grace = PROGRAM_STOP_GRACE_SEC
            asked = self._asked if self._asked.get("pid") == pid else self._asked_before()
            if asked.get("pid") == pid:
                # Told before this API started, or by a stop that ran out of
                # time: it knows. Only what is left of its time is waited out.
                self._asked = asked
                grace = 0.0 if asked.get("term") else max(5.0, grace - (time.time() - float(asked.get("ts") or 0)))
                late.event(
                    self.db, "info", f"program (pid {pid}) was already told to stop — waiting for it, not interrupting it "
                            f"— {reason}", source="supervisor", algo_id=self.algo_id,
                )
            else:
                # A program never reads the engine's command queue. SIGINT is the
                # Ctrl-C a program is written to handle — it saves its state and
                # reports before exiting — so it gets that first. Told before
                # anything is written down: a busy database must not hold up a stop.
                self._let_it_come_up()
                try:
                    os.kill(pid, signal.SIGINT)
                except ProcessLookupError:
                    self._mark_stopped(None, "already gone")
                    return {"ok": True, "detail": "program already gone"}
                self._asked = {"pid": pid, "ts": time.time()}
                self._save("asked")
                late.event(
                    self.db, "info", f"stopping program (pid {pid}) with SIGINT — {reason}",
                    source="supervisor", algo_id=self.algo_id,
                )
        else:
            force = stop.force
            self.db.enqueue_command("stop", {"reason": reason, "force": force}, issued_by=trigger)
        if self._gone_by(time.time() + grace):
            return {"ok": True, "detail": "engine stopped gracefully"}

        if not (self._asked.get("pid") == pid and self._asked.get("term")):
            late.event(
                self.db, "warn", f"engine did not stop within {grace:.0f}s — sending SIGTERM",
                source="supervisor", algo_id=self.algo_id,
            )
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                self._mark_stopped(None, "already gone")
                return {"ok": True, "detail": "engine already gone"}
            now = time.time()
            self._asked = {"pid": pid, "ts": self._asked.get("ts") if self._asked.get("pid") == pid else now, "term": now}
            self._save("asked")
            if self._gone_by(now + TERM_GRACE_SEC):
                return self._cut_off(pid, live, "engine stopped after SIGTERM")

        if stop.force:
            late.event(self.db, "error", f"engine unresponsive — SIGKILL pid {pid}", source="supervisor", algo_id=self.algo_id)
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            time.sleep(1.0)
            self.refresh()
            return self._cut_off(pid, live, "engine killed")
        return {"ok": False, "detail": "it has not stopped yet. If it still holds a trade in a minute, close that "
                                       "trade in the Angel One app, then use Emergency stop"}

    def _let_it_come_up(self) -> None:
        """Waits until a program just started has printed something, YOUNG_SEC after its launch at most. While Python
        loads itself and the program's libraries it can swallow a Ctrl-C (7 of 4,800 sent within 0.12 s of a launch),
        and it gets only one: the program then traded on, never told, until it was cut off."""
        with contextlib.suppress(OSError):
            while 0 <= time.time() - (self.state.started_ts or 0) < YOUNG_SEC and not self.outfile.stat().st_size:
                time.sleep(0.05)

    def _cut_off(self, pid: int, live: bool, detail: str) -> dict:
        """It is down, but it was made to go. With real money, what it held may
        not be sold, and "stopped" on its own would say the opposite."""
        if not live:
            return {"ok": True, "detail": detail}
        risk = "A trade may still be open: check the Angel One app now."
        late.event(self.db, "critical", f"the program (pid {pid}) WAS CUT OFF before it finished stopping. {risk}",
                   source="supervisor", algo_id=self.algo_id)
        return {"ok": True, "cut_off": True, "detail": f"It did not finish stopping in time and was cut off. {risk}"}

    @property
    def stopping(self) -> dict | None:
        """The stop under way, for the card: since when and why."""
        if not self.state.running or self._asked.get("pid") != self.state.pid:
            return None
        return {"since": round(float(self._asked.get("ts") or 0), 1), "reason": self.state.stop_requested}

    def is_program(self, pid: int | None = None) -> bool:
        if self.program_path is not None:
            return True
        from app.programs import is_program_cmdline

        return bool(pid) and is_program_cmdline(_cmdline(pid))

    def note_crash(self) -> bool:
        """Count the last crash, once: a wait before the next start, or no start with the session's budget used up.
        True if it had not been counted yet."""
        s = self.state
        if s.crash_noted:
            return False
        s.crash_noted = True
        s.gave_up = s.restarts_this_session >= settings.max_restarts_per_session
        if not s.gave_up:
            s.restarts_this_session += 1
            s.blocked_until = time.time() + settings.restart_backoff_sec
        return True

    def restart_due(self) -> bool:
        """Whether the scheduler is about to start it again after a crash. False once that is overdue."""
        s = self.state
        return (settings.restart_after_crash and s.crash_noted and not s.gave_up and not s.running
                and not s.manual_override and time.time() < s.blocked_until + RESTART_OVERDUE_SEC)

    def new_session(self) -> None:
        """Outside the session window: today's crashes do not count tomorrow, and nor does how today's stop ended."""
        s = self.state
        s.restarts_this_session, s.blocked_until, s.crash_noted, s.gave_up = 0, 0.0, True, False

    def snapshot(self) -> dict:
        self.refresh()
        s = self.state
        return {
            "running": s.running,
            "pid": s.pid,
            "mode": s.mode,
            "adopted": s.adopted,
            "uptime_sec": round(time.time() - s.started_ts, 1) if (s.running and s.started_ts) else None,
            "last_exit_code": s.last_exit_code,
            "last_stop_reason": s.last_stop_reason,
            "restarts_this_session": s.restarts_this_session,
            "manual_override": s.manual_override,
            "last_start_error": s.last_start_error,
            "last_output": list(s.stdout_tail),
            "stopping": self.stopping,
            "kind": "program" if self.is_program(s.pid) else "engine",
        }
