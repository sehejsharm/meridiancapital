"""Standalone trading programs run exactly as written.

These start real processes through the real fleet and supervisor: the
program receives the operator's mode as it would on the command line, its
output lands in the event log, Ctrl-C stops it the way it expects, and an API
restart recognises it rather than starting a second copy.
"""

from __future__ import annotations

import time

import pytest

PROGRAM = '''#!/usr/bin/env python3
"""A trader shaped like the operator's own: argparse flags, prints, Ctrl-C."""
import argparse, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))

def trade(dry_run=True):
    print("\\x1b[32mconnected to Angel One\\x1b[0m", flush=True)
    print(f"ORDER FILLED BUY 65 x NIFTY-TEST dry_run={dry_run}", flush=True)
    print("WARN candle feed throttled - backing off", flush=True)
    try:
        while True:
            time.sleep(0.05)
    except KeyboardInterrupt:
        open(os.path.join(HERE, "stopped.txt"), "w").write("clean")
        print("stopped by user.", flush=True)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    open(os.path.join(HERE, "argv.txt"), "w").write(" ".join(sys.argv[1:]))
    if a.live:
        trade(dry_run=False)
    elif a.paper:
        trade(dry_run=True)
'''


@pytest.fixture
def fleet(tmp_db, tmp_path, monkeypatch):
    from app import programs
    from app.fleet import Fleet
    from app.supervisor import Supervisor

    monkeypatch.setattr(programs, "PROGRAM_DIR", tmp_path / "programs")
    f = Fleet(tmp_db, supervisor_factory=Supervisor)
    yield f
    for sup in f.all().values():
        if sup.state.running:
            sup.stop(force=True)


def register(db, algo_id, source, mode="paper"):
    db.upsert_algo(algo_id, algo_id, kind="uploaded")
    vid = db.add_version(algo_id, source, "sha", "tester")
    db.set_algo_fields(algo_id, active_version=vid, mode=mode)


def wait_for(cond, timeout=10.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


# ── classification, from the text alone ──────────────────────────────────────
def test_the_operators_kind_of_file_is_a_program():
    from app.programs import mode_arguments, runtime_of

    assert runtime_of(PROGRAM) == "program"
    assert mode_arguments(PROGRAM) == {"paper": ["--paper"], "live": ["--live"]}


def test_a_strategy_module_is_still_a_strategy():
    from pathlib import Path

    from app.programs import runtime_of

    assert runtime_of(Path("engine/builtin_gk50k.py").read_text()) == "strategy"


def test_a_file_that_neither_trades_nor_runs_is_invalid():
    from app.programs import runtime_of

    assert runtime_of("NAME = 'x'\n") == "invalid"


# ── running one ──────────────────────────────────────────────────────────────
def test_a_program_runs_as_written_on_paper(fleet, tmp_db):
    from app import programs

    register(tmp_db, "og", PROGRAM, mode="paper")
    res = fleet.start("og")
    assert res["ok"] is True, res
    here = programs.program_path("og").parent
    assert wait_for(lambda: (here / "argv.txt").exists())
    assert (here / "argv.txt").read_text() == "--paper"


def test_real_money_reaches_the_program_as_live(fleet, tmp_db):
    from app import programs

    register(tmp_db, "og", PROGRAM, mode="live")
    assert fleet.start("og")["ok"] is True
    here = programs.program_path("og").parent
    assert wait_for(lambda: (here / "argv.txt").exists())
    assert (here / "argv.txt").read_text() == "--live"


def test_its_output_reaches_the_journal(fleet, tmp_db):
    from app.program_output import ProgramOutput

    register(tmp_db, "og", PROGRAM)
    fleet.start("og")
    follower = ProgramOutput(tmp_db, fleet)

    def seen():
        follower.pump()
        return any("ORDER FILLED" in e["message"] for e in tmp_db.events(50, algo_id="og"))

    assert wait_for(seen), "the program's output never reached the event log"
    events = {e["message"]: e["level"] for e in tmp_db.events(50, algo_id="og")}
    assert "connected to Angel One" in events, "colour codes must be stripped"
    assert events["WARN candle feed throttled - backing off"] == "warn"


REFUSES = """import argparse, time

def trade(dry_run=True):
    print("connecting to Angel One", flush=True)
    time.sleep(0.4)
    print("[IP CHECK] real IP 1.2.3.4 is not the one registered", flush=True)
    raise SystemExit("Refusing to trade with an unregistered IP. Fix the two items above and rerun.")

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
    a = ap.parse_args()
    trade(dry_run=not a.live)
"""


def test_why_a_program_gave_up_reaches_the_journal_after_it_exits(fleet, tmp_db):
    """Its last words come after the follower's last read; they used to be
    dropped with the run, leaving a stopped card and no cause anywhere."""
    from app.program_output import ProgramOutput

    register(tmp_db, "quits", REFUSES)
    assert fleet.start("quits")["ok"] is True
    follower = ProgramOutput(tmp_db, fleet)
    assert wait_for(lambda: follower.pump() or any(
        "connecting" in e["message"] for e in tmp_db.events(20, algo_id="quits")))
    sup = fleet.get("quits")
    assert wait_for(lambda: (sup.refresh(), not sup.state.running)[1]), "it should have exited"
    follower.pump()
    messages = [e["message"] for e in tmp_db.events(20, algo_id="quits")]
    assert any(m.startswith("Refusing to trade with an unregistered IP") for m in messages), messages
    assert any("[IP CHECK]" in m for m in messages), messages
    assert follower.pump() == 0, "a finished run is read once, not again"


def test_the_card_carries_todays_last_lines_of_this_run(fleet, tmp_db):
    from app.routers.algos import RECENT_LINES, _recent

    for i in range(RECENT_LINES + 3):
        tmp_db.add_event("info", f"line {i}", source="program", algo_id="og")
    tmp_db.add_event("info", "someone else's", source="program", algo_id="other")
    lines = _recent(tmp_db, "og", {"running": False})
    assert [ln["message"] for ln in lines] == [f"line {i}" for i in range(3, RECENT_LINES + 3)]
    assert _recent(tmp_db, "og", {"running": True, "uptime_sec": -60.0}) == [], \
        "while it runs, an earlier run's lines are not this run's"


def test_stopping_sends_ctrl_c_so_the_program_can_clean_up(fleet, tmp_db):
    from app import programs

    register(tmp_db, "og", PROGRAM)
    fleet.start("og")
    here = programs.program_path("og").parent
    assert wait_for(lambda: (here / "argv.txt").exists())
    time.sleep(0.3)
    res = fleet.stop("og", reason="test")
    assert res["ok"] is True
    assert (here / "stopped.txt").read_text() == "clean", "the program was killed, not interrupted"


SLOW_EXIT = PROGRAM.replace(
    'open(os.path.join(HERE, "stopped.txt"), "w").write("clean")',
    'time.sleep(1.5); open(os.path.join(HERE, "stopped.txt"), "w").write("clean")',
)


def test_a_program_gets_longer_to_square_off_than_an_engine(fleet, tmp_db, monkeypatch):
    """Its Ctrl-C handler sells and books before exiting; SIGTERM mid-way would
    leave the booking half done."""
    from app import programs, supervisor

    monkeypatch.setattr(supervisor, "STOP_GRACE_SEC", 0.5)
    monkeypatch.setattr(supervisor, "PROGRAM_STOP_GRACE_SEC", 6.0)
    register(tmp_db, "slow", SLOW_EXIT)
    fleet.start("slow")
    here = programs.program_path("slow").parent
    assert wait_for(lambda: (here / "argv.txt").exists())
    time.sleep(0.3)
    res = fleet.stop("slow", reason="test")
    assert res["ok"] is True and "gracefully" in res["detail"]
    assert (here / "stopped.txt").read_text() == "clean", "cut off before it finished squaring off"


# A sale takes a moment, and a second Ctrl-C in the middle of it ends the program there: SELLING never
# gets as far as writing stopped.txt.
SELLING = SLOW_EXIT.replace(
    "    except KeyboardInterrupt:\n",
    "    except KeyboardInterrupt:\n        open(os.path.join(HERE, 'selling.txt'), 'w').write('x')\n",
)


def _start_selling(fleet, tmp_db, algo_id="slow"):
    """Start a program, press Stop in a thread, and return once it is in the middle of its sale."""
    import threading

    from app import programs

    register(tmp_db, algo_id, SELLING)
    fleet.start(algo_id)
    here = programs.program_path(algo_id).parent
    assert wait_for(lambda: (here / "argv.txt").exists())
    time.sleep(0.3)
    first: dict = {}
    t = threading.Thread(target=lambda: first.update(fleet.stop(algo_id, reason="the operator")))
    t.start()
    assert wait_for(lambda: (here / "selling.txt").exists())
    return here, t, first


def test_a_second_stop_waits_for_the_first_instead_of_interrupting_the_sale(fleet, tmp_db):
    """Stop pressed twice, Emergency stop after Stop, the session's end during a Stop: each sent another
    Ctrl-C, which killed the program in the middle of its sale with the trade open."""
    here, t, first = _start_selling(fleet, tmp_db)
    second = fleet.stop("slow", reason="emergency stop", force=True)
    t.join()
    assert (here / "stopped.txt").read_text() == "clean", "the second stop cut the sale off"
    assert first["ok"] is True and second == first
    said = [e["message"] for e in tmp_db.events(50) if e["source"] == "supervisor"]
    assert sum("with SIGINT" in m for m in said) == 1
    assert any("waiting for it, not interrupting it" in m for m in said)


# Takes no notice of Ctrl-C: only SIGTERM ends it, and nothing is sold on the way.
STUCK = PROGRAM.replace(
    "def trade(dry_run=True):\n",
    "def trade(dry_run=True):\n    import signal; signal.signal(signal.SIGINT, signal.SIG_IGN)\n",
)


@pytest.mark.parametrize("mode", ["live", "paper"])
def test_a_program_cut_off_while_stopping_is_not_simply_called_stopped(fleet, tmp_db, monkeypatch, mode):
    """"Stopped" was the whole answer, with a real trade perhaps still open and nobody told."""
    from app import notify, programs, supervisor

    monkeypatch.setattr(supervisor, "PROGRAM_STOP_GRACE_SEC", 1.0)
    register(tmp_db, "stuck", STUCK, mode=mode)
    assert fleet.start("stuck")["ok"] is True
    here = programs.program_path("stuck").parent
    assert wait_for(lambda: (here / "argv.txt").exists())
    time.sleep(0.3)
    res = fleet.stop("stuck", reason="test")
    alerts = [notify.classify(e) for e in tmp_db.events(50, algo_id="stuck")]
    real = mode == "live"
    assert res["ok"] is True, "it is down"
    assert bool(res.get("cut_off")) is real and ("check the Angel One app" in res["detail"]) is real
    assert (("cut_off", "critical") in alerts) is real


def test_a_stop_after_an_api_restart_does_not_interrupt_the_sale_either(fleet, tmp_db):
    """The API that sent the first Ctrl-C is gone; the one that adopted the program must know it was sent."""
    from app.supervisor import Supervisor

    here, t, _first = _start_selling(fleet, tmp_db)
    adopted = Supervisor(tmp_db, algo_id="slow")
    assert adopted.state.adopted and adopted.state.running
    adopted.stop(reason="pressed again after the restart")
    t.join()
    assert (here / "stopped.txt").read_text() == "clean", "the stop after the restart cut the sale off"


def test_a_new_run_can_be_stopped_like_the_last_one(fleet, tmp_db):
    """What was remembered about the last stop must not make the next one do nothing."""
    from app import programs

    register(tmp_db, "og", PROGRAM)
    here = programs.program_path("og").parent
    for _ in range(2):
        (here / "argv.txt").unlink(missing_ok=True)
        (here / "stopped.txt").unlink(missing_ok=True)
        assert fleet.start("og")["ok"] is True
        assert wait_for(lambda: (here / "argv.txt").exists())
        time.sleep(0.3)
        assert fleet.stop("og", reason="test")["ok"] is True
        assert (here / "stopped.txt").read_text() == "clean"


def test_the_scheduler_cannot_restart_a_program_while_it_is_being_stopped(fleet, tmp_db):
    """Its tick can land between the program's exit and the end of the Stop request."""
    _here, t, _first = _start_selling(fleet, tmp_db)
    assert fleet.get("slow").state.manual_override is True, "held down only after it had gone"
    t.join()
    assert fleet.get("slow").state.manual_override is True


def test_an_api_restart_recognises_a_running_program(fleet, tmp_db):
    """Otherwise the scheduler would start a second copy trading the account."""
    from app.supervisor import _is_engine

    register(tmp_db, "og", PROGRAM)
    fleet.start("og")
    pid = fleet.get("og").state.pid
    assert wait_for(lambda: _is_engine(pid))


def test_a_new_version_runs_from_the_same_folder(fleet, tmp_db):
    """A program keeps its state beside itself; a re-upload must not strand it."""
    from app import programs

    first = programs.materialise_program("og", PROGRAM)
    second = programs.materialise_program("og", PROGRAM + "\n# v2\n")
    assert first == second


# ── refusing what cannot be run safely ───────────────────────────────────────
def test_a_program_with_no_paper_switch_is_not_started(fleet, tmp_db):
    """Started 'on paper', a program that cannot be told so might trade live."""
    blind = PROGRAM.replace('"--paper"', '"--dry"').replace('"--live"', '"--real"')
    register(tmp_db, "blind", blind)
    res = fleet.start("blind")
    assert res["ok"] is False
    assert "paper from live" in res["detail"]


def test_a_program_reading_the_mode_from_the_environment_is_accepted():
    from app.programs import mode_arguments

    src = 'import os\nLIVE = os.environ["MERIDIAN_TRADING_MODE"] == "live"\nif __name__ == "__main__":\n    pass\n'
    assert mode_arguments(src) == {"paper": [], "live": []}


def test_a_missing_package_is_named_with_the_install_command(fleet, tmp_db):
    register(tmp_db, "needy", "import surely_not_installed_pkg\n" + PROGRAM)
    res = fleet.start("needy")
    assert res["ok"] is False
    assert "surely_not_installed_pkg" in res["detail"] and "pip install" in res["detail"]


def test_the_operators_imports_are_all_in_the_vm_requirements():
    """SmartApi, pandas, pyotp and colorama — colorama was missing, so the
    operator's script would have died on its first import."""
    import re
    from pathlib import Path

    from app.programs import PIP_NAMES

    declared = {
        re.split(r"[=<>\[ ]", line.strip())[0].lower()
        for line in Path("requirements.txt").read_text().splitlines()
        if line.strip() and not line.startswith("#")
    }
    for module in ("pandas", "colorama", "pyotp", "SmartApi"):
        assert PIP_NAMES.get(module, module).lower() in declared, f"{module} is not installed on the VM"
    # Imported by SmartApi's smartConnect.py but missing from its own metadata:
    # without it the engine cannot log in at all.
    assert "logzero" in declared


def test_an_uploaded_program_is_labelled_not_gated(tmp_path, monkeypatch):
    import os

    from fastapi.testclient import TestClient

    from app import deps
    from app.config import settings
    from tests.test_api import PASSWORD, FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "up.db")
    monkeypatch.setattr(settings, "password_hash", os.environ["MERIDIAN_PASSWORD_HASH"])
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)
    from app.main import app

    with TestClient(app) as c:
        from tests.auth_helpers import token as sign_in

        tok = sign_in(c, PASSWORD)
        h = {"Authorization": f"Bearer {tok}"}
        body = c.post("/api/algos", json={"name": "OG Real", "source": PROGRAM}, headers=h).json()
        assert body["kind"] == "program"
        algo = c.get(f"/api/algos/{body['algo_id']}", headers=h).json()
        assert algo["runtime_kind"] == "program"
        assert algo["gate"]["status"] == "program"
