"""Starting an algorithm arms it for the daily open.

The scheduler used to reconcile only the built-in engine's supervisor, so an
uploaded algorithm started once never came back the next morning. These tests
drive the scheduler's tick at chosen times of day and assert what the fleet
does around 09:15 and 15:30.
"""

from __future__ import annotations

import time

from app.scheduler import Scheduler
from app.supervisor import DEFAULT_ALGO, Supervisor, SupervisorState
from shared.market_calendar import should_be_running

# A Thursday, outside any configured holiday.
#
# The supervision window is 09:05–15:25, not the 09:15–15:30 market session:
# the engine needs a few minutes to log in to Angel, pull the scrip master and
# build 90+ candles, so it has to be up *before* the bell. When it may actually
# enter a trade is the strategy's business (ENTRY_START, 10:15).
TRADING_DAY = "2026-09-10"
BEFORE_WARMUP = f"{TRADING_DAY} 08:55"
AFTER_WARMUP = f"{TRADING_DAY} 09:06"
AT_THE_BELL = f"{TRADING_DAY} 09:15"
AFTER_CLOSE = f"{TRADING_DAY} 15:45"


class FakeSupervisor:
    """Records what the scheduler asked of it."""

    algo_id = DEFAULT_ALGO
    # What happens after a crash is the real thing: a stand-in without the wait hid that no program ever came back (F31).
    note_crash, new_session, restart_due = Supervisor.note_crash, Supervisor.new_session, Supervisor.restart_due

    def __init__(self, mode="paper", refuses=False):
        self.state = SupervisorState()
        self.starts = 0
        self.stops = 0
        self.mode, self.refuses = mode, refuses

    stopping = None

    def hold_for_today(self, held=True):
        self.state.manual_override = held

    def refresh(self):
        pass

    def desired_mode(self):
        return self.mode

    def start(self, trigger="manual"):
        if self.refuses:
            return {"ok": False, "detail": "this algorithm has no active version"}
        if time.time() < self.state.blocked_until:
            return {"ok": False, "detail": "restart backoff active"}
        self.starts += 1
        self.state.running = True
        return {"ok": True, "detail": "started"}

    def stop(self, reason="", force=False):
        self.stops += 1
        self.state.running = False
        return {"ok": True, "detail": "stopped"}


class FakeFleet:
    def __init__(self, sups):
        self._sups = sups

    def sync(self):
        pass

    def get(self, algo_id):
        return self._sups.get(algo_id)

    def start(self, algo_id, trigger="manual"):
        return self._sups[algo_id].start(trigger=trigger)

    def stop(self, algo_id, reason="", force=False, manual=True):
        res = self._sups[algo_id].stop(reason=reason, force=force)
        if manual:
            self._sups[algo_id].state.manual_override = True
        return res


def _window(moment: str) -> bool:
    from datetime import datetime

    return should_be_running(datetime.strptime(moment, "%Y-%m-%d %H:%M"), set())


def _sched(tmp_db, algos, sups):
    for algo in algos:
        tmp_db.upsert_algo(algo["id"], algo["id"], kind="uploaded")
        tmp_db.set_algo_fields(algo["id"], enabled=1 if algo.get("armed") else 0)
    sched = Scheduler(tmp_db, FakeSupervisor(), fleet=FakeFleet(sups))
    return sched


# ── the window itself ────────────────────────────────────────────────────────
def test_the_engine_is_up_and_warm_before_the_bell():
    assert _window(BEFORE_WARMUP) is False
    assert _window(AFTER_WARMUP) is True, "not up in time to warm up for the open"
    assert _window(AT_THE_BELL) is True, "not running when the market opens"
    assert _window(AFTER_CLOSE) is False


# ── arming ───────────────────────────────────────────────────────────────────
def test_an_armed_algo_is_started_at_the_open(tmp_db):
    sup = FakeSupervisor()
    sched = _sched(tmp_db, [{"id": "alpha", "armed": True}], {"alpha": sup})

    sched.tick_fleet(want=_window(BEFORE_WARMUP))
    assert sup.starts == 0, "started before the warm-up window"

    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 1
    assert sup.state.running


def test_an_unarmed_algo_is_left_alone(tmp_db):
    sup = FakeSupervisor()
    sched = _sched(tmp_db, [{"id": "idle", "armed": False}], {"idle": sup})
    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 0
    assert sched.fleet_decisions["idle"] == "not armed"


def test_an_armed_algo_is_stopped_at_the_close(tmp_db):
    sup = FakeSupervisor()
    sched = _sched(tmp_db, [{"id": "alpha", "armed": True}], {"alpha": sup})
    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.state.running

    sched.tick_fleet(want=_window(AFTER_CLOSE))
    assert sup.stops == 1
    assert not sup.state.running


def test_the_close_does_not_disarm_it_for_tomorrow(tmp_db):
    """The end-of-session stop is the scheduler's, not the operator's — if it
    counted as a manual stop, nothing would ever run a second day."""
    sup = FakeSupervisor()
    sched = _sched(tmp_db, [{"id": "alpha", "armed": True}], {"alpha": sup})
    sched.tick_fleet(want=_window(AFTER_WARMUP))
    sched.tick_fleet(want=_window(AFTER_CLOSE))

    assert sup.state.manual_override is False
    assert tmp_db.algo("alpha")["enabled"] == 1

    sched.tick_fleet(want=_window(AFTER_WARMUP))  # the next morning
    assert sup.starts == 2


def test_an_operator_stop_keeps_it_down_for_the_rest_of_the_day(tmp_db):
    sup = FakeSupervisor()
    sched = _sched(tmp_db, [{"id": "alpha", "armed": True}], {"alpha": sup})
    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 1

    sup.stop()
    sup.state.manual_override = True

    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 1, "the scheduler undid an operator stop"
    assert sched.fleet_decisions["alpha"] == "stopped by operator"


def test_a_running_algo_is_not_started_twice(tmp_db):
    sup = FakeSupervisor()
    sched = _sched(tmp_db, [{"id": "alpha", "armed": True}], {"alpha": sup})
    for _ in range(4):
        sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 1


# ── one at a time ──
# Three programs came up in one second on 30 December 2026. Angel lets an account log in about once a second: it
# refused the one on real money, which ended and was started again 30 seconds later.
def _starts(sups):
    return [k for k, s in sups.items() if s.starts]


def test_programs_start_one_a_tick_and_real_money_first(tmp_db):
    sups = {"paper-a": FakeSupervisor(), "paper-b": FakeSupervisor(), "real": FakeSupervisor("live")}
    sched = _sched(tmp_db, [{"id": k, "armed": True} for k in sups], sups)

    sched.tick_fleet(want=True)
    assert _starts(sups) == ["real"], "real money waits for nobody"
    assert all("one at a time" in sched.fleet_decisions[k] and "'real'" in sched.fleet_decisions[k]
               for k in ("paper-a", "paper-b"))
    sched.tick_fleet(want=True)
    assert len(_starts(sups)) == 2
    sched.tick_fleet(want=True)
    assert len(_starts(sups)) == 3 and all(s.starts == 1 for s in sups.values())
    assert not any("NOT RUNNING" in e["message"] for e in tmp_db.events(20)), "waiting for its turn is no fault"


def test_a_start_that_is_refused_does_not_take_the_turn(tmp_db):
    sups = {"real": FakeSupervisor("live", refuses=True), "paper": FakeSupervisor()}
    sched = _sched(tmp_db, [{"id": k, "armed": True} for k in sups], sups)
    sched.tick_fleet(want=True)
    assert _starts(sups) == ["paper"]


def test_a_crashed_real_money_program_comes_back_before_a_paper_one_starts(tmp_db):
    sups = {"paper": FakeSupervisor(), "real": FakeSupervisor("live")}
    sups["real"].state.last_exit_code = 1
    sched = _sched(tmp_db, [{"id": k, "armed": True} for k in sups], sups)
    sched.tick_fleet(want=True)
    assert _starts(sups) == ["paper"], "its wait keeps nobody else down"

    sups["paper"].state.running, sups["paper"].starts = False, 0
    sups["real"].state.blocked_until = time.time() - 1.0
    sched.tick_fleet(want=True)
    assert _starts(sups) == ["real"]


def test_all_of_them_stop_together_at_the_close(tmp_db):
    sups = {"paper": FakeSupervisor(), "real": FakeSupervisor("live")}
    sched = _sched(tmp_db, [{"id": k, "armed": True} for k in sups], sups)
    sched.tick_fleet(want=True)
    sched.tick_fleet(want=True)
    sched.tick_fleet(want=False)
    assert [s.stops for s in sups.values()] == [1, 1]


def test_the_builtin_is_left_to_the_other_half_of_the_tick(tmp_db):
    """Its supervisor is shared with `tick`; reconciling it twice would race."""
    sup = FakeSupervisor()
    tmp_db.upsert_algo(DEFAULT_ALGO, "builtin", kind="builtin")
    tmp_db.set_algo_fields(DEFAULT_ALGO, enabled=1)
    sched = Scheduler(tmp_db, FakeSupervisor(), fleet=FakeFleet({DEFAULT_ALGO: sup}))

    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 0


# ── crash handling ───────────────────────────────────────────────────────────
# With the real supervisor and its waits: tests/test_crash_restart.py and tests/test_after_a_crash.py.
def test_a_crashed_algo_is_restarted_inside_the_window(tmp_db):
    sup = FakeSupervisor()
    sup.state.last_exit_code = 2
    sched = _sched(tmp_db, [{"id": "alpha", "armed": True}], {"alpha": sup})

    for _ in range(4):
        sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 0 and "starting again in" in sched.fleet_decisions["alpha"], "it has to wait first"
    assert sup.state.restarts_this_session == 1, "one crash was counted on every tick"
    sup.state.blocked_until = time.time() - 1.0           # the wait is over
    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 1
    assert len([e for e in tmp_db.events(20) if "down mid-session" in e["message"]]) == 1


def test_a_serial_crasher_is_given_up_on(tmp_db):
    from app.config import settings

    sup = FakeSupervisor()
    sup.state.last_exit_code = 2
    sup.state.restarts_this_session = settings.max_restarts_per_session
    sched = _sched(tmp_db, [{"id": "alpha", "armed": True}], {"alpha": sup})

    sched.tick_fleet(want=_window(AFTER_WARMUP))
    assert sup.starts == 0
    assert "not restarting again today" in sched.fleet_decisions["alpha"]


# ── wiring ───────────────────────────────────────────────────────────────────
def test_the_tick_drives_the_fleet_as_well_as_the_builtin(tmp_db, monkeypatch):
    """Without this call the whole feature is dead code."""
    sched = _sched(tmp_db, [], {})
    seen = []
    monkeypatch.setattr(sched, "tick_fleet", lambda want: seen.append(want))
    sched.set_enabled(True)
    sched.tick()
    assert seen, "tick() never reconciled the fleet"


def test_a_disarmed_scheduler_leaves_the_fleet_alone(tmp_db, monkeypatch):
    sched = _sched(tmp_db, [], {})
    seen = []
    monkeypatch.setattr(sched, "tick_fleet", lambda want: seen.append(want))
    sched.set_enabled(False)
    sched.tick()
    assert not seen


def test_a_fleet_failure_does_not_stop_the_builtin_being_reconciled(tmp_db, monkeypatch):
    sched = _sched(tmp_db, [], {})

    def boom(want):
        raise RuntimeError("fleet exploded")

    monkeypatch.setattr(sched, "tick_fleet", boom)
    sched.set_enabled(True)
    sched.tick()

    assert sched.last_decision, "the built-in half of the tick never ran"
    assert any("fleet reconcile failed" in e["message"] for e in tmp_db.events(20))


def test_the_application_context_connects_the_scheduler_to_the_fleet(tmp_path, monkeypatch):
    """deps.py builds the scheduler and the fleet separately, and the scheduler
    cannot be handed the fleet at construction time because the fleet needs the
    scheduler's supervisor. A missed assignment there is silent: every algorithm
    would simply never start in the morning."""
    from app import deps
    from app.config import settings

    monkeypatch.setattr(settings, "db_path", tmp_path / "wiring.db")
    context = deps.build_context()
    assert context.sched.fleet is context.fleet


# ── the built-in follows the same rules ──────────────────────────────────────
class ModeSupervisor(FakeSupervisor):
    """A fake with a mode, built the way the real Fleet builds supervisors."""

    def __init__(self, db=None, algo_id=DEFAULT_ALGO, mode_provider=None, strategy_path=None):
        super().__init__()
        self.db = db
        self.algo_id = algo_id
        self.state.mode = "paper"

    def desired_mode(self):
        return (self.db.algo(self.algo_id) or {}).get("mode") or "paper"

    def start(self, trigger="manual"):
        self.state.mode = self.desired_mode()
        return super().start(trigger)


def _builtin_desk(tmp_db, monkeypatch, *, armed: bool, mode: str = "paper"):
    """A scheduler wired as deps.py wires it, at a moment inside the window."""
    from datetime import datetime

    import app.scheduler as scheduler_mod
    from app.fleet import Fleet

    tmp_db.upsert_algo(DEFAULT_ALGO, "GANESH KAVACH 50K", kind="builtin")
    tmp_db.set_algo_fields(DEFAULT_ALGO, enabled=1 if armed else 0, mode=mode)
    fleet = Fleet(tmp_db, supervisor_factory=ModeSupervisor)
    builtin = fleet.get(DEFAULT_ALGO)
    sched = Scheduler(tmp_db, builtin, fleet=fleet)
    sched.set_enabled(True)
    monkeypatch.setattr(
        scheduler_mod, "now_ist", lambda: datetime.strptime(AFTER_WARMUP, "%Y-%m-%d %H:%M")
    )
    return sched, fleet, builtin


def test_an_unarmed_builtin_does_not_start_itself(tmp_db, monkeypatch):
    sched, _, builtin = _builtin_desk(tmp_db, monkeypatch, armed=False)
    sched.tick()
    assert builtin.starts == 0, "the built-in started although nobody pressed Start"
    assert "not armed" in sched.last_decision


def test_an_armed_builtin_starts_at_the_open(tmp_db, monkeypatch):
    sched, _, builtin = _builtin_desk(tmp_db, monkeypatch, armed=True)
    sched.tick()
    assert builtin.starts == 1


def test_the_builtin_cannot_come_up_live_beside_another_live_algorithm(tmp_db, monkeypatch):
    """Two live engines on one Angel account cannot tell their positions apart."""
    sched, fleet, builtin = _builtin_desk(tmp_db, monkeypatch, armed=True, mode="live")
    tmp_db.upsert_algo("og-real", "OG Real", kind="uploaded")
    tmp_db.set_algo_fields("og-real", mode="live")
    fleet.sync()
    other = fleet.get("og-real")
    other.state.running = True
    other.state.mode = "live"

    sched.tick()

    assert builtin.starts == 0, "the scheduler went around the one-live-algorithm guard"
    assert "already trading real money" in sched.last_decision
