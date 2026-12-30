"""The desk names a program by the version its file says, never by the count of uploads.

30 Dec 2026: the owner put v24 back after v25 and the desk called it v27.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app import program_version
from tests.test_algo_meta import V1, _upload, owner  # noqa: F401
from tests.test_operators import client  # noqa: F401

CASES = json.loads((Path(__file__).parent / "program_versions.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CASES, ids=[c["why"] for c in CASES])
def test_reads_what_the_file_says(case):
    assert program_version.read(case["source"]) == {k: case[k] for k in ("program_version", "program_label")}


def test_a_secret_in_the_version_line_is_never_shown():
    seed = "JBSWY3DPEHPK3PXPJBSWY3DPEH"
    assert program_version.read(f'VERSION = "{seed}"\n')["program_label"] is None


def _program(n: int, label: str) -> str:
    return V1 + f'\nVERSION = "{label}"\n# v{n - 1}: before\n# v{n}: this one\n'


def test_v24_put_back_after_v25_is_v24(client, owner):  # noqa: F811
    v24, v25 = _program(24, "config5-v17-3L"), _program(25, "config6-v1")
    first = _upload(client, owner, v24)
    _upload(client, owner, v25)
    back = _upload(client, owner, v24)
    assert (back["version"], back["program_version"], back["program_label"]) == (3, "v24", "Config #5 v17-3L")

    algo_id = back["algo_id"]
    algo = client.get(f"/api/algos/{algo_id}", headers=owner).json()
    assert [(v["version"], v["program_version"]) for v in algo["versions"]] == [(3, "v24"), (2, "v25"), (1, "v24")]
    assert (algo["active"]["version"], algo["active"]["program_version"]) == (3, "v24")
    one = client.get(f"/api/algos/{algo_id}/versions/{first['version_id']}", headers=owner).json()
    assert one["program_version"] == "v24"
    diff = client.get(f"/api/algos/{algo_id}/diff?a={first['version_id'] + 1}&b={back['version_id']}", headers=owner).json()
    assert (diff["a"]["program_version"], diff["b"]["program_version"]) == ("v25", "v24")

    client.post(f"/api/algos/{algo_id}/activate", headers=owner, json={"version_id": first["version_id"]})
    rows = client.get(f"/api/audit?algo_id={algo_id}", headers=owner).json()["rows"]
    details = " | ".join(r["detail"] for r in rows)
    assert "v25 (upload 2) → v24 (upload 3)" in details and "-> v24 (upload 1)" in details
    assert "v3" not in details


def test_a_page_never_fails_on_it(monkeypatch):
    class Broken:
        path = "nowhere"

        def version(self, _):
            raise RuntimeError("no database")

    assert program_version.of(Broken(), {"id": 991, "version": 4}) == program_version.NOTHING
    assert program_version.name(Broken(), {"id": 991, "version": 4}) == "upload 4"
    assert program_version.of(None, None) == program_version.NOTHING
