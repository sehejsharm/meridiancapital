"""The desk's Halt, Resume and Flatten reach the program that is running, from what the status says about it.

The dashboard takes the algorithm's id and kind from ``status.fleet`` and sends the id back. The kind there was
overwritten by the process's own ("program" for "uploaded"), so the dashboard took every program for the retired
built-in, named no algorithm, and was refused (22 Dec 2026). These follow the same path: read the status, act on it.
"""

from __future__ import annotations

import pytest

from tests.auth_helpers import owner_name
from tests.test_operators import OWNER_PIN, client, owner  # noqa: F401 (fixtures)

READS_FILE = ('import sys\nFILE = "gk50k_control.json"\ndef control_state():\n    return {}\n'
              "if __name__ == '__main__':\n    print('--paper' in sys.argv, '--live' in sys.argv)\n")
OLDER = "import sys\nif __name__ == '__main__':\n    print('--paper' in sys.argv, '--live' in sys.argv)\n"


@pytest.fixture
def program(client, owner, monkeypatch, tmp_path):  # noqa: F811
    """Uploads one program and says it is running, as the supervisor would."""
    from app import programs
    from app.deps import ctx

    monkeypatch.setattr(programs, "program_path", lambda algo_id: tmp_path / "programs" / algo_id / f"{algo_id}.py")
    monkeypatch.setenv("MERIDIAN_BUILTIN_RETIRED", "1")

    def make(source: str) -> str:
        r = client.post("/api/algos", json={"name": "Kavach", "algo_id": "kavach", "source": source}, headers=owner)
        assert r.status_code == 200, r.text
        sup = ctx().fleet.get("kavach")
        sup.state.running, sup.state.pid = True, 4242
        real = sup.snapshot
        # What the real supervisor's snapshot says of a program's process (app/supervisor.py).
        monkeypatch.setattr(sup, "snapshot", lambda: {**real(), "running": sup.state.running, "pid": 4242, "kind": "program"})
        return "kavach"

    return make


def _listed(client, owner) -> dict:  # noqa: F811
    return next(a for a in client.get("/api/status", headers=owner).json()["fleet"]["algos"] if a["algo_id"] == "kavach")


def test_the_status_gives_the_algorithms_kind_not_the_processs(client, owner, program):  # noqa: F811
    program(READS_FILE)
    a = _listed(client, owner)
    assert (a["kind"], a["name"], a["running"], a["pid"]) == ("uploaded", "Kavach", True, 4242)
    assert a["control_file"] is True and a["entries_halted"] is False


def test_halt_and_resume_by_the_id_the_status_gives(client, owner, program):  # noqa: F811
    program(READS_FILE)
    target = {"algo_id": _listed(client, owner)["algo_id"]}
    r = client.post("/api/control/halt", json=target, headers=owner)
    assert r.status_code == 200 and "keeps running" in r.json()["detail"], r.text
    assert _listed(client, owner)["entries_halted"] is True
    r = client.post("/api/control/resume", json=target, headers=owner)
    assert r.status_code == 200, r.text
    assert _listed(client, owner)["entries_halted"] is False


def test_an_older_program_is_said_not_to_read_the_file(client, owner, program):  # noqa: F811
    program(OLDER)
    a = _listed(client, owner)
    assert a["control_file"] is False and a["entries_halted"] is False


def test_a_control_that_names_nothing_is_refused_not_guessed(client, owner, program):  # noqa: F811
    """With the built-in retired there is nothing it could mean; it never falls on whatever is running."""
    from app.deps import ctx

    program(READS_FILE)
    for path, body in (("halt", {}), ("resume", {}), ("flatten", {"confirm": "FLATTEN"})):
        r = client.post(f"/api/control/{path}", json=body, headers=owner)
        assert r.status_code == 409 and "choose the algorithm" in r.json()["detail"], path
    assert ctx().fleet.get("kavach").state.running and _listed(client, owner)["entries_halted"] is False


assert OWNER_PIN and owner_name
