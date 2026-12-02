"""A toy strategy for the sandbox prototype (ADR 0002). It trades nothing.

It prints a JSON line every ``TOY_INTERVAL`` seconds (stdout is the log channel the
supervisor would collect), rewrites ``/out/status.json`` (the status channel: the one
writable folder the sandbox gives it) and on SIGINT or SIGTERM prints a last line and
exits 0, the way an uploaded program sells and exits on SIGINT.

It is NOT the owner's program and imports nothing that can reach a network.
"""

from __future__ import annotations

import json
import os
import signal
import sys
import time

OUT = os.environ.get("TOY_OUT", "/out")
INTERVAL = float(os.environ.get("TOY_INTERVAL", "1"))
TICKS = int(os.environ.get("TOY_TICKS", "5"))      # 0: run until signalled

_stop = {"why": None}


def _on_signal(sig, _frame):
    _stop["why"] = signal.Signals(sig).name


def emit(kind: str, **kw) -> None:
    line = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "kind": kind, **kw}
    print(json.dumps(line, sort_keys=True), flush=True)


def write_status(state: str, tick: int) -> None:
    tmp = os.path.join(OUT, ".status.json.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"state": state, "tick": tick, "pid": os.getpid(), "ts": time.time()}, fh)
    os.replace(tmp, os.path.join(OUT, "status.json"))


def main() -> int:
    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGTERM, _on_signal)
    emit("start", uid=os.getuid(), mode="toy")
    tick = 0
    while _stop["why"] is None and (TICKS == 0 or tick < TICKS):
        tick += 1
        emit("tick", n=tick)
        write_status("running", tick)
        end = time.time() + INTERVAL
        while _stop["why"] is None and time.time() < end:
            time.sleep(0.05)
    write_status("stopped", tick)
    emit("stop", reason=_stop["why"] or "done", ticks=tick)
    return 0


if __name__ == "__main__":
    sys.exit(main())
