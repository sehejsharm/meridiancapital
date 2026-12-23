"""Keep the garbage collector's full passes short, and the memory from growing.

Python's collector stops the whole process while it looks for reference cycles, and a full pass walks
every object the process holds: the framework, every route and model, every module. Under load one such
pass froze the API for 76 ms (measured 20 Dec 2026): every request, every action and the live feed
waited for it. What exists once startup is done lives as long as the process, so it is collected once
and then frozen (``gc.freeze``): later passes look only at what was made since. Reference counting
frees everything as before; only the cycle search skips the frozen startup objects.

What is made and thrown away later is not always gone at once. Every dashboard that leaves the live feed is
a reference cycle in the web server's own objects, with its compressor inside, and the collector of Python
3.14.0 to 3.14.4 (Ubuntu 26.04's) lets those pile up: after 75 minutes of a long run 233 of them held 63 MB,
and the feed's process had grown without a pause (23 Dec 2026; 3.14.5 went back to the older collector). What
is freed stays with the process besides, in pieces between what is still used. So every few minutes the cycles
are collected and the free memory is handed back: 13 to 25 ms and 5 to 7 ms, with the startup objects frozen.
"""

from __future__ import annotations

import asyncio
import ctypes
import gc
import logging
import os

TIDY_SECONDS = 300.0

log = logging.getLogger("meridian.memory")


def enabled() -> bool:
    """On unless MERIDIAN_GC_FREEZE=0 (the test suite, which starts the app hundreds of times)."""
    return os.environ.get("MERIDIAN_GC_FREEZE", "1").strip() != "0"


def settle_after_startup() -> int:
    """Collect startup's garbage, then freeze what is left. Returns the objects frozen."""
    if not enabled():
        return 0
    gc.collect()
    gc.freeze()
    return gc.get_freeze_count()


def tidy() -> int:
    """Collect what only reference cycles still hold, and hand free memory back to the system. Returns the objects freed."""
    freed = gc.collect()
    try:
        ctypes.CDLL(None).malloc_trim(0)
    except (AttributeError, OSError):                 # not glibc: its own ways, or none
        pass
    return freed


async def _keep_tidy() -> None:
    while True:
        await asyncio.sleep(TIDY_SECONDS)
        try:
            tidy()
        except Exception:
            log.exception("tidying the memory failed; trying again in %d s", TIDY_SECONDS)


def start_tidying() -> asyncio.Task | None:
    """For as long as the process serves; cancel it at shutdown."""
    return asyncio.create_task(_keep_tidy(), name="meridian-tidy") if enabled() else None


def release() -> None:
    """At shutdown: hand the frozen objects back to the collector (a test run starts the app many times)."""
    gc.unfreeze()
