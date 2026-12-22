"""The VM's own setup (deploy/): what keeps a restart, a crash or another program from holding up the desk."""
from __future__ import annotations

import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

DEPLOY = Path(__file__).resolve().parent.parent / "deploy"
INSTALL = (DEPLOY / "install.sh").read_text()
TEMPLATE = (DEPLOY / "Caddyfile").read_text()

# The first Caddyfile this desk shipped, comments left out: a VM set up then still has it, with what the installer added.
OLDEST = """api.meridiancapital.example {
	encode zstd gzip
	@blocked {
		not header Origin https://meridian.vercel.app
		not header Origin https://api.meridiancapital.example
		header Origin *
	}
	respond @blocked 403

	reverse_proxy 127.0.0.1:8080 {
		header_up X-Real-IP {remote_host}
		header_up X-Forwarded-For {remote_host}
		header_up X-Forwarded-Proto {scheme}
	}

	header {
		Strict-Transport-Security "max-age=31536000; includeSubDomains"
		X-Content-Type-Options "nosniff"
		X-Frame-Options "DENY"
		Referrer-Policy "no-referrer"
		-Server
	}

	log {
		output file /var/log/caddy/meridian.log {
			roll_size 10MiB
			roll_keep 5
		}
		format console
	}
}
"""


def step(first: str, after: str) -> str:
    """One part of install.sh, exactly as it stands there."""
    assert INSTALL.count(first) == 1, first
    return INSTALL[INSTALL.index(first):INSTALL.index(after, INSTALL.index(first))]


def said(text: str) -> list[str]:
    """A Caddyfile without its comments, blank lines and indents: what it actually says."""
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def block(text: str, opening: str) -> list[str]:
    lines = said(text)
    start = lines.index(opening)
    return lines[start + 1:lines.index("}", start)]


@pytest.fixture
def vm(tmp_path):
    """Runs a part of install.sh with stand-ins for the VM's programs, which note how they were called."""
    tools = tmp_path / "bin"
    tools.mkdir()
    calls = tmp_path / "calls"

    def tool(name: str, body: str = "exit 0") -> None:
        (tools / name).write_text(f'#!/bin/sh\necho "{name} $*" >> "{calls}"\n{body}\n')
        (tools / name).chmod(0o755)

    def run(part: str, **replaced: str) -> subprocess.CompletedProcess:
        calls.write_text("")
        for old, new in replaced.items():
            part = part.replace({"caddyfile": "/etc/caddy/Caddyfile"}[old], new)
        code = 'set -euo pipefail\nwarn() { echo "[!] $*"; }\nlog() { :; }\n' + part + "\necho reached the end\n"
        r = subprocess.run(["bash", "-c", code], capture_output=True, text=True, timeout=30,
                           env={**os.environ, "PATH": f"{tools}:/usr/bin:/bin"})
        assert r.returncode == 0 and r.stdout.endswith("reached the end\n"), r.stdout + r.stderr
        return r

    run.tool, run.calls = tool, lambda: calls.read_text().splitlines()
    return run


CADDY_STEPS = step("# An existing Caddyfile (an update run", 'log "Firewall"')


def test_what_the_desk_reads_waits_out_an_api_restart_and_an_action_never_waits():
    """During a restart every request used to fail at once: 13 of 118 reads in a planned one, 65 of 117 after a crash.
    An action must keep failing at once: a Resume and a Halt held back together could arrive in the wrong order."""
    assert block(TEMPLATE, "@reads {") == ["method GET HEAD", "not path /ws/*"]
    reads, others = (block(TEMPLATE, f"reverse_proxy {m}127.0.0.1:8080 {{") for m in ("@reads ", ""))
    assert reads == ["lb_try_duration 8s", *others] and not any("lb_" in x for x in others)
    lines = said(TEMPLATE)
    routes = [x for x in lines if x.startswith("reverse_proxy ")]
    assert routes == ["reverse_proxy /ws/live 127.0.0.1:8081 127.0.0.1:8080 {", "reverse_proxy @reads 127.0.0.1:8080 {",
                      "reverse_proxy 127.0.0.1:8080 {"]
    # Long enough for a crash (the pause, then a start of up to 5 s), and far less than the 30 s the dashboard's
    # relay gives a read (frontend/app/api/proxy).
    pause = int(re.search(r"^RestartSec=(\d+)$", (DEPLOY / "meridian-api.service").read_text(), re.M)[1])
    assert pause + 5 < 8 < 30


@pytest.mark.parametrize("already", ["nothing yet", "the live feed's address", "both of the feed's steps"])
def test_an_existing_caddyfile_ends_up_saying_what_a_new_one_says(vm, tmp_path, already):
    """An update leaves the VM's Caddyfile in place, so what a new one has is added to it, once."""
    vm.tool("caddy")
    vm.tool("systemctl")
    path = tmp_path / "Caddyfile"
    path.write_text(OLDEST)
    own = CADDY_STEPS.index("# What the desk reads waits out")
    if already == "the live feed's address":
        vm(CADDY_STEPS[:CADDY_STEPS.index("# The live feed's own process")], caddyfile=str(path))
    elif already == "both of the feed's steps":
        vm(CADDY_STEPS[:own], caddyfile=str(path))
    r = vm(CADDY_STEPS, caddyfile=str(path))
    assert said(path.read_text()) == said(TEMPLATE)
    assert "what the desk reads waits" in r.stdout and vm.calls()[-1] == "systemctl reload caddy"
    after = path.read_text()
    vm(CADDY_STEPS, caddyfile=str(path))
    assert path.read_text() == after and vm.calls() == [], "a second update changes nothing and reloads nothing"


def test_a_new_caddyfile_is_left_alone_and_one_edited_by_hand_keeps_its_settings(vm, tmp_path):
    vm.tool("caddy")
    vm.tool("systemctl")
    path = tmp_path / "Caddyfile"
    path.write_text(TEMPLATE)
    vm(CADDY_STEPS, caddyfile=str(path))
    assert path.read_text() == TEMPLATE and vm.calls() == []
    own = "\t\theader_up X-Forwarded-Proto {scheme}\n\t\ttransport http {\n\t\t\tkeepalive 90s\n\t\t}\n"
    path.write_text(OLDEST.replace("\t\theader_up X-Forwarded-Proto {scheme}\n", own))
    vm(CADDY_STEPS, caddyfile=str(path))
    assert path.read_text().count("keepalive 90s") == 2, "the reads' route has the settings of the one it came from"


def test_a_caddyfile_that_caddy_refuses_is_put_back(vm, tmp_path):
    vm.tool("caddy", "exit 1")
    vm.tool("systemctl")
    path = tmp_path / "Caddyfile"
    path.write_text(OLDEST)
    r = vm(CADDY_STEPS, caddyfile=str(path))
    assert path.read_text() == OLDEST and not any(c.startswith("systemctl") for c in vm.calls())
    assert "left the Caddyfile as it was" in r.stdout


def test_the_services_always_come_back_and_are_not_the_first_to_go():
    """The kernel ends the largest process when memory runs out: on a small VM, the trading program. It runs under
    the API's service and inherits its score."""
    for name in ("meridian-api.service", "meridian-feed.service"):
        unit, service = (DEPLOY / name).read_text().split("[Service]")
        assert "\nStartLimitIntervalSec=0\n" in unit, "read from [Unit] only; without it systemd can give up for good"
        assert "\nRestart=always\n" in service and "\nRestartSec=2\n" in service, name
        assert "\nOOMScoreAdjust=-400\n" in service, name
    api = (DEPLOY / "meridian-api.service").read_text()
    assert "\nOOMPolicy=continue\n" in api and "\nKillMode=process\n" in api


def test_caddy_closes_an_idle_connection_before_the_api_does():
    """An action sent on a connection the API is just closing fails with a 502, and Caddy may not send it again."""
    unit = (DEPLOY / "meridian-api.service").read_text().replace("\\\n", " ")          # one command over several lines
    start = re.search(r"^ExecStart=(.+)$", unit, re.M)[1]
    kept_by_caddy = 120                                              # its default; the Caddyfile sets no other
    assert "keepalive" not in TEMPLATE
    assert int(re.search(r"--timeout-keep-alive (\d+) ", start)[1]) > kept_by_caddy


def test_no_program_may_pile_up_unwritten_data():
    """Up to a fifth of memory by default, then written in one go while every other save waits: 19.5 s for 900 MB."""
    lines = [x for x in (DEPLOY / "meridian-sysctl.conf").read_text().splitlines() if x and not x.startswith("#")]
    limits = {k.strip(): int(v) for k, v in (x.split("=") for x in lines)}
    assert limits == {"vm.dirty_background_bytes": 2 << 20, "vm.dirty_bytes": 8 << 20}
    part = step('log "Disk writes', 'log "Operating-system updates')
    assert 'deploy/meridian-sysctl.conf" /etc/sysctl.d/99-meridian.conf' in part, "kept over a reboot"
    assert "sysctl -q -p /etc/sysctl.d/99-meridian.conf" in part and "|| warn" in part, "in force at once"
    assert INSTALL.index('log "Disk writes') < INSTALL.index("systemctl restart meridian-api")


SNAPS = step("# Snaps (Oracle's own agent is one)", 'log "Caddy (TLS termination)"')


@pytest.mark.parametrize(("get", "put", "expected"), [
    ("exit 1", "exit 0", ["snap get system refresh.timer", "snap set system refresh.timer=20:00-21:00"]),
    ("exit 1", "exit 1", ["snap get system refresh.timer", "snap set system refresh.timer=20:00-21:00"]),
    ("echo mon,03:00-04:00", "exit 0", ["snap get system refresh.timer"]),
])
def test_snaps_update_at_night_unless_a_time_was_set_by_hand(vm, get, put, expected):
    vm.tool("snap", f'case "$1" in get) {get};; set) {put};; esac')
    r = vm(SNAPS)
    assert vm.calls() == expected
    assert ("snaps: 20:00-21:00 UTC" in r.stdout) == (len(expected) == 2 and put == "exit 0")


def test_a_machine_without_snaps_is_left_alone(vm):
    vm(SNAPS.replace("command -v snap", "command -v no-such-program"))
    assert vm.calls() == []


def test_the_snaps_hour_is_outside_the_session_and_after_ubuntus_own_updates():
    start, end = re.search(r"refresh\.timer=(\d\d:\d\d)-(\d\d:\d\d) ", SNAPS).groups()
    ist = timezone(timedelta(hours=5, minutes=30))
    for at in (start, end):
        when = datetime(2026, 12, 22, int(at[:2]), int(at[3:]), tzinfo=timezone.utc)      # the VM's clock is UTC
        assert when.astimezone(ist).hour < 8, at
    ubuntu = re.search(r"^OnCalendar=\*-\*-\* (\d\d:\d\d)", (DEPLOY / "apt-daily-upgrade.timer.conf").read_text(), re.M)[1]
    assert ubuntu < start


COMPILE = step('(cd "$APP_DIR/backend" && sudo -u "$APP_USER"', 'log "Environment file"')


def test_the_installer_compiles_the_code_and_a_changed_file_still_runs_as_changed(vm, tmp_path):
    """The service may not write in its own folder, so without this every start compiled everything again."""
    vm.tool("sudo", 'shift 2; exec "$@"')
    root = tmp_path / "app" / "backend"
    (root / ".venv" / "bin").mkdir(parents=True)
    (root / ".venv" / "bin" / "python").symlink_to(sys.executable)
    folders = re.search(r"checked-hash (.+)\)", COMPILE)[1].split()
    imported = {p.name for p in DEPLOY.parent.iterdir() if any(p.glob("*.py"))} - {"tests", "deploy"}   # deploy: run, not imported
    assert set(folders) == imported
    for name in folders:
        (root / name).mkdir()
        (root / name / "mod.py").write_text("X = 1\n")
    r = vm(f'APP_DIR="{tmp_path / "app"}"\nAPP_USER=someone\n{COMPILE}')
    assert "[!]" not in r.stdout and all(list((root / n / "__pycache__").glob("mod.*.pyc")) for n in folders)
    changed = root / "app" / "mod.py"
    then = changed.stat()
    changed.write_text("X = 2\n")                                     # same size, and the same time below
    os.utime(changed, ns=(then.st_atime_ns, then.st_mtime_ns))
    ran = subprocess.run([sys.executable, "-c", "import mod; print(mod.X)"], cwd=root / "app", capture_output=True,
                         text=True, check=True)
    assert ran.stdout.strip() == "2"


def test_code_that_does_not_compile_does_not_stop_the_update(vm, tmp_path):
    vm.tool("sudo", "exit 1")
    (tmp_path / "backend").mkdir()
    r = vm(f'APP_DIR="{tmp_path}"\nAPP_USER=someone\n{COMPILE}')
    assert "[!] Could not compile the code beforehand" in r.stdout
