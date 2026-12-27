"""Several algorithms running at once, each in its own process.

One Supervisor per algorithm, each with its own pidfile, its own mode, its own
slice of the database. Isolation is the whole point: a crash, a kill switch or
a flatten belongs to one algorithm and must not touch another's position. The
engines share only the SQLite bus, and every row they write carries an algo_id.

Real money and paper run side by side. A live algorithm and a paper one are
the same code path with a different flag, which is what makes paper trading
worth anything as a rehearsal.
"""

from __future__ import annotations

import contextlib
import sys
import threading

from app import late, program_control
from app.algo_store import materialise
from app.supervisor import DEFAULT_ALGO, Supervisor
from app.programs import (
    install_hint,
    materialise_program,
    missing_packages,
    mode_arguments,
    runtime_of,
)
from engine.contract import missing_members
from shared.db import Database


class Fleet:
    """Owns the per-algorithm supervisors and keeps them in step with the registry."""

    def __init__(self, db: Database, supervisor_factory=Supervisor):
        self.db = db
        self._factory = supervisor_factory
        self._sups: dict[str, Supervisor] = {}
        self._lock = threading.RLock()
        # One start at a time. "Only one algorithm on real money" is checked and then acted on, and two starts
        # at once each passed the check before the other had started.
        self._start_lock = threading.Lock()
        self._off: set[str] = set()            # disarmed, and the database has not taken it yet (disarm())
        self._off_lock = threading.Lock()
        self.sync()

    # ── registry <-> supervisors ─────────────────────────────────────────────
    def sync(self) -> None:
        """Create a supervisor for every registered algorithm, drop the rest."""
        if self._off:
            self._save_off()
        with self._lock:
            registered = {a["id"]: a for a in self.db.algos()}
            # The built-in exists, even before anything is registered, unless it
            # has been retired from the desk.
            if not self.db.builtin_retired():
                registered.setdefault(DEFAULT_ALGO, {"id": DEFAULT_ALGO, "mode": "paper"})

            for algo_id in list(self._sups):
                if algo_id not in registered:
                    sup = self._sups.pop(algo_id)
                    if sup.state.running:
                        sup.stop(reason="algorithm removed from the registry")

            for algo_id in registered:
                if algo_id not in self._sups:
                    self._sups[algo_id] = self._build(algo_id)

    def _build(self, algo_id: str) -> Supervisor:
        return self._factory(
            self.db,
            algo_id=algo_id,
            mode_provider=None if algo_id == DEFAULT_ALGO else self._mode_of(algo_id),
            strategy_path=None,
        )

    def _mode_of(self, algo_id: str):
        def provider() -> str:
            algo = self.db.algo(algo_id)
            return (algo or {}).get("mode", "paper")

        return provider

    def get(self, algo_id: str) -> Supervisor | None:
        with self._lock:
            if algo_id not in self._sups:
                self.sync()
            return self._sups.get(algo_id)

    def all(self) -> dict[str, Supervisor]:
        with self._lock:
            return dict(self._sups)

    # ── control ──────────────────────────────────────────────────────────────
    def is_running(self, algo_id: str) -> bool:
        sup = self.get(algo_id)
        if not sup:
            return False
        sup.refresh()
        return bool(sup.state.running)

    def start(self, algo_id: str, trigger: str = "manual", mode: str | None = None) -> dict:
        """``mode``: what the operator chose to start it in, which becomes its own. One that is already running
        keeps the mode it runs in, whatever is pressed: every screen, and the rule below that allows one on real
        money, go by it."""
        with self._start_lock:
            if trigger == "schedule" and algo_id in self._off:
                return {"ok": False, "detail": "stopped by the operator"}
            try:
                if mode is not None:
                    if self.is_running(algo_id):
                        now = "on real money" if self._sups[algo_id].state.mode == "live" else "on paper"
                        return {"ok": False, "detail": f"already running {now}. Stop it first to start it again"}
                    self.set_mode(algo_id, mode)
                res = self._start(algo_id, trigger)
            except late.FAILED as e:                # before anything ran: Supervisor.start() does not raise after
                return {"ok": False, "detail": f"not started: the server could not write its files ({e})"}
            if res.get("ok"):
                with self._off_lock:                # started again: an earlier stop's disarming is not written now
                    self._off.discard(algo_id)
            return res

    def _start(self, algo_id: str, trigger: str) -> dict:
        if algo_id == DEFAULT_ALGO and self.db.builtin_retired():
            return {"ok": False, "detail": "the built-in algorithm has been removed from this desk"}
        sup = self.get(algo_id)
        if not sup:
            return {"ok": False, "detail": "no such algorithm"}

        # One algorithm on real money at a time. Angel reports positions and
        # P&L per account, not per algorithm: two live engines on one account
        # cannot tell their holdings apart, so one's exit or retry could sell
        # the other's lots and each would book the other's P&L. Paper runs
        # alongside freely.
        if sup.desired_mode() == "live":
            for other_id, other in self.all().items():
                if other_id == algo_id:
                    continue
                other.refresh()
                if other.state.running and other.state.mode == "live":
                    name = (self.db.algo(other_id) or {}).get("name") or other_id
                    return {
                        "ok": False,
                        "detail": f"'{name}' is already trading real money on this Angel account. "
                        f"Two live algorithms on one account cannot tell their positions apart, so "
                        f"one could close the other's. Stop it first, or run this one on paper.",
                    }

        algo = self.db.algo(algo_id)
        # Recorded on the run, so paper sessions can be counted per version.
        sup.version_id = (algo or {}).get("active_version")
        # An uploaded algorithm runs its own source; the built-in runs the
        # engine's compiled-in strategy.
        if algo and algo.get("kind") != "builtin":
            version = self.db.version(algo.get("active_version")) if algo.get("active_version") else None
            if not version:
                return {
                    "ok": False,
                    "detail": "this algorithm has no active version — open it and activate one, "
                    "or upload it again",
                }
            source = version["source"]
            kind = runtime_of(source)
            if kind == "program":
                problem = self._program_problem(source)
                if problem:
                    return {"ok": False, "detail": problem}
                sup.strategy_path = None
                sup.program_path = materialise_program(algo_id, source)
                program_control.start_of_run(algo_id)   # no sell-now carries over; only today's halt does
                sup.program_args = mode_arguments(source) or {}
            elif kind == "strategy":
                sup.program_path = None
                sup.strategy_path = materialise(algo_id, version["version"], source)
            else:
                # Neither a module the engine can call nor a program that runs
                # itself; starting it would only crash-loop. Say why instead.
                missing = missing_members(source)
                return {
                    "ok": False,
                    "detail": f"this file cannot run: it neither defines the strategy functions "
                    f"({', '.join(missing)}) nor runs itself (no `if __name__ == \"__main__\":` block).",
                }

        return sup.start(trigger=trigger)

    def set_mode(self, algo_id: str, mode: str) -> None:
        sup = self.get(algo_id)
        if sup is None:
            raise KeyError(algo_id)
        sup.set_mode(mode)

    @staticmethod
    def _program_problem(source: str) -> str | None:
        """Why a program cannot be started safely, or None."""
        if mode_arguments(source) is None:
            return (
                "this program has no way to be told paper from live — it defines no --paper/--live "
                "flags and does not read MERIDIAN_TRADING_MODE — so starting it on paper could "
                "place real orders. Add either and upload it again."
            )
        missing = missing_packages(source)
        if missing:
            from app.config import settings

            return (
                f"this program imports {', '.join(missing)}, which is not installed on the VM. "
                f"Install it with: {install_hint(missing, settings.python_bin or sys.executable)}"
            )
        return None

    def stop(
        self, algo_id: str, reason: str = "manual", force: bool = False, manual: bool = True
    ) -> dict:
        """Stop one algorithm.

        ``manual`` marks it as the operator's decision, which keeps the
        scheduler from bringing it straight back up. The scheduler's own
        end-of-session stop passes False, or nothing would ever run again.
        """
        sup = self.get(algo_id)
        if not sup:
            return {"ok": False, "detail": "no such algorithm"}
        if manual:
            # Before the process is told, not after it has gone: the scheduler ticks
            # meanwhile, and a program it found down and still armed was started again.
            sup.hold_for_today()
        return sup.stop(reason=reason, force=force)

    def disarm(self, *algo_ids: str) -> None:
        """Not started by the scheduler again until someone starts it. Never raises: a stop does not wait for
        this, and until the database takes it the memory of it counts (start()). Several together cost one
        try at a database that refuses, not one each."""
        with self._off_lock:
            self._off.update(algo_ids)
        self._save_off()

    def _save_off(self) -> None:
        with self._off_lock:
            with contextlib.suppress(*late.FAILED):
                for algo_id in list(self._off):
                    with late.trying(self.db):
                        self.db.set_algo_fields(algo_id, enabled=0)
                    self._off.discard(algo_id)

    def refresh(self) -> None:
        for sup in self.all().values():
            sup.refresh()

    # ── reporting ────────────────────────────────────────────────────────────
    def snapshot(self, algo_id: str) -> dict:
        sup = self.get(algo_id)
        if not sup:
            return {"running": False, "pid": None, "mode": "paper"}
        sup.refresh()
        return sup.snapshot()

    def overview(self) -> dict:
        """One line per algorithm, for the deck."""
        self.sync()
        out = []
        live_running = 0
        for algo_id, sup in sorted(self.all().items()):
            sup.refresh()
            algo = self.db.algo(algo_id) or {}
            snap = sup.snapshot()
            if snap.get("running") and snap.get("mode") == "live":
                live_running += 1
            kind = algo.get("kind") or "builtin"
            reads_file = kind != "builtin" and program_control.supported(self.db, algo)
            out.append(
                {
                    # First, so that nothing in it replaces what follows: it has a "kind" too, which says what
                    # the process is ("program", "engine"). The dashboard chooses whom Halt and Flatten
                    # name by the algorithm's kind, "builtin" or "uploaded" (tests/test_controls_target.py).
                    **snap,
                    "algo_id": algo_id,
                    "name": algo.get("name") or "GANESH KAVACH 50K",
                    "kind": kind,
                    # What Halt and Resume do to it: a program that reads the desk's control file keeps
                    # running and takes no entries; an older one is stopped, and started again.
                    "control_file": reads_file,
                    "entries_halted": reads_file and program_control.read(algo_id).get("entries") == "halt",
                }
            )
        return {
            "algos": out,
            "running": sum(1 for a in out if a.get("running")),
            "live_running": live_running,
            "total": len(out),
        }
