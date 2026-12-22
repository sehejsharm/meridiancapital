"""The algorithm template in docs/templates must stay a program the dashboard can run.

If the dashboard's expectations change (how it recognises a program, how it tells
paper from live, the control file), this fails until docs/PROGRAM_FORMAT.md and the
template are updated with it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from app import programs
from app.algo_store import MAX_SOURCE_BYTES
from app.program_control import FILE_NAME

TEMPLATE = Path(__file__).resolve().parents[2] / "docs" / "templates" / "meridian_program_template.py"


def _source() -> str:
    return TEMPLATE.read_text(encoding="utf-8")


def test_template_is_recognised_as_a_program():
    src = _source()
    assert programs.runtime_of(src) == "program"
    assert programs.mode_arguments(src) == {"paper": ["--paper"], "live": ["--live"]}
    assert programs.missing_packages(src) == []
    assert len(src.encode()) < MAX_SOURCE_BYTES


def test_template_supports_the_desk_control_file():
    src = _source()
    assert FILE_NAME in src and "control_state(" in src


def test_its_startup_settings_are_filed_as_settings(tmp_path):
    """"daily kill : Rs 12,000" was filed as a kill switch that had gone off, at every start."""
    from shared import event_types

    copy = tmp_path / "template_copy.py"
    copy.write_text(_source(), encoding="utf-8")
    run = subprocess.run([sys.executable, "-c", "import template_copy; template_copy.startup_block('paper')"],
                         cwd=tmp_path, capture_output=True, text=True, timeout=60, check=True)
    lines = run.stdout.splitlines()
    assert len(lines) >= 9 and {event_types.classify_line(x) for x in lines} == {"config.loaded"}, lines


def test_template_selftest_passes(tmp_path):
    copy = tmp_path / "template_copy.py"
    copy.write_text(_source(), encoding="utf-8")
    run = subprocess.run(
        [sys.executable, "-I", str(copy), "--selftest"],
        cwd=tmp_path, capture_output=True, text=True, timeout=60,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert " 0 failed" in run.stdout
