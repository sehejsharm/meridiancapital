"""The VM's own setup (deploy/): what keeps a restart, a crash or another program from holding up the desk."""
from __future__ import annotations

import os
import re
import shutil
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


@pytest.mark.parametrize("already", ["nothing yet", "the live feed's address", "both of the feed's steps", "all but the log",
                                     "all but the kept connection"])
def test_an_existing_caddyfile_ends_up_saying_what_a_new_one_says(vm, tmp_path, already):
    """An update leaves the VM's Caddyfile in place, so what a new one has is added to it, once."""
    vm.tool("caddy")
    vm.tool("systemctl")
    path = tmp_path / "Caddyfile"
    path.write_text(OLDEST)
    own = CADDY_STEPS.index("# What the desk reads waits out")
    keys = CADDY_STEPS.index("# What works as a key stays out")
    kept = CADDY_STEPS.index("# The dashboard's server keeps its connection")
    if already == "the live feed's address":
        vm(CADDY_STEPS[:CADDY_STEPS.index("# The live feed's own process")], caddyfile=str(path))
    elif already == "both of the feed's steps":
        vm(CADDY_STEPS[:own], caddyfile=str(path))
    elif already == "all but the log":
        vm(CADDY_STEPS[:keys], caddyfile=str(path))
    elif already == "all but the kept connection":
        vm(CADDY_STEPS[:kept], caddyfile=str(path))
    r = vm(CADDY_STEPS, caddyfile=str(path))
    assert said(path.read_text()) == said(TEMPLATE)
    assert ("what the desk reads waits" in r.stdout) is (not already.startswith("all but"))
    assert ("device secrets and signatures are left out" in r.stdout) is (already != "all but the kept connection")
    assert "kept between clicks" in r.stdout and vm.calls()[-1] == "systemctl reload caddy"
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
    assert "keepalive" not in "\n".join(said(TEMPLATE))
    assert int(re.search(r"--timeout-keep-alive (\d+) ", start)[1]) > kept_by_caddy


def test_the_dashboards_server_keeps_its_connection_and_lets_go_of_it_first():
    """Node closes an unused connection after 4 s, so a click after a look at the page opened a new one. An action sent
    on a connection that Caddy is just closing would fail: the time it is told is well below the one Caddy waits."""
    assert block(TEMPLATE, "@relay {") == ["protocol http/1.1", "not path /ws/*"], "HTTP/2 forbids the header; the feed's is an upgrade"
    said_so = re.search(r'^header @relay Keep-Alive "timeout=(\d+)"$', "\n".join(said(TEMPLATE)), re.M)
    idle_in_caddy = 300                                              # its default; the Caddyfile sets no other
    assert "idle" not in TEMPLATE and "timeouts" not in TEMPLATE
    assert 60 <= int(said_so[1]) <= idle_in_caddy / 2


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


COMPILE = step('(umask 022 && cd "$APP_DIR/backend" && python3 -I -m compileall', 'log "Environment file"')


def test_the_installer_compiles_the_code_and_a_changed_file_still_runs_as_changed(vm, tmp_path):
    """The service may not write in its own folder, so without this every start compiled everything again."""
    vm.tool("python3", f'exec "{sys.executable}" "$@"')          # on the server the service's Python is the system's
    root = tmp_path / "app" / "backend"
    root.mkdir(parents=True)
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
    (tmp_path / "backend" / "app").mkdir(parents=True)
    (tmp_path / "backend" / "app" / "broken.py").write_text("def (")
    r = vm(f'APP_DIR="{tmp_path}"\nAPP_USER=someone\n{COMPILE}')
    assert "[!] Could not compile the code beforehand" in r.stdout


@pytest.mark.parametrize("broken", [False, True])
def test_an_update_says_when_the_quicker_line_to_angel_does_not_load(vm, tmp_path, broken):
    """A program then trades the usual way without a word (tests/test_angel_line.py), so this is where it shows."""
    vm.tool("sudo", 'shift 2; exec "$@"')
    line = tmp_path / "backend" / "angel_line"
    shutil.copytree(DEPLOY.parent / "angel_line", line, ignore=shutil.ignore_patterns("__pycache__"))
    if broken:
        (line / "meridian_angel.py").write_text("import a_package_that_is_not_there\n")
    (tmp_path / "venv" / "bin").mkdir(parents=True)
    (tmp_path / "venv" / "bin" / "python").write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    (tmp_path / "venv" / "bin" / "python").chmod(0o755)
    r = vm(f'APP_DIR="{tmp_path}"\nAPP_USER=someone\nVENV="{tmp_path / "venv"}"\n'
           + step("# A program whose Python cannot load this", 'log "systemd unit"'))
    assert ("[!] The quicker line to Angel does not load" in r.stdout) is broken


def test_what_works_as_a_key_is_not_in_caddys_log():
    """Caddy leaves out Authorization and cookies by itself; the desk's own headers it does not know."""
    fields = said(TEMPLATE)
    log = fields[fields.index("log {"):]
    read = "".join(p.read_text() for p in (DEPLOY.parent / "app").rglob("*.py")).lower()
    left_out = {x.split(">")[-1].split()[0].lower() for x in log if x.endswith(" delete")}
    assert left_out == {"x-meridian-device", "x-meridian-relay", "x-meridian-csrf"}
    assert all(f'"{h}"' in read for h in left_out), "a header was renamed: name it here too"
    assert "replace ticket REDACTED" in log and "wrap console" in log


def test_the_data_folder_is_closed_to_other_users_of_the_machine():
    """systemd sets the mode of a StateDirectory at every start: 0755 unless told otherwise."""
    for name in ("meridian-api.service", "meridian-feed.service"):
        unit = (DEPLOY / name).read_text()
        assert "\nStateDirectory=meridian\n" in unit and "\nStateDirectoryMode=0750\n" in unit, name


@pytest.mark.parametrize("caddyfile, says", [
    ("desk.example.org {\n\trespond 200\n}\n", "An update: the domain and the dashboard's address stay as they are"),
    ("# nothing\n:80 {\n}\n", "names none"), (None, "names none")])
def test_an_update_does_not_ask_for_the_domain_again(vm, tmp_path, caddyfile, says):
    path = tmp_path / "Caddyfile"
    if caddyfile is not None:
        path.write_text(caddyfile)
    part = step('if [[ -n "$DOMAIN" ]]; then\n    sed', "# An existing Caddyfile (an update run")
    r = vm('DOMAIN=""\nDASHBOARD_ORIGIN=""\n' + part, caddyfile=str(path))
    assert says in r.stdout and ("[!]" in r.stdout) is (says == "names none")


def test_the_service_reads_its_code_and_cannot_change_it(vm, tmp_path):
    """Root runs the nightly backup from the installed folder, and trading programs run as the service."""
    vm.tool("chown")
    app = tmp_path / "opt"
    for name, mode in (("backend/deploy/backup.sh", 0o777), ("backend/app/main.py", 0o600), ("own-notes.txt", 0o666),
                       ("backend/.venv/bin/python", 0o775), (".cache/pip/x", 0o600)):
        (app / name).parent.mkdir(parents=True, exist_ok=True)
        (app / name).write_text("x")
        (app / name).chmod(mode)
    vm(f'APP_DIR="{app}"\nAPP_USER="svc"\n' + step("# The code is root's and the service only reads it", "# Compiled here, once"))
    mode = {str(p.relative_to(app)): p.stat().st_mode & 0o777 for p in app.rglob("*")} | {".": app.stat().st_mode & 0o777}
    assert mode["."] == mode["backend"] == mode["backend/app"] == 0o750
    assert mode["backend/deploy/backup.sh"] == 0o750 and mode["backend/app/main.py"] == mode["own-notes.txt"] == 0o640
    assert mode["backend/.venv/bin/python"] == 0o775 and mode[".cache/pip/x"] == 0o600, "pip's own business"
    root, service = (" ".join(c for c in vm.calls() if c.startswith(who)) for who in ("chown -h root:svc ", "chown -R svc:svc "))
    assert "backend/deploy/backup.sh" in root and "backend/app/main.py" in root and ".venv" not in root and ".cache" not in root
    assert service.split()[3:] == [f"{app}/backend/.venv", f"{app}/.cache"]


def test_root_runs_none_of_the_services_python_at_night():
    """The packages in the service's Python are the service account's to change."""
    for unit in DEPLOY.glob("*.service"):
        text = unit.read_text()
        if "\nUser=root\n" not in text:
            continue
        script = DEPLOY / re.search(r"ExecStart=/bin/bash /opt/meridian/backend/deploy/(\S+)", text)[1]
        assert ".venv" not in script.read_text(), script.name
    assert "-u \"$APP_USER\" \"$APP_DIR/backend/.venv/bin/python\" -m compileall" not in INSTALL


def test_the_look_at_the_server_gives_nothing_away_and_changes_nothing(tmp_path):
    """deploy/server_check.py: its report is copied out of the server, and it is run as root on the one that trades."""
    from shared.db import Database

    data, app, etc = (tmp_path / d for d in ("var/lib/meridian", "opt/meridian/backend/app", "etc/meridian"))
    for d in (data, app, etc, tmp_path / "etc/caddy", tmp_path / "var/log/caddy"):
        d.mkdir(parents=True)
    kept = {"MERIDIAN_JWT_SECRET": "jwt-" + "s" * 40, "MERIDIAN_RELAY_SECRET": "short-relay", "ANGEL_API_KEY": "angel-key-77",
            "ANGEL_PASSWORD": "4711", "MERIDIAN_TELEGRAM_BOT_TOKEN": "12345:telegram-token", "MERIDIAN_MISSPELT": "typed-by-hand",
            "MERIDIAN_OPERATOR": "the-owners-name", "ANGEL_API_KEY__SECRET_STRATEGY": "own-key-88",
            "ANGEL_PASSWORD__SECRET_STRATEGY": "5822", "ANGEL_APIKEY__SECRET_STRATEGY": "typed-wrong-99"}
    (etc / "meridian.env").write_text("".join(f"{k}={v}\n" for k, v in kept.items()) + "MERIDIAN_TRADING_MODE=live\n")
    (app / "config.py").write_text(" ".join(k for k in (*kept, "MERIDIAN_TRADING_MODE") if k != "MERIDIAN_MISSPELT" and "__" not in k))
    (tmp_path / "etc/caddy/Caddyfile").write_text(OLDEST.replace("api.meridiancapital.example", "private-name.example.org"))
    site = app.parent / ".venv/lib/python3.12/site-packages"
    for package in ("uvicorn-0.34.0", "pyasn1_modules-0.4.1", "numpy-2.5.5", "colorama-0.4.6"):
        (site / f"{package}.dist-info").mkdir(parents=True)
    (app.parent / ".venv/pyvenv.cfg").write_text("home = /usr/bin\nversion = 3.12.3\n")
    (app.parent / "requirements.lock").write_text(
        "uvicorn==0.34.0 \\\n    --hash=sha256:aa\npyasn1-modules==0.4.2 \\\n    --hash=sha256:bb\nabsent==1.0\n"
        "numpy==2.4.6 ; python_full_version < '3.12' \\\n    --hash=sha256:cc\nnumpy==2.5.5 ; python_full_version >= '3.12'\n")
    db = Database(tmp_path.with_name(tmp_path.name + "-made") / "meridian.db")
    db.upsert_algo("secret-strategy", "Secret Strategy")
    db.add_event("info", "an event nobody else should read")
    with db.conn() as c:
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    shutil.copy(db.path, data / "meridian.db")               # as while the desk is down: no side files, and none may appear
    was = {p: (p.stat().st_mtime_ns, p.stat().st_mode) for p in tmp_path.rglob("*")}
    r = subprocess.run([sys.executable, "-I", str(DEPLOY / "server_check.py"), "--root", str(tmp_path)],
                       capture_output=True, text=True, timeout=120)
    assert r.returncode == 0 and r.stderr == "", r.stderr
    for value in (*kept.values(), "private-name", "ecret", "nobody else"):
        assert value not in r.stdout.replace("_SECRET", "").replace("secrets", "").replace("a secret", ""), value
    assert "ok   MERIDIAN_JWT_SECRET: there" in r.stdout and "LOOK MERIDIAN_RELAY_SECRET: there, and short" in r.stdout
    assert "BAD  MERIDIAN_DATA_KEY: missing" in r.stdout and "TRADING_MODE=live" in r.stdout
    assert "perhaps misspelt: ANGEL_APIKEY__..., MERIDIAN_MISSPELT\n" in r.stdout and "STRATEGY" not in r.stdout
    assert "BAD  programs with an Angel login of their own: 1, not complete: 1 (those are not started)" in r.stdout
    assert ("LOOK 2 of 4 Python packages are not at the tested versions: absent missing (tested: 1.0), "
            "pyasn1-modules 0.4.1 (tested: 0.4.2). On an evening:") in r.stdout
    assert "approved devices: 0" in r.stdout and "holds the secrets of signed-in devices" in r.stdout
    assert {p: (p.stat().st_mtime_ns, p.stat().st_mode) for p in tmp_path.rglob("*")} == was


def test_the_settings_file_is_read_as_data(tmp_path):
    """Sourced, a passphrase with a space, a "$" or an "&" in it was run as a command, and what bash could not run it
    printed on the screen."""
    ran, env = tmp_path / "ran", tmp_path / "meridian.env"
    env.write_text("# A=comment\n\nMERIDIAN_PASSWORD_HASH=pbkdf2$310000$salt$hash=\nPHRASE=correct horse $HOME battery  \n"
                   f"HOOK=https://hook.example/x?a=1&b=2;touch {ran}\nTICKS=`touch {ran}`$(touch {ran})\n"
                   "ONE='it is quoted'\nTWO=\"a $b\"\n  SPACED = x \nEMPTY=\nQUOTE='\nLAST=no line end")
    out = subprocess.run(["bash", "-euc", 'source "$1"; load_settings "$2"; env -0', "x", str(DEPLOY / "env.sh"), str(env)],
                         env={"PATH": os.environ["PATH"], "HOME": "/root"}, capture_output=True, text=True, check=True)
    got = dict(x.split("=", 1) for x in out.stdout.split("\0") if x)
    assert got["MERIDIAN_PASSWORD_HASH"] == "pbkdf2$310000$salt$hash="
    assert (got["PHRASE"], got["ONE"], got["TWO"], got["SPACED"]) == ("correct horse $HOME battery", "it is quoted", "a $b", "x")
    assert got["HOOK"] == f"https://hook.example/x?a=1&b=2;touch {ran}" and got["TICKS"].startswith("`touch")
    assert (got["EMPTY"], got["QUOTE"], got["LAST"]) == ("", "'", "no line end")
    assert "A" not in got and not ran.exists() and not out.stderr
    for name in ("diagnose.sh", "devices.sh"):
        text = (DEPLOY / name).read_text()
        assert "load_settings" in text and "set -a" not in text, name


def test_a_move_leaves_nothing_running_on_the_old_server(tmp_path):
    """The old VM's hourly backup went on after a move: copies of a database nobody wrote to any more, in the place the
    new VM's are kept, and a restore takes the newest one there."""
    from shared.db import Database

    deploy, data, tools, home = (tmp_path / d for d in ("deploy", "data", "bin", "home"))
    shutil.copytree(DEPLOY, deploy)
    script = deploy / "migrate.sh"
    script.write_text(script.read_text().replace("[[ $EUID -eq 0 ]] ||", "true ||", 1))
    db = Database(data / "meridian.db")
    db.add_event("info", "the last line before the move")
    env_file = tmp_path / "meridian.env"
    env_file.write_text(f"MERIDIAN_DATA_DIR={data}\n")
    for d in (tools, home):
        d.mkdir()
    calls = tmp_path / "calls"
    for name, body in {"systemctl": f'echo "$*" >> {calls}', "getent": f'echo "x:x:0:0::{home}:/bin/sh"', "chown": "exit 0",
                       "pgrep": "exit 1", "curl": 'echo "{}"', "id": "exit 0"}.items():
        (tools / name).write_text(f"#!/bin/sh\n{body}\n")
        (tools / name).chmod(0o755)
    (tmp_path / "app/backend/.venv/bin").mkdir(parents=True)
    (tmp_path / "app/backend/.venv/bin/python").symlink_to(sys.executable)
    env = {**os.environ, "PATH": f"{tools}:/usr/bin:/bin", "MERIDIAN_ENV_FILE": str(env_file), "MERIDIAN_APP_DIR": str(tmp_path / "app")}

    def move(*args: str) -> str:
        calls.write_text("")
        r = subprocess.run(["bash", str(script), *args], env=env, capture_output=True, text=True, timeout=60)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    ours = {"meridian-api", "meridian-feed", *(p.name for p in DEPLOY.glob("*.timer"))}
    assert len(ours) >= 5
    said = move("export")
    assert {c.removeprefix("disable --now ") for c in calls.read_text().splitlines()} == ours
    assert "migrate.sh resume" in said and len(list(home.glob("meridian-move-*.tar.gz"))) == 1
    move("resume")
    assert {c.removeprefix("enable --now ") for c in calls.read_text().splitlines()} == ours


def pinned(text: str) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for name, version in re.findall(r"^([\w.-]+)(?:\[\w+\])?==([^\s;\\#]+)", text, re.M):
        out.setdefault(re.sub(r"[-_.]+", "-", name).lower(), set()).add(version)
    return out


def test_a_new_server_gets_the_packages_that_were_tested():
    """Most packages on a server were whatever was newest on the day it was set up: nobody had tested them together."""
    lock = (DEPLOY.parent / "requirements.lock").read_text()
    asked, locked = pinned((DEPLOY.parent / "requirements.txt").read_text()), pinned(lock)
    assert len(asked) >= 11 and {n: v for n, v in locked.items() if n in asked} == asked, "make requirements.lock again (requirements.txt says how)"
    entries = [e for e in re.split(r"\n(?=\S)", lock) if "==" in e.splitlines()[0]]
    assert len(entries) > 40 and all("--hash=sha256:" in e for e in entries)
    ci = (DEPLOY.parent.parent / ".github/workflows/ci.yml").read_text()
    assert "-r requirements.txt" not in ci and "-r backend/requirements.txt" not in ci and "../backend/requirements.txt" not in ci


PACKAGE_STEPS = step('log "Python packages"', 'log "Application code"')


@pytest.mark.parametrize("server", ["new", "running", "running, asked to", "running, PyPI out of reach"])
def test_packages_come_before_the_code_and_a_running_servers_change_only_when_asked(vm, tmp_path, server):
    """With PyPI out of reach an update left the new code with the old packages, for the next restart to find."""
    assert INSTALL.index('log "Python packages"') < INSTALL.index('log "Application code"') < INSTALL.index("systemctl restart meridian-api")
    app, repo = tmp_path / "app", tmp_path / "repo"
    (app / "backend/.venv/bin").mkdir(parents=True)
    shutil.copytree(DEPLOY.parent, repo / "backend", ignore=lambda d, names: [n for n in names if not n.startswith("requirements")])
    me = subprocess.run("id -un; id -gn", shell=True, capture_output=True, text=True).stdout.split()
    vm.tool("chown")
    vm.tool("install", 'for f in "$@"; do last=$f; done; cp "$7" "$8" "$last"')
    vm.tool("sudo", f'shift 2; case "$*" in *"-m venv"*) exit 0;; *"import uvicorn"*) exit {1 if server == "new" else 0};; '
                    f'*"pip install"*) exit {1 if "reach" in server else 0};; esac')
    part = (f"APP_DIR={app} APP_USER={me[0]} REPO_DIR={repo} PACKAGES={int('asked' in server)}\n"
            + PACKAGE_STEPS.replace("exit 5", "echo ended with 5; echo 'reached the end'; exit 0"))
    r = vm(part)
    asked = [c for c in vm.calls() if "pip install" in c]
    assert len(asked) == 1
    if server in ("new", "running, asked to"):
        assert asked[0].endswith(f"--only-binary :all: --require-hashes -r {app}/.cache/requirements.lock")
    else:
        assert asked[0].endswith(f" -r {app}/.cache/requirements.txt") and "--require-hashes" not in asked[0]
    assert ("ended with 5" in r.stdout) is ("reach" in server)
    if "reach" in server:
        assert "The code was not touched" in r.stderr
