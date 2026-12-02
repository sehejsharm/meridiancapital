"""The strategy sandbox prototype (backend/sandbox/, ADR 0002).

Static checks run everywhere: the run script asks Docker for every isolation flag,
refuses credential-like settings, and the toy strategy reaches for no network.
The full isolation proof (backend/sandbox/isolation_test.sh) needs a Docker daemon;
it runs here only with MERIDIAN_SANDBOX_DOCKER=1 and is skipped otherwise.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SANDBOX = Path(__file__).resolve().parent.parent / "sandbox"
RUN = SANDBOX / "run.sh"

REQUIRED = ["--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
            "--user=10001:10001", "--pids-limit=64", "--memory=128m", "--memory-swap=128m", "--cpus=0.5",
            "--init", "--mount=type=bind,source=/x/out,target=/out"]


def _flags(network: str) -> list[str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("SANDBOX_")}
    res = subprocess.run(["bash", str(RUN), "flags", network, "/x/out"], capture_output=True, text=True,
                         timeout=20, env=env, check=True)
    return res.stdout.split()


def test_run_script_asks_for_every_isolation_flag():
    flags = _flags("none")
    for f in REQUIRED:
        assert f in flags, f
    assert any(f.startswith("--tmpfs=/tmp:") and "noexec" in f for f in flags)
    assert not any(f.startswith(("--privileged", "--cap-add", "--network=host", "--pid=host", "-v", "--volume"))
                   for f in flags)


def test_gateway_mode_uses_only_the_internal_network():
    flags = _flags("gateway")
    assert "--network=meridian-sbx-gw" in flags and "--network=none" not in flags


def test_run_script_refuses_credential_like_settings_before_docker():
    for name in ("ANGEL_API_KEY", "MERIDIAN_RELAY_SECRET", "BROKER_TOKEN", "TOTP_SEED", "CLIENT_PIN"):
        res = subprocess.run(["bash", str(RUN), "run", "--env", f"{name}=x"], capture_output=True, text=True,
                             timeout=20)
        assert res.returncode == 2 and "refusing" in res.stderr, name


def test_dockerfile_runs_as_an_unprivileged_user_and_carries_only_the_toy():
    text = (SANDBOX / "Dockerfile").read_text()
    assert "USER 10001:10001" in text
    copies = [line for line in text.splitlines() if line.startswith(("COPY", "ADD"))]
    assert copies == ["COPY --chown=root:root --chmod=0444 toy_strategy.py probe.py /app/"]


def test_the_toy_strategy_imports_nothing_that_reaches_a_network():
    tree = ast.parse((SANDBOX / "toy_strategy.py").read_text())
    mods = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    mods |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert mods <= {"__future__", "json", "os", "signal", "sys", "time"}


def test_the_toy_strategy_runs_and_stops_cleanly_outside_docker(tmp_path):
    import sys

    env = {"PATH": os.environ.get("PATH", ""), "TOY_OUT": str(tmp_path), "TOY_TICKS": "2", "TOY_INTERVAL": "0.05"}
    res = subprocess.run([sys.executable, "-I", str(SANDBOX / "toy_strategy.py")], capture_output=True,
                         text=True, timeout=20, env=env)
    assert res.returncode == 0
    assert res.stdout.count('"kind": "tick"') == 2
    assert '"state": "stopped"' in (tmp_path / "status.json").read_text()


@pytest.mark.skipif(os.environ.get("MERIDIAN_SANDBOX_DOCKER") != "1" or not shutil.which("docker"),
                    reason="needs a Docker daemon; set MERIDIAN_SANDBOX_DOCKER=1 to run the isolation proof")
def test_isolation_proof_in_docker(tmp_path):  # pragma: no cover - environment dependent
    res = subprocess.run(["bash", str(SANDBOX / "isolation_test.sh"), "--report", str(tmp_path / "r.json")],
                         capture_output=True, text=True, timeout=900)
    assert res.returncode == 0, res.stdout[-4000:] + res.stderr[-2000:]
