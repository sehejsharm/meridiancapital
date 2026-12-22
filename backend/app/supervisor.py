"""Engine process lifecycle.

The engine runs as a detached child in its own session, so restarting or
redeploying the API never kills a process that is holding a live position. A new
API process re-adopts a running engine through the pidfile instead of starting a
second one, and refuses to start an engine while another is alive.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app import child_env
from app.config import settings
from app.program_output import redact
from engine.clock import now_ist
from engine.config import DATA_DIR
from shared.db import K_MODE, Database, snapshot_key

DEFAULT_ALGO = "gk50k"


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
# engine's shutdown, and cutting it short with SIGTERM would leave the booking
# half done.
PROGRAM_STOP_GRACE_SEC = 75.0
# After SIGTERM, before SIGKILL (which only a forced stop sends).
TERM_GRACE_SEC = 15.0
KILL_GRACE_SEC = 5.0
STOP_POLL_SEC = 0.5
HELD_NOTHING = "holding nothing"      # what app/notify.py tells a quiet end from an urgent one by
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


def _ist(epoch: float) -> str:
    return (datetime.fromtimestamp(epoch, timezone.utc).replace(tzinfo=None)
            + timedelta(hours=5, minutes=30)).isoformat(timespec="seconds")


def _boot_time() -> float | None:
    """When this machine started, or None if it does not say."""
    try:
        with open("/proc/uptime", encoding="utf-8") as f:
            return time.time() - float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def _tail(path: Path, max_bytes: int = OUTPUT_TAIL_BYTES, max_lines: int = OUTPUT_TAIL_LINES) -> list[str]:
    """The last few lines the engine wrote, for a crash that never reached the
    event log. Reads from the end so a long-running engine's output costs the
    same as a short one's."""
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
    return [line for line in text.splitlines() if line.strip()][-max_lines:]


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


@dataclass
class StopUnderWay:
    """One stop, shared by everyone who asks for it while it lasts.

    A program gets one Ctrl-C per stop. Its handler cancels the stop order at the exchange and then sells, so a
    second Ctrl-C lands inside the sale and ends the program there: the trade open and nothing resting at the
    broker. Whoever asks later waits with the first caller; each step up (SIGTERM, SIGKILL) is taken once.
    """
    pid: int
    asked_ts: float
    reason: str
    grace_until: float
    force: bool = False
    term_ts: float | None = None
    kill_ts: float | None = None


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
    blocked_until: float = 0.0
    manual_override: bool = False  # operator stopped it; scheduler must not restart
    stdout_tail: list[str] = field(default_factory=list)
    # Why a stop was asked for, until the process is gone: the run's record then
    # says the exit was requested, so a signal's exit code is not read as a crash.
    stop_requested: str = ""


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
        # Held for the short steps that change what is running (never while waiting for a process to go): requests,
        # the scheduler and the live feed all reach this object from their own threads. Without it two starts at
        # once each found nothing running and each started a copy, on one Angel account.
        self._lock = threading.RLock()
        self._stop_now: StopUnderWay | None = None
        self._init(db)

    def _init(self, db: Database):
        self.db = db
        self.proc: subprocess.Popen | None = None
        self.state = SupervisorState(mode=self.desired_mode())
        self.state.manual_override = self._held_today()
        self.adopt()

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
        self.state.mode = mode

    # ── the operator's stop, for the rest of the day ─────────────────────────
    def _hold_key(self) -> str:
        return f"stopped_for_today:{self.algo_id}"

    def _held_today(self) -> bool:
        return self.db.kv_get(self._hold_key(), None) == now_ist().date().isoformat()

    def hold_for_today(self, held: bool = True) -> None:
        """Keep the scheduler from bringing this back today, or let it. Written down: "off for today" used to live
        in memory only, so an API restart later that day started the program again."""
        was, self.state.manual_override = self.state.manual_override, held
        if held or was:
            self.db.kv_set(self._hold_key(), now_ist().date().isoformat() if held else None)

    # ── a stop already sent, over an API restart ─────────────────────────────
    @property
    def stopfile(self) -> Path:
        return self.pidfile.with_suffix(".stopping")

    def _write_stopfile(self, stop: StopUnderWay) -> None:
        try:
            self.stopfile.write_text(json.dumps(asdict(stop)), encoding="utf-8")
        except OSError:
            pass   # a full disk must not hold up a stop; this process still remembers it

    def _read_stopfile(self, pid: int, started_ts: float | None) -> StopUnderWay | None:
        """The stop this very process was already sent, or None."""
        try:
            raw = json.loads(self.stopfile.read_text(encoding="utf-8"))
            stop = StopUnderWay(**{k: raw.get(k) for k in StopUnderWay.__dataclass_fields__})
            if stop.pid != pid or (started_ts and stop.asked_ts < started_ts - 5.0):
                return None
        except (OSError, ValueError, TypeError, AttributeError):
            return None
        # Nobody has been watching since the restart: its time to finish starts again from the next caller.
        stop.grace_until = 0.0
        stop.term_ts = stop.kill_ts = None
        stop.force = False
        return stop

    # ── discovery ────────────────────────────────────────────────────────────
    def adopt(self) -> None:
        if not self.pidfile.exists():
            self._close_unseen_runs()
            return
        try:
            pid = int(self.pidfile.read_text().strip())
        except (ValueError, OSError):
            self.pidfile.unlink(missing_ok=True)
            self._close_unseen_runs()
            return
        if _alive(pid) and _is_engine(pid):
            self.state.running = True
            self.state.pid = pid
            self.state.adopted = True
            self.state.started_ts = self.pidfile.stat().st_mtime
            # Its row in the run history, so that its end is written there. It never was after an API restart:
            # the run stayed open, and every later day counted as uptime and as a full paper session.
            self.state.run_id = (self._open_run(pid) or {}).get("id")
            self._close_unseen_runs()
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
            self._stop_now = self._read_stopfile(pid, self.state.started_ts)
            if self._stop_now is not None:
                self.state.stop_requested = self._stop_now.reason
            self.db.add_event(
                "info", f"API adopted running engine pid {pid}"
                + (f"; it is already being stopped ({self._stop_now.reason})" if self._stop_now else ""),
                source="supervisor", algo_id=self.algo_id,
            )
        else:
            self._note_vanished(pid)
            self.pidfile.unlink(missing_ok=True)
            self.stopfile.unlink(missing_ok=True)

    def _open_run(self, pid: int) -> dict | None:
        """The run history's row for a process, while it has no end. The newest, as the system reuses pids."""
        return next((r for r in reversed(self.db.open_runs(self.algo_id)) if r["pid"] == pid), None)

    def _last_heard(self, pid: int) -> tuple[str, str]:
        """When a process that has gone was last known to be alive, and what its last status showed it holding."""
        times, holding = [], "what it held is not known: check the Angel One app"
        snap = self.db.kv_get(snapshot_key(self.algo_id), None)
        if isinstance(snap, dict) and (snap.get("engine") or {}).get("pid") == pid and snap.get("ts"):
            times.append(str(snap["ts"])[:19])
            pos = snap.get("position")
            holding = HELD_NOTHING if not isinstance(pos, dict) else (
                f"holding {pos.get('tsym')} ({pos.get('qty')} qty): check in the Angel One app now whether that "
                f"position and its stop order are still there")
        for path in (self.outfile, self.pidfile):
            try:
                times.append(_ist(path.stat().st_mtime))
            except OSError:
                pass
        return max(times, default=now_ist().isoformat(timespec="seconds")), holding

    def _note_vanished(self, pid: int) -> None:
        """The process ended with no API there to see it: this server restarted, or it died while the API was down.
        That used to be dropped without a word: no journal line, no alert, its run left open as if it still ran.
        A restart of the server kills a program without letting it sell (F15, docs/RISK_REGISTER.md)."""
        asked = self._read_stopfile(pid, None)
        seen, holding = self._last_heard(pid)
        run = self._open_run(pid)
        mode = (run or {}).get("mode") or self._stored_mode()
        if asked is not None:
            level, why = "info", f"stopped on request ({asked.reason}); it exited while the API was down"
            message = f"engine stopped (pid {pid}, exit unknown): {why}"
        else:
            boot = _boot_time()
            why = "it ended while the API was down" + (
                f"; this server restarted at {_ist(boot)[11:]}" if boot and _ist(boot) > seen else "")
            level = "warn" if holding == HELD_NOTHING else "error"
            message = (f"engine gone (pid {pid}, {'live' if mode == 'live' else 'paper'}): {why}. Last heard from "
                       f"{seen[:10]} {seen[11:]}, {holding}")
        if run is not None:
            self.db.end_run(run["id"], None, why, stopped_ts=max(seen, str(run["started_ts"])))
        self._close_unseen_runs()
        self.db.add_event(level, message, source="supervisor", algo_id=self.algo_id)

    def _close_unseen_runs(self) -> None:
        """End the runs whose end was never written, but for the one in hand: at the start of the next run, or the
        close of their own day. An open run counts as running to this day."""
        for r in self.db.open_runs(self.algo_id):
            if r["id"] == self.state.run_id:
                continue
            start = str(r["started_ts"])
            end = min(x for x in (r.get("next_start"), f"{start[:10]}T15:30:00", now_ist().isoformat(timespec="seconds")) if x)
            self.db.end_run(r["id"], None, "its end was not seen: the API had restarted during the run",
                            stopped_ts=max(end, start))

    def refresh(self) -> None:
        """Reap the child or notice an adopted engine has gone."""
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
                self._mark_stopped(None, "adopted process disappeared")

    def _mark_stopped(self, code: int | None, reason: str) -> None:
        pid = self.state.pid
        if self.state.stop_requested:
            reason = f"stopped on request ({self.state.stop_requested}); {reason}"
            self.state.stop_requested = ""
        if self.state.run_id:
            self.db.end_run(self.state.run_id, code, reason)
        self.db.expire_stale_commands(self.algo_id)
        self.state.running = False
        self.state.pid = None
        self.state.last_exit_code = code
        self.state.last_stop_reason = reason
        self.state.run_id = None
        self.proc = None
        self._stop_now = None
        self.pidfile.unlink(missing_ok=True)
        self.stopfile.unlink(missing_ok=True)
        crashed = code not in (0, None)
        self.state.stdout_tail = _tail(self.outfile) if crashed else []
        # The last line of a traceback is the exception itself, which is the one
        # line an operator needs to see without opening a shell on the box.
        cause = f" — last output: {redact(self.state.stdout_tail[-1])[:300]}" if self.state.stdout_tail else ""
        level = "error" if crashed else "info"
        self.db.add_event(
            level, f"engine stopped (pid {pid}, exit {code}): {reason}{cause}",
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
        if time.time() < self.state.blocked_until:
            wait = int(self.state.blocked_until - time.time())
            return {"ok": False, "detail": f"restart backoff active, {wait}s remaining"}

        mode = self.desired_mode()
        # Everything the program had before, minus the API's own secrets (the
        # dashboard's signing key, PIN hash, relay and backup secrets): it never
        # needed them. Broker credentials are untouched.
        env = child_env.for_program()
        env["MERIDIAN_TRADING_MODE"] = mode
        env["PYTHONUNBUFFERED"] = "1"
        python = settings.python_bin or sys.executable
        cwd = str(settings.backend_dir)
        if self.program_path is not None:
            # A complete program, run as it would be by hand, told its mode.
            cmd = [python, "-u", str(self.program_path), *self.program_args.get(mode, [])]
            cwd = str(self.program_path.parent)
        else:
            cmd = [python, "-m", "engine.runner", "--mode", mode, "--algo", self.algo_id]
            if self.strategy_path is not None:
                cmd += ["--strategy", str(self.strategy_path)]
        env["MERIDIAN_ALGO_ID"] = self.algo_id
        # An engine that dies before telemetry is up — a bad credential, a
        # failed import — writes its only explanation to stderr. Discarding it
        # leaves a crash loop with no cause anywhere, so it goes to a file that
        # is truncated per start and read back when the process exits.
        try:
            out = self.outfile.open("wb")
        except OSError as e:
            self.db.add_event(
                "warn", f"cannot write {self.outfile} ({e}) — engine output will be discarded",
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
            self.db.add_event("error", f"engine start failed: {e}", source="supervisor", algo_id=self.algo_id)
            return {"ok": False, "detail": f"spawn failed: {e}"}
        finally:
            # The child holds its own duplicate of the descriptor; this one has
            # to go or every restart leaks a file handle.
            if out is not None:
                out.close()

        self.proc = proc
        self.state.running = True
        self.state.pid = proc.pid
        self.state.mode = mode
        self.state.adopted = False
        self.state.started_ts = time.time()
        self.state.last_start_error = ""
        self.hold_for_today(False)
        self.state.stop_requested = ""
        self._stop_now = None
        self.stopfile.unlink(missing_ok=True)
        self.state.run_id = self.db.start_run(proc.pid, mode, trigger, algo_id=self.algo_id,
                                              version_id=getattr(self, "version_id", None))
        self.pidfile.write_text(str(proc.pid))
        self.db.add_event(
            "ok", f"engine started in {mode.upper()} mode (pid {proc.pid}, trigger {trigger})",
            source="supervisor", algo_id=self.algo_id,
        )
        return {"ok": True, "pid": proc.pid, "mode": mode}

    def stop(self, reason: str = "manual", force: bool = False, trigger: str = "manual") -> dict:
        """Stop the engine and wait for it to go. Safe to call while another stop is waiting (``StopUnderWay``)."""
        why = str(reason or "stop")[:120]
        with self._lock:
            self.refresh()
            if not self.state.running or not self.state.pid:
                return {"ok": True, "detail": "engine was not running"}
            pid = self.state.pid
            stop = self._stop_now if self._stop_now is not None and self._stop_now.pid == pid else None
            if stop is None:
                stop, gone = self._begin_stop(pid, why, reason, force, trigger)
                if gone:
                    return gone
            else:
                self._join_stop(stop, why, reason, force, trigger)
        while True:
            time.sleep(STOP_POLL_SEC)
            self.refresh()
            if not self.state.running or self.state.pid != pid:
                how = ("engine killed" if stop.kill_ts else "engine stopped after SIGTERM" if stop.term_ts
                       else "engine stopped gracefully")
                return {"ok": True, "detail": how}
            with self._lock:
                result = self._step_up(stop)
            if result is not None:
                return result

    def _begin_stop(self, pid: int, why: str, reason: str, force: bool, trigger: str) -> tuple[StopUnderWay, dict | None]:
        now = time.time()
        program = self.is_program(pid)
        stop = StopUnderWay(pid=pid, asked_ts=now, reason=why, force=force,
                            grace_until=now + (PROGRAM_STOP_GRACE_SEC if program else STOP_GRACE_SEC))
        self.state.stop_requested = why
        if program:
            # A program never reads the engine's command queue. SIGINT is the
            # Ctrl-C a program is written to handle — it saves its state and
            # reports before exiting — so it gets that first.
            self.db.add_event(
                "info", f"stopping program (pid {pid}) with SIGINT — {reason}",
                source="supervisor", algo_id=self.algo_id,
            )
            try:
                os.kill(pid, signal.SIGINT)
            except ProcessLookupError:
                self._mark_stopped(None, "already gone")
                return stop, {"ok": True, "detail": "program already gone"}
            self._write_stopfile(stop)
        else:
            self.db.enqueue_command("stop", {"reason": reason, "force": force}, issued_by=trigger)
        self._stop_now = stop
        return stop, None

    def _join_stop(self, stop: StopUnderWay, why: str, reason: str, force: bool, trigger: str) -> None:
        """Someone else asks for a stop that is under way: wait with it, never interrupt again."""
        now = time.time()
        stop.force = stop.force or force
        if not stop.grace_until:
            # Adopted after an API restart: a full wait from here, since nobody was watching it.
            stop.grace_until = now + (PROGRAM_STOP_GRACE_SEC if self.is_program(stop.pid) else STOP_GRACE_SEC)
        if self.is_program(stop.pid):
            self.db.add_event(
                "info", f"program (pid {stop.pid}) is already being stopped ({stop.reason}, "
                f"{max(0, now - stop.asked_ts):.0f}s ago) — {why} waits for the same stop; it is not interrupted "
                f"again, so a sale in progress is not cut short",
                source="supervisor", algo_id=self.algo_id,
            )
        else:
            self.db.enqueue_command("stop", {"reason": reason, "force": force}, issued_by=trigger)

    def _step_up(self, stop: StopUnderWay) -> dict | None:
        """The next step once the last one's time has run out, taken once whoever is waiting. A result ends the wait."""
        now = time.time()
        if now < stop.grace_until:
            return None
        if stop.term_ts is None:
            stop.term_ts = now
            self.db.add_event(
                "warn", f"engine did not stop within {max(0.0, now - stop.asked_ts):.0f}s — sending SIGTERM",
                source="supervisor", algo_id=self.algo_id,
            )
            try:
                os.kill(stop.pid, signal.SIGTERM)
            except ProcessLookupError:
                self._mark_stopped(None, "already gone")
                return {"ok": True, "detail": "engine already gone"}
            return None
        if now < stop.term_ts + TERM_GRACE_SEC:
            return None
        if not stop.force:
            return {"ok": False, "detail": "engine did not stop; retry with force=true"}
        if stop.kill_ts is None:
            stop.kill_ts = now
            self.db.add_event("error", f"engine unresponsive — SIGKILL pid {stop.pid}", source="supervisor",
                              algo_id=self.algo_id)
            try:
                os.kill(stop.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            return None
        if now < stop.kill_ts + KILL_GRACE_SEC:
            return None
        return {"ok": False, "detail": "the engine is still there after SIGKILL; restart the server"}

    @property
    def stopping(self) -> dict | None:
        """The stop under way, for the card: since when and why."""
        stop = self._stop_now
        if stop is None or not self.state.running or stop.pid != self.state.pid:
            return None
        return {"since": round(stop.asked_ts, 1), "reason": stop.reason}

    def is_program(self, pid: int | None = None) -> bool:
        if self.program_path is not None:
            return True
        from app.programs import is_program_cmdline

        return bool(pid) and is_program_cmdline(_cmdline(pid))

    def note_crash(self) -> None:
        self.state.restarts_this_session += 1
        self.state.blocked_until = time.time() + settings.restart_backoff_sec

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
            "restart_backoff_remaining": max(0, round(s.blocked_until - time.time())),
            "manual_override": s.manual_override,
            "last_start_error": s.last_start_error,
            "last_output": list(s.stdout_tail),
            "stopping": self.stopping,
            "kind": "program" if self.is_program(s.pid) else "engine",
        }
