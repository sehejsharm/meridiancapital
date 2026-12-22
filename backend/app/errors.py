"""Error tracking without an outside service: unhandled API errors go to the service log and the journal.

An exception no route handled used to write ``API error on <path>: <exception text>`` to the journal:
the raw path (ids, sometimes a search) and whatever the exception said (a SQL fragment, a value).
Now each one is:

* written to the service log as one JSON line (``meridian.errors``) with the request id, the route
  template, the exception type, a fingerprint and the last frames of the traceback, redacted;
* filed in the journal (``events``) as ``API error <Type> on <route> [<fingerprint>] (request <id>)``,
  at most once a minute per fingerprint, with how many repeats were folded in, so an error storm is
  one line a minute, not thousands. The exception's own text is never stored in the journal.

The fingerprint (type, route, the innermost frame in our code) groups repeats of the same fault.
"""

from __future__ import annotations

import contextlib
import hashlib
import logging
import threading
import time
import traceback

from app import late, telemetry

REPEAT_SEC = 60.0
log = logging.getLogger("meridian.errors")

_last: dict[str, tuple[float, int]] = {}      # fingerprint -> (last filed, repeats since)
_lock = threading.Lock()


def fingerprint(exc: BaseException, route: str) -> str:
    frames = traceback.extract_tb(exc.__traceback__) if exc.__traceback__ else []
    ours = [f for f in frames if "/app/" in f.filename or "/shared/" in f.filename or "/engine/" in f.filename]
    top = (ours or frames)[-1] if (ours or frames) else None
    where = f"{top.filename.rsplit('/', 1)[-1]}:{top.name}" if top else ""
    return hashlib.blake2b(f"{type(exc).__name__}|{route}|{where}".encode(), digest_size=6).hexdigest()


def capture(db, exc: BaseException, route: str, request_id: str, clock=time.time) -> dict:
    """Log and file one unhandled error. Returns what was recorded. Never raises."""
    fp = fingerprint(exc, route)
    frames = traceback.format_exception(type(exc), exc, exc.__traceback__)[-6:]
    log.error(telemetry.log_line(level="error", event="unhandled_error", request_id=request_id, route=route,
                                 error=type(exc).__name__, fingerprint=fp, detail=str(exc)[:300],
                                 traceback="".join(frames)[-2000:]))
    now = clock()
    with _lock:
        last, repeats = _last.get(fp, (float("-inf"), 0))
        file_it = now - last >= REPEAT_SEC
        _last[fp] = (now, 0) if file_it else (last, repeats + 1)
        if len(_last) > 500:
            for k in sorted(_last, key=lambda k: _last[k][0])[:100]:
                _last.pop(k, None)
    if file_it and db is not None:
        more = f"; {repeats} more since the last report" if repeats else ""
        with contextlib.suppress(Exception):
            late.event(db, "error", f"API error {type(exc).__name__} on {route} [{fp}] (request {request_id}){more}",
                       extra={"fingerprint": fp, "route": route, "request_id": request_id,
                              "error_type": type(exc).__name__, "repeats": repeats}, source="api")
    return {"fingerprint": fp, "filed": file_it, "repeats": repeats}


def reset() -> None:
    with _lock:
        _last.clear()
