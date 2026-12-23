"""Automatic start/stop of every armed algorithm around the NSE session.

The scheduler is deliberately level-triggered rather than cron-driven: it asks
"what should be up right now?" every few seconds and reconciles. A missed tick,
a reboot mid-session, or an API redeploy therefore self-heals instead of
leaving things down until tomorrow's cron fires.

Starting an algorithm arms it. From then on the scheduler brings it up at the
open and takes it down at the close, every trading day, until someone stops it
— a stop is how you disarm it, and a stop mid-session keeps it down for the
rest of that day rather than being undone on the next tick.
"""

from __future__ import annotations

import asyncio
import math
import time

from app import special_sessions
from app.config import settings
from app.supervisor import DEFAULT_ALGO, Supervisor
from engine.clock import now_ist
from shared.db import K_SCHEDULE, Database
from shared.market_calendar import (
    calendar_configured,
    closures,
    in_special_session,
    is_trading_day,
    next_transition,
    should_be_running,
    special_window,
    upcoming_specials,
)

TICK_SECONDS = 15


class Scheduler:
    def __init__(self, db: Database, sup: Supervisor, fleet=None):
        self.db = db
        self.sup = sup
        # Set after construction: the fleet needs the built-in's supervisor,
        # which is this one, so the two cannot be built in one expression.
        self.fleet = fleet
        self.task: asyncio.Task | None = None
        self.last_decision = ""
        self.last_tick_ts: str | None = None
        self.fleet_decisions: dict[str, str] = {}

    # ── settings ─────────────────────────────────────────────────────────────
    def enabled(self) -> bool:
        return bool(self.db.kv_get(K_SCHEDULE, settings.autostart_enabled))

    def set_enabled(self, value: bool) -> None:
        self.db.kv_set(K_SCHEDULE, bool(value))

    def holiday_set(self) -> set[str]:
        return {h["day"] for h in self.db.holidays()}

    def holiday_names(self) -> dict[str, str]:
        return {h["day"]: h.get("label") or "" for h in self.db.holidays()}

    # ── loop ─────────────────────────────────────────────────────────────────
    async def start(self) -> None:
        self.task = asyncio.create_task(self._loop(), name="meridian-scheduler")

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    async def _loop(self) -> None:
        while True:
            try:
                await asyncio.to_thread(self.tick)
            except Exception as e:
                self.db.add_event("error", f"scheduler tick failed: {e}", source="scheduler")
            await asyncio.sleep(TICK_SECONDS)

    def tick(self) -> None:
        now = now_ist()
        self.last_tick_ts = now.isoformat(timespec="seconds")
        self.sup.refresh()
        holidays = self.holiday_set()
        special = in_special_session(now, special_sessions.load(self.db))
        if special:
            # Muhurat trading and the like: the operator chooses what trades. Nothing
            # is started on its own, and nothing the operator starts is stopped until
            # the window ends; the next tick after it, ``want`` is False and the
            # usual end-of-session stop applies.
            self.last_decision = (
                f"{special['label']} ({special['open']}–{special['close']}): nothing starts on its "
                f"own — what you start keeps running until the session ends"
            )
            for algo in self.db.algos():
                self.fleet_decisions[algo["id"]] = "special session — runs only if you start it"
            return
        want = should_be_running(now, holidays)
        if self.enabled():
            # A failure here must not stop the built-in from being reconciled.
            try:
                self.tick_fleet(want)
            except Exception as e:
                self.db.add_event("error", f"fleet reconcile failed: {e}", source="scheduler")

        if not want:
            # Outside the session window the operator's manual stop is forgotten,
            # so tomorrow starts clean.
            self.sup.hold_for_today(False)
            if not self.sup.state.running:
                self.sup.new_session()

        if self.db.builtin_retired():
            # Removed from the desk: never started, and stopped if it is somehow up.
            if self.sup.state.running:
                res = self.sup.stop(reason="the built-in algorithm has been removed")
                self.db.add_event("warn", f"built-in algorithm stopped: it has been removed from the desk "
                                          f"({res.get('detail')})", source="scheduler", algo_id=self.sup.algo_id)
            if not self.enabled():
                self.last_decision = "automation disarmed"
            else:
                self.last_decision = "in the session window" if want else "outside the session window"
            return

        if not self.enabled():
            self.last_decision = "automation disarmed"
            return

        if want and not self.sup.state.running:
            if self.sup.state.manual_override:
                self.last_decision = "in session window but stopped by operator"
                return
            # The same rule as every other algorithm: it comes up at the open
            # only once the operator has started it, and a Stop disarms it. It
            # used to start every morning regardless, in whatever mode it last
            # had — so a built-in once run on real money came back live beside
            # the algorithm actually meant to trade.
            builtin = self.db.algo(DEFAULT_ALGO)
            if builtin is not None and not builtin.get("enabled"):
                self.last_decision = "built-in not armed — start it from the deck to arm it"
                return
            held = self._held_after_crash(self.sup, "engine", self.sup.algo_id)
            if held:
                self.last_decision = held
                return
            res = self._start_builtin()
            self.last_decision = f"start: {res.get('detail') or 'started'}"
            return

        if not want and self.sup.state.running:
            res = self.sup.stop(reason="session ended", force=True, trigger="schedule")
            self.sup.hold_for_today(False)
            self.last_decision = f"stop: {res.get('detail')}"
            return

        self.last_decision = "engine state matches schedule"

    def _held_after_crash(self, sup: Supervisor, name: str, algo_id: str) -> str | None:
        """Why a program that ended with an error is not started now, or None to go ahead.

        It is started again once its wait is over, at most ``max_restarts_per_session`` times a session. Each
        crash is counted once, when first seen. It used to be counted on every tick, which also began the wait
        again: the start that followed was refused for that wait, five ticks later the budget was gone, and no
        crashed program ever came back, that day or the next morning.
        """
        st = sup.state
        if st.last_exit_code in (0, None):
            return None
        if sup.note_crash():
            if st.gave_up:
                level, then = "error", (f"it was restarted {st.restarts_this_session} times today and is not started "
                                        f"again on its own. Find the cause, then press Start")
            else:
                level, then = "warn", (f"restarting in {settings.restart_backoff_sec} s (attempt "
                                       f"{st.restarts_this_session} of {settings.max_restarts_per_session})")
            self.db.add_event(level, f"{name} is down mid-session (exit {st.last_exit_code}) — {then}",
                              source="scheduler", algo_id=algo_id)
        if st.gave_up:
            return f"crashed again after {st.restarts_this_session} restarts — not restarting again today, press Start"
        wait = st.blocked_until - time.time()
        return f"crashed — starting again in {math.ceil(wait)} s" if wait > 0 else None

    def _start_builtin(self) -> dict:
        """Through the fleet when it owns this supervisor, so the built-in is held
        to the one-live-algorithm-per-account rule like everything else."""
        if self.fleet is not None and self.fleet.get(DEFAULT_ALGO) is self.sup:
            return self.fleet.start(DEFAULT_ALGO, trigger="schedule")
        return self.sup.start(trigger="schedule")

    # ── the rest of the fleet ────────────────────────────────────────────────
    def tick_fleet(self, want: bool) -> None:
        """Bring every armed algorithm in line with the session window.

        Armed means the operator started it at least once and has not stopped
        it since; the registry's ``enabled`` flag carries that. The built-in is
        skipped because ``tick`` above already owns its supervisor.
        """
        if self.fleet is None:
            return
        self.fleet.sync()
        for algo in self.db.algos():
            algo_id = algo["id"]
            if algo_id == DEFAULT_ALGO:
                continue
            sup = self.fleet.get(algo_id)
            if sup is None:
                continue
            sup.refresh()

            if not want:
                # Yesterday's manual stop must not keep it down tomorrow.
                sup.hold_for_today(False)
                if sup.state.running:
                    res = self.fleet.stop(
                        algo_id, reason="session ended", force=True, manual=False
                    )
                    self.fleet_decisions[algo_id] = f"stop: {res.get('detail')}"
                if not sup.state.running:
                    sup.new_session()
                continue

            if not algo.get("enabled"):
                self.fleet_decisions[algo_id] = "not armed"
                continue
            if sup.state.running:
                self.fleet_decisions[algo_id] = "being stopped" if sup.stopping else "running"
                continue
            if sup.state.manual_override:
                self.fleet_decisions[algo_id] = "stopped by operator"
                continue
            held = self._held_after_crash(sup, f"'{algo.get('name') or algo_id}'", algo_id)
            if held:
                self.fleet_decisions[algo_id] = held
                continue
            res = self.fleet.start(algo_id, trigger="schedule")
            self.fleet_decisions[algo_id] = f"start: {res.get('detail') or 'started'}"

    # ── status for the dashboard ─────────────────────────────────────────────
    def status(self) -> dict:
        now = now_ist()
        names = self.holiday_names()
        holidays = set(names)
        specials = special_sessions.load(self.db)
        today_special = specials.get(now.date().isoformat())
        window = special_window(now.date(), specials)
        return {
            "enabled": self.enabled(),
            "now_ist": now.isoformat(timespec="seconds"),
            "is_trading_day": is_trading_day(now.date(), holidays),
            "in_session_window": should_be_running(now, holidays),
            "next": next_transition(now, holidays),
            "holiday_count": len(holidays),
            "calendar_configured": calendar_configured(holidays, now.year),
            "closures": closures(now.date(), names),
            "special_today": {"day": now.date().isoformat(), **today_special,
                              "runs_from": window[0].strftime("%H:%M"), "stops_at": window[1].strftime("%H:%M")}
            if today_special and window else None,
            "in_special_window": in_special_session(now, specials) is not None,
            "special_upcoming": upcoming_specials(now.date(), specials),
            "last_tick": self.last_tick_ts,
            "last_decision": self.last_decision,
            "manual_override": self.sup.state.manual_override,
            "fleet_decisions": dict(self.fleet_decisions),
            "max_restarts_per_session": settings.max_restarts_per_session,
        }
