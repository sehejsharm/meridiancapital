"""What one request from this server to Angel costs: as Angel's library sends it, and the two quicker ways of
angel_line/meridian_angel.py. No login, no key, nothing of the account: it asks for Angel's front page 18 times in half a
minute. `backend/deploy/diagnose.sh` runs it; alone (outside market hours, to be on the safe side):

    sudo -u meridian /opt/meridian/backend/.venv/bin/python ~/meridiancapital/backend/scripts/angel_speed.py
"""

from __future__ import annotations

import os
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "angel_line"))
import meridian_angel as line  # noqa: E402
import requests  # noqa: E402

WAIT = line.IDLE_SEC - 2


def timed(ask, times: int = 4) -> tuple[float, float, set[int]]:
    """(milliseconds, of which this machine's own work, how Angel answered), typical of `times` after one to warm up."""
    walls, works, said = [], [], set()
    for _ in range(times + 1):
        time.sleep(0.25)
        wall, work = time.perf_counter(), time.process_time()
        said.add(ask().status_code)
        walls.append((time.perf_counter() - wall) * 1000)
        works.append((time.process_time() - work) * 1000)
    return statistics.median(walls[1:]), statistics.median(works[1:]), said


def used_by(kept, page) -> int | None:
    """Asks once more. This server's port of the connection that carried it; None when Angel closed it."""
    try:
        kept.ask(page, 7)
    except requests.ConnectionError:
        return None
    pool = kept.adapter.get_connection_with_tls_context(page, True)
    return next((c.sock.getsockname()[1] for c in pool.pool.queue if c and c.sock), None)


def main() -> int:
    angel = line.Angel()
    page = requests.Request("GET", line.ANGEL).prepare()
    trusted = os.environ.get("REQUESTS_CA_BUNDLE") or True          # the list the requests package takes
    try:
        ways = [("as Angel's library sends it", timed(lambda: requests.get(line.ANGEL, timeout=7))),
                ("an order, the quicker way", timed(lambda: angel._once(page, 7, angel._context(trusted))))]
        kept = line._Line(angel._context(trusted))
        ways.append(("a price or a list, the quicker way", timed(lambda: kept.ask(page, 7))))
        for name, (wall, work, _) in ways:
            print(f"  {name:36s}{wall:7.1f} ms, of which this server's own work {work:5.1f} ms")
        if ways[0][1][2] != ways[2][1][2]:
            print(f"  NOT THE SAME ANSWERS: {sorted(ways[0][1][2])} on new connections, {sorted(ways[2][1][2])} on an open one")
        first, second = used_by(kept, page), used_by(kept, page)
        if first is None or first != second:
            print("  Angel keeps a connection open: NO")
        else:
            time.sleep(WAIT)
            print(f"  Angel keeps a connection open: yes; still open after {WAIT:.0f} s unused: "
                  f"{'yes' if used_by(kept, page) == second else 'NO'}")
    except requests.RequestException as e:
        print(f"  Angel could not be reached ({type(e).__name__})")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
