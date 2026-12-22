"""The live link heartbeats every quiet second.

The dashboard judges the link by the time since its last message. With no
engine running there are no snapshots and few events, and a 20-second
heartbeat made a healthy connection read as stale, then dead.
"""

from __future__ import annotations

import asyncio
import json
import time

from app import hub as hub_mod


class FakeSocket:
    def __init__(self):
        self.sent: list[dict] = []

    async def send_text(self, text):
        self.sent.append(json.loads(text))


def test_a_quiet_link_gets_a_heartbeat_every_second(tmp_db, monkeypatch):
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 0.05)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    ws = FakeSocket()

    async def scenario():
        await h.start()
        await h.connect(ws)
        # Wait for five heartbeats rather than a fixed 0.6 s: on a busy machine (the full
        # suite, a CI runner) the loop can be late, which is not what this test is about.
        for _ in range(100):
            if sum(1 for m in ws.sent if m["type"] == "ping") >= 5:
                break
            await asyncio.sleep(0.05)
        await h.stop()

    asyncio.run(scenario())
    assert ws.sent[0]["type"] == "hello"
    assert ws.sent[0]["heartbeat"] == 0.05, "the hello announces the heartbeat"
    pings = [m for m in ws.sent if m["type"] == "ping"]
    assert len(pings) >= 5, f"only {len(pings)} heartbeats in 5 s of silence"
    assert all(isinstance(p.get("ts"), float) for p in pings)


def test_the_production_heartbeat_is_one_second():
    assert hub_mod.HEARTBEAT_SECONDS <= 1.0


# ── the status is pushed when it changes, not when its clock ticks ───────────
def _run_hub(tmp_db, monkeypatch, provider, seconds=0.6, refresh=60.0, during=None):
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(hub_mod, "STATUS_REFRESH_SECONDS", refresh)
    h = hub_mod.Hub(tmp_db, status_provider=provider)
    ws = FakeSocket()

    async def scenario():
        await h.start()
        await h.connect(ws)
        if during:
            await asyncio.sleep(seconds / 2)
            during()
            await asyncio.sleep(seconds / 2)
        else:
            await asyncio.sleep(seconds)
        await h.stop()

    asyncio.run(scenario())
    return ws.sent


def test_a_ticking_clock_alone_does_not_push_the_status(tmp_db, monkeypatch):
    """It used to: 'now_ist' and every uptime differ each second, so the whole status
    went to every dashboard every second and re-rendered every page."""
    n = {"i": 0}

    def provider():
        n["i"] += 1
        return {"engine": {"running": True, "uptime_sec": n["i"]}, "schedule": {"now_ist": f"t{n['i']}", "enabled": True},
                "fleet": {"algos": [{"algo_id": "og", "running": True, "uptime_sec": n["i"]}]}}

    sent = _run_hub(tmp_db, monkeypatch, provider)
    statuses = [m for m in sent if m["type"] == "status"]
    assert len(statuses) == 1, f"{len(statuses)} status pushes for a status that only aged"
    assert len([m for m in sent if m["type"] == "ping"]) >= 5, "the link still heartbeats"


def test_a_real_change_is_pushed_at_once(tmp_db, monkeypatch):
    state = {"running": False}
    sent = _run_hub(tmp_db, monkeypatch, lambda: {"engine": {"running": state["running"], "uptime_sec": 1}},
                    during=lambda: state.update(running=True))
    statuses = [m["data"]["engine"]["running"] for m in sent if m["type"] == "status"]
    assert statuses == [False, True]


def test_the_status_is_refreshed_periodically_so_its_clock_stays_current(tmp_db, monkeypatch):
    sent = _run_hub(tmp_db, monkeypatch, lambda: {"schedule": {"now_ist": "same"}}, seconds=0.7, refresh=0.2)
    assert 3 <= len([m for m in sent if m["type"] == "status"]) <= 5


def test_stable_status_drops_only_the_clocks():
    s = {"engine": {"running": True, "uptime_sec": 5, "pid": 1}, "schedule": {"now_ist": "x", "last_tick": "y"},
         "fleet": {"algos": [{"uptime_sec": 9, "mode": "live"}]}}
    assert hub_mod.stable_status(s) == {"engine": {"running": True, "pid": 1}, "schedule": {"last_tick": "y"},
                                        "fleet": {"algos": [{"mode": "live"}]}}


def test_the_hello_always_comes_before_any_broadcast(tmp_db):
    """A broadcast fired while a new socket's hello is being built waits for it, and still reaches it."""
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    ws = FakeSocket()
    real_full_state = h._full_state

    async def slow_full_state():
        # A status change lands while the hello is still being put together (a busy server).
        asyncio.get_running_loop().create_task(h.broadcast({"type": "status", "data": {"n": 1}}))
        await asyncio.sleep(0.05)
        return await real_full_state()

    h._full_state = slow_full_state

    async def scenario():
        await h.connect(ws)
        await asyncio.sleep(0.1)

    asyncio.run(scenario())
    assert [m["type"] for m in ws.sent] == ["hello", "status"], "the hello first, then the change, nothing missed"


def test_a_socket_that_cannot_take_its_hello_is_not_kept(tmp_db):
    class DeadSocket(FakeSocket):
        async def send_text(self, text):
            raise RuntimeError("gone")

    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    ws = DeadSocket()

    async def scenario():
        try:
            await h.connect(ws)
        except RuntimeError:
            pass

    asyncio.run(scenario())
    assert ws not in h.clients


# ── one stalled dashboard never holds up the others ──────────────────────────
class StalledSocket(FakeSocket):
    """Stopped reading: a send never completes (a phone asleep with a full send buffer)."""

    def __init__(self):
        super().__init__()
        self.closed = False

    async def send_text(self, text):
        await asyncio.sleep(3600)

    async def close(self, *args, **kwargs):
        self.closed = True


def test_a_stalled_socket_does_not_hold_up_the_feed_for_the_others(tmp_db, monkeypatch):
    """It did: sends went out one after another, so one socket that stopped reading froze the
    loop, every other dashboard lost its heartbeat and dropped its link."""
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 0.05)
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 0.05)
    monkeypatch.setattr(hub_mod, "SEND_TIMEOUT_SEC", 0.2)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    good, stuck = FakeSocket(), StalledSocket()

    async def scenario():
        await h.start()
        await h.connect(good)
        h.clients.add(stuck)          # joined after its hello; then it stops reading
        for _ in range(100):
            if sum(1 for m in good.sent if m["type"] == "ping") >= 5 and stuck not in h.clients:
                break
            await asyncio.sleep(0.05)
        await h.stop()

    asyncio.run(scenario())
    assert sum(1 for m in good.sent if m["type"] == "ping") >= 5, "the healthy dashboard kept its heartbeat"
    assert stuck not in h.clients, "the stalled socket was dropped"
    assert stuck.closed, "and closed, so its browser reconnects"


class Timed(FakeSocket):
    """Notes when each message came, and takes ``slow`` seconds over the ones from the ``first`` to the ``last``."""

    def __init__(self, slow=0.0, first=0, last=0):
        super().__init__()
        self.at, self.slow, self.turns = [], slow, range(first, last)
        self.sending = 0

    async def send_text(self, text):
        turn, self.sending = self.sending, self.sending + 1
        if turn in self.turns:
            await asyncio.sleep(self.slow)
        self.at.append(time.monotonic())
        await super().send_text(text)

    def longest_silence(self, until):
        at = [*self.at, until]
        return max(b - a for a, b in zip(at, at[1:], strict=False))


def _feed(tmp_db, monkeypatch, sockets, seconds):
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 0.05)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})

    async def scenario():
        await h.start()
        joining = [asyncio.create_task(h.connect(ws)) for ws in sockets]
        await asyncio.sleep(seconds)
        h.stopped_at = time.monotonic()
        await h.stop()
        for task in joining:
            task.cancel()
        await asyncio.gather(*joining, return_exceptions=True)

    asyncio.run(scenario())
    return h


def test_the_others_see_no_silence_while_one_is_dropped(tmp_db, monkeypatch):
    """They waited for as long as the stalled one was given, and for its close: 6 s on the real feed."""
    monkeypatch.setattr(hub_mod, "SEND_TIMEOUT_SEC", 0.8)

    class Stalls(Timed):                         # takes its hello and two messages, then stops reading for good
        async def close(self, *_args, **_kwargs):
            await asyncio.sleep(3600)

    good, stuck = Timed(), Stalls(slow=3600, first=3, last=10**6)
    h = _feed(tmp_db, monkeypatch, [good, stuck], 1.8)
    assert len(stuck.sent) == 3 and stuck not in h.clients and good in h.clients
    assert good.longest_silence(h.stopped_at) < 0.5, "one moment, not the time the stalled one is given"


def test_a_new_dashboard_that_does_not_take_its_hello_holds_up_nobody(tmp_db, monkeypatch):
    good, stuck = Timed(), Timed(slow=3600, first=0, last=10**6)
    h = _feed(tmp_db, monkeypatch, [good, stuck], 1.0)
    assert not stuck.sent and good.longest_silence(h.stopped_at) < 0.5


def test_a_slow_dashboard_misses_nothing_and_gets_it_in_order(tmp_db):
    """A bad mobile link: it is sent what it missed, then with the others again."""
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    good, slow = Timed(), Timed(slow=0.3, first=2, last=4)

    async def scenario():
        await h.connect(good)
        await h.connect(slow)
        for n in range(20):
            await h.broadcast({"type": "status", "data": n})
            await asyncio.sleep(0.02)
        assert good.longest_silence(time.monotonic()) < 0.25
        await asyncio.sleep(0.6)
        assert not h._behind and slow in h.clients
        await h.broadcast({"type": "status", "data": 20})

    asyncio.run(scenario())
    for ws in (good, slow):
        assert [m["data"] for m in ws.sent if m["type"] == "status"] == list(range(21))


def test_one_that_is_too_far_behind_starts_afresh(tmp_db, monkeypatch):
    """Rather than keep ever more for it: a new connection brings the whole state in one message."""
    monkeypatch.setattr(hub_mod, "MAX_BEHIND", 5)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    slow = Timed(slow=0.3, first=1, last=10**6)

    async def scenario():
        await h.connect(slow)
        for n in range(12):
            await h.broadcast({"type": "status", "data": n})
        await asyncio.sleep(0.5)
        assert slow not in h.clients and not h._behind

    asyncio.run(scenario())


def test_nothing_is_kept_for_a_dashboard_that_left(tmp_db):
    """One that goes while a message is on its way to it, and one whose join is cut short."""
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    leaves, cut = Timed(slow=0.4, first=1, last=2), Timed(slow=3600, first=0, last=1)

    async def scenario():
        await h.connect(leaves)
        sending = asyncio.create_task(h.broadcast({"type": "status", "data": 1}))
        await asyncio.sleep(0.02)
        await h.disconnect(leaves)
        await sending
        joining = asyncio.create_task(h.connect(cut))
        await asyncio.sleep(0.05)
        joining.cancel()
        await asyncio.gather(joining, return_exceptions=True)
        await asyncio.sleep(0.5)
        assert not h.clients and not h._behind and not h._side

    asyncio.run(scenario())


def test_a_failing_poll_is_logged_not_swallowed(tmp_db, monkeypatch, caplog):
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 0.05)

    def broken():
        raise RuntimeError("status provider broke")

    h = hub_mod.Hub(tmp_db, status_provider=broken)
    h.clients.add(FakeSocket())

    async def scenario():
        await h.start()
        await asyncio.sleep(0.3)
        await h.stop()

    with caplog.at_level("ERROR", logger="meridian.hub"):
        asyncio.run(scenario())
    errors = [r for r in caplog.records if r.name == "meridian.hub"]
    assert len(errors) == 1, "logged once a minute at most, not every second"


# ── the feed reads when something was committed, not on a timer ──────────────
def test_the_feed_reads_when_something_is_committed_and_otherwise_rests(tmp_db, monkeypatch):
    """It read the snapshot, the journal and the status ten times a second whether or not anything
    had changed, so a new figure also waited 50 ms on average. It now asks SQLite every
    CHECK_SECONDS whether anything was committed (PRAGMA data_version) and reads then."""
    import time

    from shared.db import K_SNAPSHOT

    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 30.0)        # the slow schedule never comes here
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 30.0)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    reads = []
    real = h._read_tick
    h._read_tick = lambda: reads.append(1) or real()
    ws = FakeSocket()

    async def scenario():
        await h.start()
        await h.connect(ws)
        await asyncio.sleep(0.3)
        quiet = len(reads)
        t0 = time.monotonic()
        await asyncio.to_thread(tmp_db.kv_set, K_SNAPSHOT, {"equity": 1.0})   # the follower's write
        while not any(m["type"] == "snapshot" for m in ws.sent) and time.monotonic() - t0 < 5:
            await asyncio.sleep(0.002)
        took = time.monotonic() - t0
        await h.stop()
        return quiet, took

    quiet, took = asyncio.run(scenario())
    assert quiet <= 1, f"{quiet} reads in 0.3 s with nothing committed (one at the start at most)"
    assert any(m["type"] == "snapshot" and m["data"] == {"equity": 1.0} for m in ws.sent)
    assert took < 0.5, f"a committed figure took {took:.3f} s to go out"


def test_when_sqlite_cannot_say_the_feed_reads_on_a_timer(tmp_db, monkeypatch):
    monkeypatch.setattr(hub_mod, "POLL_SECONDS", 30.0)
    monkeypatch.setattr(hub_mod, "HEARTBEAT_SECONDS", 30.0)
    h = hub_mod.Hub(tmp_db, status_provider=lambda: {"engine": {"running": False}})
    h._changed = lambda: None
    reads = []
    real = h._read_tick
    h._read_tick = lambda: reads.append(1) or real()

    async def scenario():
        await h.start()
        await h.connect(FakeSocket())
        await asyncio.sleep(0.55)
        await h.stop()

    asyncio.run(scenario())
    assert len(reads) >= 3, "every 0.1 s, as before the check"


def test_the_check_never_waits_on_a_lock(tmp_db):
    """It runs on the feed's event loop: a writer holding the database must not hold the loop."""
    import sqlite3
    import time

    h = hub_mod.Hub(tmp_db, status_provider=lambda: {})
    assert h._changed() is True and h._changed() is False
    writer = sqlite3.connect(str(tmp_db.path), isolation_level=None)
    writer.execute("BEGIN EXCLUSIVE")
    try:
        t0 = time.monotonic()
        h._changed()
        assert time.monotonic() - t0 < 0.2
    finally:
        writer.execute("ROLLBACK")
        writer.close()
    h._close_watch()
