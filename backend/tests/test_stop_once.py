"""A program is interrupted once per stop, whoever asks and however often (F5, docs/RISK_REGISTER.md).

On Ctrl-C a program cancels its stop at the exchange, sells and books. A second Ctrl-C lands inside that
sale and kills it there: the trade stays open with nothing resting at the broker. Every caller of
``Supervisor.stop`` used to send its own: Stop pressed twice, Emergency stop after Stop, the 15:25
session end while a stop was still selling, or any of them after the API had restarted.

These run real processes through the real fleet, like tests/test_programs.py.
"""

from __future__ import annotations

import threading
import time

import pytest

from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fleet is a fixture)

# Shaped like the live program: Ctrl-C cancels the resting stop, then sells, which takes seconds. It has no
# handler for a Ctrl-C that lands inside the sale, so that one ends it with a traceback and nothing sold.
SELLER = '''#!/usr/bin/env python3
import argparse, os, time

HERE = os.path.dirname(os.path.abspath(__file__))

def note(name, text="yes"):
    with open(os.path.join(HERE, name), "a") as f:
        f.write(text + "\\n")

def trade(dry_run=True):
    note("running")
    try:
        while True:
            time.sleep(0.05)
    except KeyboardInterrupt:
        note("stop_cancelled")
        time.sleep(SELL_SECONDS)
        note("sold")

SELL_SECONDS = 2.0

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    trade(dry_run=not a.live)
'''

# Hung: it notes every signal it gets and obeys none of them.
DEAF = '''#!/usr/bin/env python3
import argparse, os, signal, time

HERE = os.path.dirname(os.path.abspath(__file__))

def note(sig, _frame):
    with open(os.path.join(HERE, "signals"), "a") as f:
        f.write(signal.Signals(sig).name + "\\n")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    ap.parse_args()
    signal.signal(signal.SIGINT, note)
    signal.signal(signal.SIGTERM, note)
    open(os.path.join(HERE, "running"), "w").write("yes")
    while True:
        time.sleep(0.05)
'''


def _start(fleet, db, source, algo_id="og", mode="paper"):  # noqa: F811
    from app import programs

    register(db, algo_id, source, mode=mode)
    assert fleet.start(algo_id)["ok"] is True
    here = programs.program_path(algo_id).parent
    assert wait_for(lambda: (here / "running").exists())
    time.sleep(0.2)
    return here


def _in_background(fn, *args, **kw):
    out: dict = {}
    t = threading.Thread(target=lambda: out.update(fn(*args, **kw)))
    t.start()
    return t, out


@pytest.mark.parametrize("second", [{"reason": "manual:op"}, {"reason": "emergency stop by op", "force": True}],
                         ids=["stop pressed twice", "emergency stop after stop"])
def test_a_second_stop_does_not_cut_the_sale_short(fleet, tmp_db, second):  # noqa: F811
    here = _start(fleet, tmp_db, SELLER)
    first, first_result = _in_background(fleet.stop, "og", reason="manual:op")
    assert wait_for(lambda: (here / "stop_cancelled").exists())
    second_result = fleet.stop("og", **second)
    first.join(30)
    assert (here / "sold").exists(), "the second stop killed the program inside its own sale"
    assert first_result["ok"] is True and second_result["ok"] is True
    assert fleet.get("og").state.last_exit_code == 0
    said = [e["message"] for e in tmp_db.events(50, algo_id="og")]
    assert sum("with SIGINT" in m for m in said) == 1, "one interrupt per stop"
    assert any("already being stopped" in m and second["reason"] in m for m in said), said


def test_a_restarted_api_does_not_interrupt_a_program_that_is_already_selling(fleet, tmp_db):  # noqa: F811
    from app.supervisor import Supervisor

    here = _start(fleet, tmp_db, SELLER)
    first, _ = _in_background(fleet.stop, "og", reason="manual:op")
    assert wait_for(lambda: (here / "stop_cancelled").exists())
    fresh = Supervisor(tmp_db, algo_id="og")   # what a fresh API process builds: it adopts the program
    assert fresh.state.running and fresh.state.adopted
    assert fresh.stop(reason="session ended", force=True)["ok"] is True
    first.join(30)
    assert (here / "sold").exists(), "the restarted API interrupted the sale"


def test_a_stop_right_after_a_start_waits_until_the_program_can_hear_it(fleet, tmp_db, monkeypatch):  # noqa: F811
    """Python swallows a Ctrl-C now and then while it loads a program's libraries, and there is only one."""
    from app import programs, supervisor

    monkeypatch.setattr(supervisor, "YOUNG_SEC", 5.0, raising=False)
    monkeypatch.setattr(supervisor, "PROGRAM_STOP_GRACE_SEC", 3.0)
    loading = ("import signal, sys, time\nsignal.signal(signal.SIGINT, signal.SIG_IGN)\n"
               "open(sys.argv[0] + '.loading', 'w').close()\ntime.sleep(1.0)\n"
               "signal.signal(signal.SIGINT, signal.default_int_handler)\nprint('PAPER v1', flush=True)\n")
    register(tmp_db, "og", SELLER.replace("import argparse, os, time\n", loading + "import argparse, os\n"))
    assert fleet.start("og")["ok"] is True
    path = programs.program_path("og")
    assert wait_for(lambda: path.with_name(path.name + ".loading").exists())
    began = time.time()
    res = fleet.stop("og")
    assert res["detail"] == "engine stopped gracefully" and time.time() - began < 5, res


def test_a_program_that_never_prints_is_told_to_stop_all_the_same(fleet, tmp_db, monkeypatch):  # noqa: F811
    from app import supervisor

    here = _start(fleet, tmp_db, SELLER)
    monkeypatch.setattr(supervisor, "YOUNG_SEC", 1.0)
    fleet.get("og").state.started_ts = time.time()
    began = time.time()
    assert fleet.stop("og")["ok"] is True and (here / "sold").exists()
    assert 1.0 <= time.time() - began < 5


def test_a_hung_program_is_stepped_up_once_for_everyone(fleet, tmp_db, monkeypatch):  # noqa: F811
    """Joining a stop must not weaken it: a program that ignores Ctrl-C is still ended."""
    from app import supervisor

    monkeypatch.setattr(supervisor, "PROGRAM_STOP_GRACE_SEC", 1.5)
    monkeypatch.setattr(supervisor, "TERM_GRACE_SEC", 1.0)
    here = _start(fleet, tmp_db, DEAF)
    first, _ = _in_background(fleet.stop, "og", reason="manual:op")
    assert wait_for(lambda: (here / "signals").exists())
    t0 = time.time()
    result = fleet.stop("og", reason="emergency stop by op", force=True)
    first.join(30)
    assert (here / "signals").read_text().split() == ["SIGINT", "SIGTERM"]
    assert result["ok"] is True and "killed" in result["detail"]
    assert time.time() - t0 < 6, "the second caller waits out the first one's time, not its own on top"
    assert fleet.is_running("og") is False


def test_a_stop_that_failed_can_be_forced_without_starting_over(fleet, tmp_db, monkeypatch):  # noqa: F811
    from app import supervisor

    monkeypatch.setattr(supervisor, "PROGRAM_STOP_GRACE_SEC", 0.8)
    monkeypatch.setattr(supervisor, "TERM_GRACE_SEC", 0.5)
    here = _start(fleet, tmp_db, DEAF)
    res = fleet.stop("og", reason="manual:op")
    assert res["ok"] is False and "Emergency stop" in res["detail"]
    assert fleet.is_running("og") is True
    res = fleet.stop("og", reason="emergency stop by op", force=True)
    assert res["ok"] is True
    assert (here / "signals").read_text().split() == ["SIGINT", "SIGTERM"]


def test_the_scheduler_cannot_restart_a_program_while_its_stop_is_finishing(fleet, tmp_db):  # noqa: F811
    """The operator's stop was only noted once the wait was over. The scheduler looking in that half second saw
    an armed program that was down, and started it again."""
    from app.scheduler import Scheduler

    here = _start(fleet, tmp_db, SELLER.replace("SELL_SECONDS = 2.0", "SELL_SECONDS = 0.7"))
    tmp_db.set_algo_fields("og", enabled=1)
    sched = Scheduler(tmp_db, fleet.get("gk50k") or fleet.get("og"), fleet=fleet)
    done = threading.Event()

    def tick():
        while not done.is_set():
            sched.tick_fleet(True)
            time.sleep(0.02)

    t = threading.Thread(target=tick)
    t.start()
    try:
        assert fleet.stop("og", reason="manual:op")["ok"] is True
        time.sleep(0.5)
    finally:
        done.set()
        t.join(30)
    assert (here / "running").read_text().split() == ["yes"], "it was started again behind the operator's back"
    assert fleet.is_running("og") is False


def test_a_stop_for_the_day_survives_an_api_restart(fleet, tmp_db):  # noqa: F811
    """Flatten and Halt promise "off for today, armed for the next session". The note lived only in memory, so
    any API restart that day let the scheduler start the program again."""
    from app.fleet import Fleet
    from app.scheduler import Scheduler
    from app.supervisor import Supervisor

    here = _start(fleet, tmp_db, SELLER.replace("SELL_SECONDS = 2.0", "SELL_SECONDS = 0.1"))
    tmp_db.set_algo_fields("og", enabled=1)
    assert fleet.stop("og", reason="flatten from Controls by op")["ok"] is True

    fresh = Fleet(tmp_db, supervisor_factory=Supervisor)   # the API restarts
    sched = Scheduler(tmp_db, fresh.get("gk50k") or fresh.get("og"), fleet=fresh)
    try:
        sched.tick_fleet(True)
        assert fresh.is_running("og") is False, "the scheduler undid the operator's stop"
        assert "operator" in sched.fleet_decisions["og"]
        sched.tick_fleet(False)                              # the session ends: the note is dropped
        assert fresh.get("og").state.manual_override is False
        assert Fleet(tmp_db, supervisor_factory=Supervisor).get("og").state.manual_override is False
    finally:
        if fresh.is_running("og"):
            fresh.stop("og", force=True)
    assert (here / "running").read_text().split() == ["yes"]


def test_two_starts_at_once_run_one_copy(fleet, tmp_db):  # noqa: F811
    """The Start button and the 09:05 scheduler together: both saw it stopped, both started it, and two copies
    traded the same account."""
    from app import programs

    register(tmp_db, "og", SELLER)
    results: list[dict] = []
    gate = threading.Barrier(4)

    def go():
        gate.wait()
        results.append(fleet.start("og"))

    ts = [threading.Thread(target=go) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    here = programs.program_path("og").parent
    assert wait_for(lambda: (here / "running").exists())
    time.sleep(0.8)
    assert (here / "running").read_text().split() == ["yes"], "more than one copy is running"
    assert sum(1 for r in results if r["ok"]) == 1


def test_two_algorithms_started_at_once_cannot_both_go_on_real_money(fleet, tmp_db):  # noqa: F811
    """Each start looked for another live algorithm before the other had started, and found none."""
    register(tmp_db, "one", SELLER, mode="live")
    register(tmp_db, "two", SELLER, mode="live")
    for a in ("one", "two"):
        fleet.get(a)
    results: dict[str, dict] = {}
    gate = threading.Barrier(2)

    def go(a):
        gate.wait()
        results[a] = fleet.start(a)

    ts = [threading.Thread(target=go, args=(a,)) for a in ("one", "two")]
    for t in ts:
        t.start()
    for t in ts:
        t.join(30)
    assert sorted(r["ok"] for r in results.values()) == [False, True], results
    assert any("already trading real money" in str(r.get("detail")) for r in results.values())


def test_the_card_can_say_a_stop_is_under_way(fleet, tmp_db):  # noqa: F811
    here = _start(fleet, tmp_db, SELLER)
    assert fleet.snapshot("og")["stopping"] is None
    first, _ = _in_background(fleet.stop, "og", reason="manual:op")
    assert wait_for(lambda: (here / "stop_cancelled").exists())
    now = fleet.snapshot("og")
    assert now["running"] is True and now["stopping"]["reason"] == "manual:op"
    first.join(30)
    assert fleet.snapshot("og")["stopping"] is None


def test_a_program_that_has_gone_is_shown_stopped_at_once(fleet, tmp_db):  # noqa: F811
    """The end used to be looked for every half second, so "stopped" came up to that long after it."""
    here = _start(fleet, tmp_db, SELLER.replace("SELL_SECONDS = 2.0", "SELL_SECONDS = 0.55"))
    assert fleet.stop("og", reason="manual:op")["ok"] is True
    late = time.time() - (here / "sold").stat().st_mtime
    assert not fleet.get("og").state.running
    assert late < 0.35, f"shown stopped {late:.2f} s after its last act"       # 0.45 with a look at 0.5 s and at 1.0 s
