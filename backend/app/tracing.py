"""OpenTelemetry-ready tracing hooks that do nothing unless configured.

Each request runs inside ``span("http.request", ...)`` (app/main.py). With
``MERIDIAN_OTEL_ENABLED`` unset (the default) or the ``opentelemetry`` package not installed,
``span`` is a no-op: nothing is imported, nothing is exported, no outside service is contacted.

To turn it on later (an owner decision; no new service is part of this change): install
``opentelemetry-api`` and ``opentelemetry-sdk`` plus an exporter into the venv, configure the
exporter with the standard ``OTEL_*`` variables, and set ``MERIDIAN_OTEL_ENABLED=1``. Only the
attributes passed here are attached: the route template, the method, the status and the request
id, never a header, a body or an address.
"""

from __future__ import annotations

import contextlib
import logging
import os
from collections.abc import Iterator

log = logging.getLogger("meridian.tracing")
_tracer = None
_configured = False


def enabled() -> bool:
    return os.environ.get("MERIDIAN_OTEL_ENABLED", "").strip().lower() in ("1", "true", "yes")


def configure() -> bool:
    """Look for OpenTelemetry once. True when spans will be recorded."""
    global _tracer, _configured
    _configured = True
    _tracer = None
    if not enabled():
        return False
    try:
        from opentelemetry import trace  # type: ignore[import-not-found]
    except ImportError:
        log.warning("MERIDIAN_OTEL_ENABLED is set but opentelemetry is not installed: tracing stays off")
        return False
    _tracer = trace.get_tracer("meridian-api")
    return True


def set_tracer(tracer) -> None:
    """For tests (or a custom setup): use this tracer; None turns tracing off."""
    global _tracer, _configured
    _tracer, _configured = tracer, True


def active() -> bool:
    if not _configured:
        configure()
    return _tracer is not None


@contextlib.contextmanager
def span(name: str, **attributes) -> Iterator[object | None]:
    """A span when tracing is on; otherwise nothing at all. Never raises because of tracing."""
    if not active():
        yield None
        return
    try:
        cm = _tracer.start_as_current_span(name, attributes={k: v for k, v in attributes.items() if v is not None})
        s = cm.__enter__()
    except Exception:
        yield None
        return
    try:
        yield s
    except BaseException as e:
        cm.__exit__(type(e), e, e.__traceback__)
        raise
    else:
        cm.__exit__(None, None, None)


def set_attribute(s, key: str, value) -> None:
    if s is None or value is None:
        return
    with contextlib.suppress(Exception):
        s.set_attribute(key, value)
