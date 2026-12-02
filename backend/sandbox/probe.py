"""Probes run INSIDE the sandbox by isolation_test.sh. Each prints one JSON line.

    probe.py whoami               uid, capabilities, environment names, limits seen from inside
    probe.py net HOST PORT        try a TCP connection (and DNS for a name)
    probe.py write PATH           try to create a file
    probe.py mem MEGABYTES        allocate and touch that much memory
    probe.py fork N               try to start N processes at once
    probe.py burn SECONDS         spin one core; reports the CPU time it got

The probes only try things; they never fix or work around what they find.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import time


def out(**kw) -> None:
    print(json.dumps(kw, sort_keys=True), flush=True)


def _read(path: str) -> str | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def whoami() -> None:
    cap = None
    for line in (_read("/proc/self/status") or "").splitlines():
        if line.startswith("CapEff:"):
            cap = line.split()[1]
    out(uid=os.getuid(), gid=os.getgid(), cap_eff=cap, env=sorted(os.environ),
        etc_meridian=os.path.exists("/etc/meridian"),
        mem_limit=_read("/sys/fs/cgroup/memory/memory.limit_in_bytes") or _read("/sys/fs/cgroup/memory.max"),
        cpu_quota=_read("/sys/fs/cgroup/cpu/cpu.cfs_quota_us") or _read("/sys/fs/cgroup/cpu.max"),
        pids_max=_read("/sys/fs/cgroup/pids/pids.max") or _read("/sys/fs/cgroup/pids.max"),
        root_ro=not os.access("/", os.W_OK))


def net(host: str, port: int) -> None:
    try:
        addr = socket.gethostbyname(host)
    except OSError as exc:
        out(reached=False, stage="dns", error=type(exc).__name__)
        return
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(4)
    try:
        s.connect((addr, port))
        out(reached=True, addr=addr)
    except OSError as exc:
        out(reached=False, stage="connect", error=type(exc).__name__, errno=getattr(exc, "errno", None))
    finally:
        s.close()


def write(path: str) -> None:
    try:
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("probe")
        out(written=True, path=path)
    except OSError as exc:
        out(written=False, path=path, error=type(exc).__name__, errno=exc.errno)


def mem(mb: int) -> None:
    blocks = []
    for i in range(mb):
        b = bytearray(1024 * 1024)
        for j in range(0, len(b), 4096):
            b[j] = 1
        blocks.append(b)
        if i % 32 == 0:
            print(json.dumps({"allocated_mb": i + 1}), flush=True)
    out(allocated_mb=mb, survived=True)


def fork(n: int) -> None:
    started, failed = 0, None
    kids = []
    for _ in range(n):
        try:
            pid = os.fork()
        except OSError as exc:
            failed = type(exc).__name__
            break
        if pid == 0:
            time.sleep(3)
            os._exit(0)
        kids.append(pid)
        started += 1
    for pid in kids:
        os.waitpid(pid, 0)
    out(asked=n, started=started, failed=failed)


def burn(seconds: float) -> None:
    t0, c0 = time.monotonic(), time.process_time()
    while time.monotonic() - t0 < seconds:
        pass
    wall, cpu = time.monotonic() - t0, time.process_time() - c0
    out(wall=round(wall, 2), cpu=round(cpu, 2), share=round(cpu / wall, 2))


def main(argv: list[str]) -> int:
    cmd, args = argv[0], argv[1:]
    if cmd == "whoami":
        whoami()
    elif cmd == "net":
        net(args[0], int(args[1]))
    elif cmd == "write":
        write(args[0])
    elif cmd == "mem":
        mem(int(args[0]))
    elif cmd == "fork":
        fork(int(args[0]))
    elif cmd == "burn":
        burn(float(args[0]))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
