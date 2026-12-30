"""What can only be seen on the server itself, in one report that is safe to pass on.

    cd ~/meridiancapital && sudo python3 -I backend/deploy/server_check.py

It reads and changes nothing: no file is written, no service is touched, no program is spoken to. It is light enough
for market hours (the check of the whole database waits until the market is closed).

What it never prints: a setting's value (only whether it is there; the few that say how the desk runs are listed in
SHOWN), an address, an account, an algorithm's name, a trade or an amount.

Each line starts with what it means: "ok", "LOOK" (worth a decision), "BAD" (put it right) or "  ?" (not to be found out).
"""

from __future__ import annotations

import json
import os
import re
import socket
import sqlite3
import ssl
import stat
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = Path(sys.argv[2] if sys.argv[1:2] == ["--root"] else "/")        # another root is for the tests
APP, DATA, ENV = ROOT / "opt/meridian", ROOT / "var/lib/meridian", ROOT / "etc/meridian/meridian.env"
CADDYFILE = ROOT / "etc/caddy/Caddyfile"

# Settings whose value says how the desk runs and gives nothing away.
SHOWN = ("MERIDIAN_TRADING_MODE", "MERIDIAN_AUTOSTART", "MERIDIAN_RESTART_AFTER_CRASH", "MERIDIAN_BUILTIN_RETIRED",
         "MERIDIAN_STAGING", "MERIDIAN_AFTER_CLOSE_ANGEL", "MERIDIAN_JOURNAL_KEEP_DAYS", "MERIDIAN_CHAIN_KEEP_DAYS",
         "MERIDIAN_MARKETDATA_PUBLIC_FALLBACK", "MERIDIAN_TOKEN_TTL_MIN", "MERIDIAN_MAX_RESTARTS")
# Settings the desk needs, and the shortest that is worth something (0: any).
NEEDED = {"MERIDIAN_PASSWORD_HASH": 60, "MERIDIAN_JWT_SECRET": 32, "MERIDIAN_RELAY_SECRET": 32, "MERIDIAN_DATA_KEY": 40,
          "MERIDIAN_CORS_ORIGINS": 0}
# What each of the others gives when it is there.
WISHED = {("MERIDIAN_TELEGRAM_BOT_TOKEN", "MERIDIAN_TELEGRAM_CHAT_ID"): "alerts on Telegram",
          ("MERIDIAN_HEARTBEAT_URL",): "an outside monitor that notices when this server is down",
          ("MERIDIAN_BACKUP_PASSPHRASE",): "encrypted backups (without it none leaves this machine)",
          ("MERIDIAN_BACKUP_URL|MERIDIAN_BACKUP_REMOTE",): "a copy of each backup off this machine"}
PLACEHOLDER = re.compile(r"change|example|your[-_ ]|xxxx|<|placeholder|todo", re.I)
END_OF_SUPPORT = {"20.04": "2025-05", "22.04": "2027-04", "24.04": "2029-05", "25.10": "2026-07", "26.04": "2031-05"}


# ── how a line is said ───────────────────────────────────────────────────────
def say(mark: str, text: str) -> None:
    print(f"  {mark:<4} {text}")


def when(ok: bool, text: str, otherwise: str = "LOOK") -> None:
    say("ok" if ok else otherwise, text)


def part(title: str):
    """A part of the report: whatever goes wrong inside it is one line, and the next part follows."""
    def wrap(f):
        def run() -> None:
            print(f"\n== {title}")
            try:
                f()
            except Exception as e:  # noqa: BLE001 - only what kind: a message may name a path or a value
                say("?", f"the rest of this part could not be read ({type(e).__name__})")
        PARTS.append(run)
        return run
    return wrap


PARTS: list = []


def out(*cmd: str, timeout: float = 20) -> str:
    """A program's answer; "" if there is none."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace",
                           env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"})
        return r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def ago(t: float) -> str:
    s = max(0, time.time() - t)
    return f"{s / 60:.0f} min ago" if s < 5400 else f"{s / 3600:.0f} h ago" if s < 172800 else f"{s / 86400:.0f} days ago"


def stamp(text: str) -> float | None:
    """systemd's "Wed 2026-12-23 09:30:12 UTC", or an ISO time in UTC, as seconds."""
    m = re.search(r"(\d{4}-\d\d-\d\d)[ T](\d\d:\d\d:\d\d)", text or "")
    return datetime.fromisoformat(f"{m[1]}T{m[2]}+00:00").timestamp() if m else None


def show(unit: str, *names: str) -> dict[str, str]:
    lines = out("systemctl", "show", unit, "--timestamp=utc", *(f"-p{n}" for n in names)).splitlines()
    return dict(x.split("=", 1) for x in lines if "=" in x)


def settings() -> dict[str, str]:
    found = {}
    for line in ENV.read_text(errors="replace").splitlines():
        m = re.match(r"\s*([A-Z][A-Z0-9_]*)\s*=(.*)", line)
        if m:
            found[m[1]] = m[2].strip().strip("\"'")
    return found


def packages() -> tuple[int, list[str]]:
    """(how many Python packages the desk needs, those that are not at the version that was tested)."""
    def plain(name: str) -> str:
        return re.sub(r"[-_.]+", "-", name).lower()

    tested: dict[str, list[str]] = {}
    for name, version in re.findall(r"^([\w.-]+)==([^\s;\\]+)", (APP / "backend/requirements.lock").read_text(), re.M):
        tested.setdefault(plain(name), []).append(version)       # more than one: it depends on the Python
    venv = APP / "backend/.venv"
    python = re.search(r"^version\s*=\s*(\d+\.\d+)", (venv / "pyvenv.cfg").read_text(), re.M)
    there = {}
    for d in (venv / f"lib/python{python[1]}/site-packages").glob("*.dist-info"):
        name, _, version = d.name.removesuffix(".dist-info").rpartition("-")
        there[plain(name)] = version
    return len(tested), [f"{name} {there.get(name, 'missing')} (tested: {versions[-1]})"
                         for name, versions in sorted(tested.items()) if there.get(name) not in versions]


def open_database() -> sqlite3.Connection:
    """To read only. While nothing has it open its two side files are not there, and a plain reader would make them."""
    how = "mode=ro" if (DATA / "meridian.db-shm").exists() else "immutable=1"
    return sqlite3.connect(f"file:{DATA / 'meridian.db'}?{how}", uri=True, timeout=10)


def market_open() -> bool:
    now = datetime.now(IST)
    return now.weekday() < 5 and "09:00" <= f"{now:%H:%M}" < "15:45"


# ── the machine ──────────────────────────────────────────────────────────────
@part("the machine")
def machine() -> None:
    release = dict(re.findall(r'^(\w+)="?([^"\n]*)', (ROOT / "etc/os-release").read_text(), re.M))
    version = release.get("VERSION_ID", "?")
    until = END_OF_SUPPORT.get(version)
    when(bool(until) and f"{datetime.now():%Y-%m}" < until,
         f"{release.get('PRETTY_NAME', '?')}, {os.uname().machine}, kernel {os.uname().release}"
         + (f"; gets security updates until {until}" if until else "; not a version this check knows"))
    up = float(Path("/proc/uptime").read_text().split()[0])
    memory = {k: int(v) for k, v in re.findall(r"^(\w+):\s+(\d+)", Path("/proc/meminfo").read_text(), re.M)}
    free = memory["MemAvailable"] / memory["MemTotal"]
    when(free > 0.15, f"{os.cpu_count()} CPUs, load {os.getloadavg()[1]:.2f}; {memory['MemTotal'] / 1048576:.1f} GB of memory, "
                      f"{free:.0%} free; swap used {(memory['SwapTotal'] - memory['SwapFree']) / 1024:.0f} MB; up {up / 86400:.0f} days")
    say("ok", f"what uses the memory, and how much more of it is kept on disk: {largest()}")
    restart = ROOT / "run/reboot-required"
    when(not restart.exists(), "no restart is waiting" if not restart.exists() else
         f"an update waits for a restart of the machine, since {ago(restart.stat().st_mtime)}: on an evening, not in market hours")
    todo = [x for x in out("apt-get", "-s", "-o", "Debug::NoLocking=1", "upgrade", timeout=60).splitlines() if x.startswith("Inst ")]
    security = sum("-security" in x for x in todo)
    lists = max((p.stat().st_mtime for p in (ROOT / "var/lib/apt/lists").glob("*") if p.is_file()), default=0)
    when(security == 0 and time.time() - lists < 3 * 86400,
         f"{len(todo)} updates waiting, {security} of them for security; looked for {ago(lists) if lists else 'never'}")
    auto = out("apt-config", "dump", "APT::Periodic::Unattended-Upgrade")
    when('"1"' in auto, "security updates install themselves" if '"1"' in auto else "security updates do not install themselves")
    synced = out("timedatectl", "show", "-p", "NTPSynchronized", "--value")
    drift = re.search(r"System time\s*:\s*([\d.]+) seconds", out("chronyc", "tracking"))
    when(synced == "yes" and (drift is None or float(drift[1]) < 1), f"the clock is {'' if synced == 'yes' else 'NOT '}kept right by the network"
         + (f", off by {float(drift[1]) * 1000:.1f} ms" if drift else ""), "BAD")
    killed = out("journalctl", "-k", "--since", "-30days", "--no-pager", "-q").count("Out of memory")
    when(killed == 0, f"programs ended for lack of memory in 30 days: {killed}")
    failed = [x.split()[0] for x in out("systemctl", "list-units", "--failed", "--plain", "--no-legend").splitlines() if x.split()]
    when(not failed, f"services that failed: {', '.join(failed) or 'none'}")


# ── who can get in ───────────────────────────────────────────────────────────
@part("who can get in")
def doors() -> None:
    rules = {k: v for k, _, v in (x.partition(" ") for x in out("sshd", "-T").splitlines())}
    if rules:
        when(rules.get("passwordauthentication") == "no" and rules.get("kbdinteractiveauthentication", "no") == "no",
             f"SSH with a password: {rules.get('passwordauthentication')} (keyboard-interactive: {rules.get('kbdinteractiveauthentication')})", "BAD")
        when(rules.get("permitrootlogin") in ("no", "without-password", "prohibit-password", "forced-commands-only"),
             f"SSH as root: {rules.get('permitrootlogin')}", "BAD")
    else:
        say("?", "the SSH server's settings could not be read")
    keys, accounts = 0, 0
    for line in (ROOT / "etc/passwd").read_text().splitlines():
        f = line.split(":")
        if len(f) < 7 or f[6].endswith(("nologin", "false", "sync")):
            continue
        file = ROOT / f[5].lstrip("/") / ".ssh/authorized_keys"
        n = sum(1 for x in file.read_text(errors="replace").splitlines() if x.strip() and not x.startswith("#")) if file.is_file() else 0
        keys, accounts = keys + n, accounts + bool(n)
    say("ok", f"{keys} SSH keys let somebody in, on {accounts} accounts: do you know every one? (cat ~/.ssh/authorized_keys)")
    shadow = [x.split(":") for x in (ROOT / "etc/shadow").read_text().splitlines()]
    usable = sum(1 for f in shadow if len(f) > 1 and f[1] and f[1][0] not in "!*")
    empty = sum(1 for f in shadow if len(f) > 1 and f[1] == "")
    when(empty == 0, f"accounts with a password: {usable}; with an empty one: {empty}", "BAD")
    ssh = out("journalctl", "-u", "ssh", "-u", "sshd", "--since", "-7days", "--no-pager", "-q", "-o", "cat", timeout=60)
    came = re.findall(r"^Accepted (\S+) for \S+ from (\S+)", ssh, re.M)
    say("ok", f"SSH in 7 days: {len(came)} sign-ins, from {len({a for _, a in came})} addresses, "
              f"{sum(1 for how, _ in came if how == 'password')} with a password; "
              f"{len(re.findall(r'^(?:Failed|Invalid user|Connection closed by (?:invalid|authenticating))', ssh, re.M))} refused")
    public: dict[tuple[str, str], str] = {}
    for line in out("ss", "-Hltnup").splitlines():
        f = line.split()
        if len(f) < 5:
            continue
        address, _, port = f[4].rpartition(":")
        if address.split("%")[0].strip("[]") in ("127.0.0.1", "::1") or address.startswith(("127.", "[::ffff:127.")):
            continue
        who = re.search(r'\(\("([^"]+)"', line)
        public[(f[0], port)] = who[1] if who else "?"
    expected = {("tcp", "22"), ("tcp", "80"), ("tcp", "443"), ("udp", "443"), ("udp", "68"), ("udp", "546")}
    listed = ", ".join(f"{p}/{n} {who}" for (p, n), who in sorted(public.items(), key=lambda x: (x[0][0], int(x[0][1])))) or "nothing"
    when(set(public) <= expected, f"listening beyond this machine: {listed}")
    for name, tool in (("IPv4", "iptables"), ("IPv6", "ip6tables")):
        chain = out(tool, "-S", "INPUT").splitlines()
        if not chain:
            say("?", f"{name} firewall: could not be read")
            continue
        policy = chain[0].split()[-1]
        closed = policy in ("DROP", "REJECT") or any(re.fullmatch(r"-A INPUT -j (REJECT|DROP)( --reject-with \S+)?", x) for x in chain)
        ports = sorted({m[1] for x in chain if "ACCEPT" in x and (m := re.search(r"--dports? ([\d,:]+)", x))}, key=lambda p: int(re.split(r"[,:]", p)[0]))
        v6 = name == "IPv6" and not re.search(r"inet6 (?!fe80|::1)", out("ip", "-6", "addr", "show", "scope", "global"))
        when(closed or v6, f"{name} firewall: {'everything else is refused' if closed else 'everything is let through'}, open: {', '.join(ports) or 'none named'}"
             + (" (this machine has no public IPv6 address)" if v6 else ""))


# ── the desk's settings and files ────────────────────────────────────────────
@part("the desk's settings (whether they are there; never their value)")
def config() -> None:
    have = settings()
    for name, least in NEEDED.items():
        v = have.get(name, "")
        if not v:
            say("BAD", f"{name}: missing")
        elif PLACEHOLDER.search(v):
            say("BAD", f"{name}: still the example's")
        else:
            when(len(v) >= least, f"{name}: there" + ("" if len(v) >= least else ", and short"))
    secrets = [have[n] for n in ("MERIDIAN_JWT_SECRET", "MERIDIAN_RELAY_SECRET", "MERIDIAN_DATA_KEY") if have.get(n)]
    when(len(set(secrets)) == len(secrets), "the three secrets differ from each other" if len(set(secrets)) == len(secrets) else "two of the secrets are the same", "BAD")
    for names, gives in WISHED.items():
        there = all(any(have.get(x) for x in n.split("|")) for n in names)
        when(there, f"{'there' if there else 'MISSING'}: {gives}")
    angel = [n for n in ("ANGEL_API_KEY", "ANGEL_CLIENT_ID", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET") if have.get(n)]
    say("ok", f"Angel's settings: {len(angel)} of 4 there")
    own: dict[str, int] = {}                                  # ANGEL_API_KEY__TRISHUL: one program's own login
    for n in (n for n in have if re.fullmatch(r"ANGEL_(?:API_KEY|CLIENT_ID|PASSWORD|TOTP_SECRET)__\w+", n)):
        own[n.split("__", 1)[1]] = own.get(n.split("__", 1)[1], 0) + bool(have[n])
    if own:
        short = sum(there < 4 for there in own.values())
        when(not short, f"programs with an Angel login of their own: {len(own)}, not complete: {short}"
             + (" (those are not started)" if short else ""), "BAD")
    say("ok", "; ".join(f"{n.removeprefix('MERIDIAN_')}={have[n]}" for n in SHOWN if re.fullmatch(r"[\w.-]{1,20}", have.get(n, ""))) or "nothing else set")
    read = "".join(p.read_text(errors="replace") for folder in ("app", "engine", "shared", "scripts", "deploy")
                   for p in (APP / "backend" / folder).rglob("*") if p.suffix in (".py", ".sh", ".service"))
    odd = sorted({re.sub(r"__\w+$", "__...", n) for n in have if n not in read
                  and not re.fullmatch(r"ANGEL_(?:API_KEY|CLIENT_ID|PASSWORD|TOTP_SECRET)__\w+", n)})
    when(not odd, f"names nothing reads, perhaps misspelt: {', '.join(odd) or 'none'}")


@part("who can sign in to the desk (numbers only)")
def accounts() -> None:
    c = open_database()
    try:
        def one(sql: str, *values) -> int:
            return c.execute(sql, values).fetchone()[0]
        two_months = (time.time() - 60 * 86400) * 1000
        approved = one("SELECT COUNT(*) FROM devices WHERE status = 'approved'")
        idle = one("SELECT COUNT(*) FROM devices WHERE status = 'approved' AND COALESCE(last_seen_ms, approved_ms, 0) < ?", two_months)
        when(idle == 0, f"approved devices: {approved}, not seen for 60 days: {idle}" + (" (remove them on the Controls page)" if idle else ""))
        say("ok", f"accounts beside the owner's: {one('SELECT COUNT(*) FROM operators WHERE disabled = 0')}, "
                  f"switched off: {one('SELECT COUNT(*) FROM operators WHERE disabled = 1')}; "
                  f"partners with a sign-in: {one('SELECT COUNT(*) FROM fund_logins WHERE disabled = 0')}; passkeys: {one('SELECT COUNT(*) FROM passkeys')}")
    finally:
        c.close()


@part("who can read and change the desk's files")
def files() -> None:
    def rights(path: Path, others: int, what: str, bad: str = "LOOK") -> None:
        if not path.exists():
            return
        s = path.stat()
        import grp
        import pwd
        owner, group = pwd.getpwuid(s.st_uid).pw_name, grp.getgrgid(s.st_gid).gr_name
        when(not (stat.S_IMODE(s.st_mode) & others), f"{what}: {stat.S_IMODE(s.st_mode):o}, {owner}:{group}", bad)
    rights(ENV, 0o027, "the settings file", "BAD")
    copies = [p for p in ENV.parent.glob("meridian.env*") if p != ENV]
    loose = [p for p in copies if p.stat().st_mode & 0o027]
    when(not loose, f"copies of the settings file beside it: {len(copies)}, readable by others: {len(loose)}", "BAD")
    rights(DATA, 0o007, "the data folder (database, programs, their output)")
    rights(DATA / "backups", 0o077, "the backups")
    rights(ROOT / "var/log/caddy/meridian.log", 0o007, "the web server's log")
    script = APP / "backend/deploy/backup.sh"
    if script.exists():
        s = script.stat()
        when(s.st_uid == 0 and not s.st_mode & 0o022, "the script root runs every night: "
             + ("only root can change it" if s.st_uid == 0 and not s.st_mode & 0o022 else "the service account can change it"))
    text = CADDYFILE.read_text() if CADDYFILE.exists() else ""
    when("X-Meridian-Device delete" in text, "the web server's log " + ("leaves the device secrets out" if "X-Meridian-Device delete" in text
                                                                          else "holds the secrets of signed-in devices"))


def largest() -> str:
    """The programs that hold the most memory: MB in use, plus MB parked on disk."""
    held: dict[str, list[float]] = {}
    for p in Path("/proc").glob("[0-9]*"):
        try:
            text, args = (p / "status").read_text(), (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:                               # it has ended meanwhile
            continue
        size = [int(m[1]) / 1024 if (m := re.search(rf"^{k}:\s+(\d+)", text, re.M)) else 0.0 for k in ("VmRSS", "VmSwap")]
        program = re.search(r"/programs/([\w.-]+)/", args)
        name = ("the desk" if "app.main:app" in args else "the live feed" if "app.feed_main:app" in args else
                f"program {program[1]}" if program else text.split("\n", 1)[0].removeprefix("Name:").strip())
        held[name] = [a + b for a, b in zip(held.get(name, [0.0, 0.0]), size, strict=True)]
    top = sorted(held.items(), key=lambda x: -sum(x[1]))[:7]
    return ", ".join(f"{name} {ram:.0f} + {disk:.0f}" for name, (ram, disk) in top) + " (MB)"


def ends(unit: str) -> list[str]:
    """How the service ended in the last seven days when nobody told it to, in systemd's own words."""
    said, why = [], ""
    for line in out("journalctl", "_PID=1", "-u", unit, "--since", "-7days", "--no-pager", "-q", "-o", "short-unix", timeout=60).splitlines():
        if "OOM killer" in line:
            why = ", for lack of memory"
        m = re.match(r"([\d.]+) .*Main process exited, code=(\w+), status=(\S+)", line)
        if m and m[3] not in ("0/SUCCESS", "15/TERM"):
            said.append(f"{unit} ended by itself on {datetime.fromtimestamp(float(m[1]), IST):%d %b at %H:%M:%S} IST: {m[2]}, {m[3]}{why}")
        if m or "Started " in line:
            why = ""
    return said[-3:]


# ── the desk ─────────────────────────────────────────────────────────────────
@part("the desk")
def desk() -> None:
    build = (APP / "BUILD").read_text().split() if (APP / "BUILD").exists() else []
    say("ok", f"running {build[0][:7]}, committed {build[1][:16].replace('T', ' ')}" if len(build) > 1 else "which version runs is not recorded")
    python = out(str(APP / "backend/.venv/bin/python3"), "-V") if ROOT == Path("/") else ""
    say("ok", f"{python or 'Python ?'}; web server {(out('caddy', 'version').split() or ['?'])[0]}")
    if (APP / "backend/requirements.lock").exists():
        needed, other = packages()
        when(not other, f"all {needed} Python packages are at the versions that were tested" if not other else
             f"{len(other)} of {needed} Python packages are not at the tested versions: {', '.join(other)}. On an evening: "
             f"sudo bash backend/deploy/install.sh --packages, then let the program run on paper for a session")
    for unit in ("meridian-api", "meridian-feed", "caddy"):
        s = show(unit, "ActiveState", "NRestarts", "ActiveEnterTimestamp", "MemoryCurrent", "UnitFileState")
        t = stamp(s.get("ActiveEnterTimestamp", ""))
        mb = f"{int(s['MemoryCurrent']) / 1048576:.0f} MB" if s.get("MemoryCurrent", "").isdigit() else "?"
        when(s.get("ActiveState") == "active" and s.get("NRestarts", "0") == "0" and s.get("UnitFileState") == "enabled",
             f"{unit}: {s.get('ActiveState', '?')}, started {ago(t) if t else '?'}, came back by itself {s.get('NRestarts', '?')} times, "
             f"{mb}, {s.get('UnitFileState', '?')} at boot", "LOOK" if s.get("ActiveState") == "active" else "BAD")
        for line in ends(unit):
            say("LOOK", line)
    for port, what in ((8080, "the API"), (8081, "the live feed")):
        start = time.monotonic()
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{port}/health", timeout=10) as r:
                when(r.status == 200, f"{what} answers in {(time.monotonic() - start) * 1000:.0f} ms", "BAD")
        except OSError as e:
            say("BAD", f"{what} does not answer ({type(e).__name__})")
    running = [x for x in out("ps", "-eo", "etimes,args").splitlines() if "/var/lib/meridian/programs/" in x]
    when(len(running) <= 1 or market_open(), f"trading programs running now: {len(running)}"
         + (f", the oldest for {max(int(x.split()[0]) for x in running) / 3600:.1f} h" if running else ""))
    log = out("journalctl", "-u", "meridian-api", "-u", "meridian-feed", "--since", "-24hours", "--no-pager", "-q", "-o", "cat", timeout=90)
    kinds: dict[str, int] = {}
    for k in re.findall(r"^\s*(?:\w+\.)*(\w+(?:Error|Exception|Timeout|Expired))\b", log, re.M):
        kinds[k] = kinds.get(k, 0) + 1
    fives = len(re.findall(r'"status": ?5\d\d', log))
    slow = log.count("slow request")
    when(fives == 0 and not kinds, f"the last 24 hours in its log: {log.count(chr(10))} lines, {fives} answers with a server error, {slow} slow ones, "
         f"errors by kind: {', '.join(f'{k} {n}' for k, n in sorted(kinds.items(), key=lambda x: -x[1])[:6]) or 'none'}")
    domain = re.search(r"^([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)\s*\{", CADDYFILE.read_text(), re.M) if CADDYFILE.exists() else None
    if domain:
        try:
            with socket.create_connection(("127.0.0.1", 443), timeout=10) as raw, \
                    ssl.create_default_context().wrap_socket(raw, server_hostname=domain[1]) as tls:
                left = (ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"]) - time.time()) / 86400
            when(left > 20, f"the certificate is good for {left:.0f} more days")
        except ssl.SSLCertVerificationError:
            say("BAD", "the certificate is not one that a browser accepts")


# ── backups, disk, database ──────────────────────────────────────────────────
@part("backups")
def backups() -> None:
    folder = DATA / "backups"
    for kind, pattern, hours in (("nightly", r"meridian-\d{8}-\d{6}\.db", 27), ("hourly, in market hours", r"meridian-hourly-\d{8}-\d{6}\.db", 27 + 72)):
        made = sorted((p for p in folder.glob("meridian-*") if re.match(pattern, p.name)), key=lambda p: p.stat().st_mtime)
        if not made:
            say("BAD" if kind == "nightly" else "LOOK", f"{kind}: none")
            continue
        s = made[-1].stat()
        when(time.time() - s.st_mtime < hours * 3600, f"{kind}: {len(made)} kept, the newest {ago(s.st_mtime)}, {s.st_size / 1048576:.0f} MB", "BAD" if kind == "nightly" else "LOOK")
    def said(name: str) -> dict:
        try:
            return json.loads((folder / name).read_text())
        except (OSError, ValueError):
            return {}
    last = said("last-backup.json")
    if last:
        when(bool(last.get("verified")), f"the last one was {'' if last.get('verified') else 'NOT '}read back and checked", "BAD")
        when(last.get("off_machine") in ("ok", "sent", "uploaded", "copied"), f"off this machine: {last.get('off_machine')}; encrypted: {'yes' if last.get('encrypted') else 'no'}")
    test = said("last-restore-test.json")
    t = stamp(str(test.get("ts", "")))
    when(bool(test.get("ok")) and bool(t) and time.time() - t < 40 * 86400,
         f"trying to restore one: {'worked' if test.get('ok') else 'FAILED' if test else 'never done'}{f', {ago(t)}' if t else ''}", "BAD" if test else "LOOK")
    for timer in ("meridian-backup", "meridian-backup-hourly", "meridian-restore-test"):
        s = show(f"{timer}.timer", "ActiveState", "NextElapseUSecRealtime")
        r = show(f"{timer}.service", "Result", "ExecMainExitTimestamp")
        ended, due = stamp(r.get("ExecMainExitTimestamp", "")), stamp(s.get("NextElapseUSecRealtime", ""))
        when(s.get("ActiveState") == "active" and r.get("Result") in ("success", ""),
             f"{timer}: {s.get('ActiveState', '?')}, {f'ran {ago(ended)}: ' + r.get('Result', '?') if ended else 'has not run since the machine started'}"
             + (f", next in {(due - time.time()) / 3600:.0f} h" if due else ""), "BAD")


@part("disk and database")
def database() -> None:
    seen = set()
    for path in (DATA, ROOT / "var/log"):
        v = os.statvfs(path)
        if v.f_fsid in seen or not v.f_blocks:
            continue
        seen.add(v.f_fsid)
        free, nodes = v.f_bavail / v.f_blocks, v.f_favail / v.f_files if v.f_files else 1
        when(free > 0.2 and nodes > 0.2, f"disk: {v.f_blocks * v.f_frsize / 1e9:.0f} GB, {free:.0%} free ({v.f_bavail * v.f_frsize / 1e9:.1f} GB); file entries {nodes:.0%} free",
             "LOOK" if free > 0.08 else "BAD")
    journal = re.search(r"take up ([\d.]+\w)", out("journalctl", "--disk-usage"))
    db = DATA / "meridian.db"
    wal = DATA / "meridian.db-wal"
    size = db.stat().st_size / 1048576
    say("ok", f"system log {journal[1] if journal else '?'}; database {size:.0f} MB, not yet folded in {wal.stat().st_size / 1048576 if wal.exists() else 0:.0f} MB")
    if market_open():
        say("ok", "the check of the whole database is left for after 15:45 IST")
        return
    start = time.monotonic()
    c = open_database()
    try:
        answer = c.execute("PRAGMA quick_check(3)").fetchone()[0]
        books = c.execute("SELECT COUNT(*), SUM(exit_ts IS NULL) FROM trades").fetchone() if "exit_ts" in {r[1] for r in c.execute("PRAGMA table_info(trades)")} else None
    finally:
        c.close()
    when(answer == "ok", f"the database is {'whole' if answer == 'ok' else 'DAMAGED'} (checked in {time.monotonic() - start:.1f} s)", "BAD")
    if books and books[1]:
        say("LOOK", f"trades without an exit while the market is closed: {books[1]}")


def main() -> int:
    if os.geteuid() != 0 and ROOT == Path("/"):
        print("run it with sudo: sudo python3 -I backend/deploy/server_check.py", file=sys.stderr)
        return 1
    os.nice(19)
    print(f"Meridian Capital, a look at the server from the inside, {datetime.now(IST):%d %b %Y, %H:%M} IST. Nothing was changed.")
    for run in PARTS:
        run()
    print("\nNothing above is a secret. Copy all of it.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
