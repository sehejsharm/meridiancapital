"""Keep the garbage collector's full passes short.

Python's collector stops the whole process while it looks for reference cycles, and a full pass walks
every object the process holds: the framework, every route and model, every module. Under load one such
pass froze the API for 76 ms (measured 20 Dec 2026): every request, every action and the live feed
waited for it. What exists once startup is done lives as long as the process, so it is collected once
and then frozen (``gc.freeze``): later passes look only at what was made since. Reference counting
frees everything as before; only the cycle search skips the frozen startup objects.
"""

from __future__ import annotations

import gc
import os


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


def release() -> None:
    """At shutdown: hand the frozen objects back to the collector (a test run starts the app many times)."""
    gc.unfreeze()
