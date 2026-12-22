"""Alerts that a channel did not take wait here, and are sent again until it does.

The server's own connection being down is when the alerts that matter most are raised ("ANGEL LOGIN LOST"), and when none
of them can be sent. What a channel (Telegram, the webhook, the phones' push services) did not take is tried again after
5 s, then after twice as long each time, a minute at most, a little at random. Until then whatever else is for that
channel waits behind it without being tried: one that hangs would hold up each of them, and the other channels, for
notify.TIMEOUT_SEC.

One that is refused for what it says or how the channel is set up (HTTP 4xx) is given up after REFUSED_TRIES, so that it
does not keep the rest waiting for ever; so is one that is GIVE_UP_SEC old. The journal says so, and when a channel stops
answering and answers again: nothing is dropped without a word.

In memory: what waits is forgotten when the API starts again. A critical alert is then sent by its reminder
(app/escalation.py).
"""

from __future__ import annotations

import logging
import random
import threading
import time
import urllib.error
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

from engine.clock import now_ist

FIRST_WAIT_SEC = 5.0
LONGEST_WAIT_SEC = 60.0
REFUSED_TRIES = 3
GIVE_UP_SEC = 6 * 3600.0
KEEP = 200                  # alerts that wait for one channel; past that the oldest goes, one that is not critical first
LATE_SEC = 60.0             # sent later than this, an alert says when it was raised

log = logging.getLogger("meridian.alerts")

Post = Callable[[str, str, str, str], object]        # (title, text, kind, level); raises when it was not taken
journal: Callable[[str, str], object] | None = None  # (level, text): set by the API while it runs


@dataclass
class _Alert:
    title: str
    text: str
    kind: str
    level: str
    at: float = field(default_factory=lambda: time.monotonic())
    raised: str = field(default_factory=lambda: now_ist().strftime("%H:%M:%S"))
    refused: int = 0

    def said(self) -> tuple[str, str, str, str]:
        late = "" if time.monotonic() - self.at < LATE_SEC else f"\nRaised at {self.raised} IST. It could not be sent until now."
        return self.title, self.text + late, self.kind, self.level


@dataclass
class _Channel:
    post: Post
    waiting: deque[_Alert] = field(default_factory=deque)
    failures: int = 0           # in a row
    next_try: float = 0.0


_channels: dict[str, _Channel] = {}
_lock = threading.Lock()
_flushing = threading.Lock()


def _say(level: str, text: str) -> None:
    log.log(logging.INFO if level == "info" else logging.WARNING, "%s", text)
    if journal is not None:
        try:
            journal(level, text)
        except Exception:
            log.exception("the journal did not take it")


def _refused(e: Exception) -> bool:
    return isinstance(e, urllib.error.HTTPError) and 400 <= e.code < 500 and e.code not in (408, 425, 429)


def _why(e: Exception) -> str:
    """Never the error's own text: it can hold the channel's address, which is a secret."""
    return f"HTTP {e.code}" if isinstance(e, urllib.error.HTTPError) else type(e).__name__


def _failed(ch: _Channel) -> None:
    ch.failures += 1
    wait = min(FIRST_WAIT_SEC * 2 ** min(ch.failures - 1, 10), LONGEST_WAIT_SEC)
    ch.next_try = time.monotonic() + wait * random.uniform(0.8, 1.2)  # noqa: S311 (spreads the tries, no secret)


def _given_up(name: str, alert: _Alert, why: str) -> None:
    _say("error", f"alerts: '{alert.title}' of {alert.raised} IST was never taken by {name} and is given up ({why}): "
                  f"{' '.join(alert.text.split())[:300]}")


def send(name: str, post: Post, title: str, text: str, kind: str, level: str, keep: bool = True) -> str | None:
    """One alert on one channel. None when it was taken, else why not ("waiting": not tried, the channel is down).
    ``keep`` False is for what comes again by itself: it is not tried again, nor at all while the channel is down."""
    with _lock:
        ch = _channels.setdefault(name, _Channel(post))
        ch.post = post
        down = bool(ch.waiting) or time.monotonic() < ch.next_try
        dropped = _wait(ch, _Alert(title, text, kind, level)) if down and keep else None
    if dropped:
        _given_up(name, dropped, f"{KEEP} others wait")
    if down:
        return "waiting"
    try:
        post(title, text, kind, level)
    except Exception as e:
        with _lock:
            _failed(ch)
            first = ch.failures == 1
            if keep:
                _wait(ch, _Alert(title, text, kind, level, refused=int(_refused(e))))
        if first:
            _say("warn", f"alerts: {name} did not take one ({_why(e)}). What is for it is sent again until it does")
        return _why(e)
    with _lock:
        back, ch.failures, ch.next_try = ch.failures > 0, 0, 0.0
    if back:
        _say("info", f"alerts: {name} answers again")
    return None


def _wait(ch: _Channel, alert: _Alert) -> _Alert | None:
    """Queue it; returns the one that had to go for it."""
    ch.waiting.append(alert)
    if len(ch.waiting) <= KEEP:
        return None
    out = next((a for a in ch.waiting if a.level != "critical"), ch.waiting[0])
    ch.waiting.remove(out)
    return out


def flush(now: bool = False) -> int:
    """Send what waits for each channel that is due another try (``now``: due or not), oldest first. How many went."""
    with _flushing:
        return sum(_flush(name, ch, now) for name, ch in list(_channels.items()))


def _flush(name: str, ch: _Channel, now: bool) -> int:
    went = 0
    while True:
        with _lock:
            old = [a for a in ch.waiting if time.monotonic() - a.at > GIVE_UP_SEC]
            for a in old:
                ch.waiting.remove(a)
            alert = ch.waiting[0] if ch.waiting and (now or time.monotonic() >= ch.next_try) else None
        for a in old:
            _given_up(name, a, f"{GIVE_UP_SEC / 3600:.0f} hours old")
        if alert is None:
            break
        try:
            ch.post(*alert.said())
        except Exception as e:
            with _lock:
                _failed(ch)
                alert.refused += _refused(e)
                over = alert.refused >= REFUSED_TRIES
                if over and alert in ch.waiting:
                    ch.waiting.remove(alert)
            if over:
                _given_up(name, alert, _why(e))
            break
        with _lock:
            if alert in ch.waiting:
                ch.waiting.remove(alert)
            ch.failures, ch.next_try = 0, 0.0
        went += 1
    if went:
        _say("info", f"alerts: {name} answers again, and took {went} that waited")
    return went


def waiting(name: str | None = None) -> int:
    """How many alerts wait, for one channel or all."""
    with _lock:
        return sum(len(ch.waiting) for n, ch in _channels.items() if name in (None, n))


def reset() -> None:
    """For tests: no channel is known, nothing waits."""
    with _lock:
        _channels.clear()
