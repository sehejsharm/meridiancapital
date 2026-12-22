"""An alert that its channel did not take is sent again until it does.

It was tried once. With the server's connection down for a minute, which is when "ANGEL LOGIN LOST" is raised, a critical
alert came as a reminder a quarter of an hour later and any other never (measured 22 Dec 2026)."""

from __future__ import annotations

import urllib.error

import pytest

from app import escalation, feeds, notify, outbox


class Channel:
    """A channel that takes alerts, or fails with ``down``."""

    def __init__(self):
        self.down, self.took, self.tries = None, [], 0

    def __call__(self, title, text, kind, level):
        self.tries += 1
        if self.down:
            raise self.down
        self.took.append((title, text))


def http(code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError("https://example.invalid/secret", code, "no", None, None)


@pytest.fixture
def clock(monkeypatch):
    """Time as the outbox sees it, moved by hand; its journal lines; the wait before a try without its bit of chance."""
    outbox.reset()
    now, said = [1000.0], []
    monkeypatch.setattr(outbox.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(outbox.random, "uniform", lambda _a, _b: 1.0)
    monkeypatch.setattr(outbox, "journal", lambda level, text: said.append((level, text)))
    yield now, said
    outbox.reset()


def alert(ch, n, level="critical", **kw):
    return outbox.send("telegram", ch, f"alert {n}", f"text {n}", "exit_failed", level, **kw)


def test_what_could_not_be_sent_goes_when_the_channel_is_back_in_order_and_once(clock):
    now, said = clock
    ch = Channel()
    ch.down = TimeoutError()
    assert alert(ch, 1) == "TimeoutError" and alert(ch, 2) == "waiting" and alert(ch, 3, "info") == "waiting"
    assert ch.tries == 1, "the others are not held up by a channel that hangs"
    now[0] += 4
    assert outbox.flush() == 0 and ch.tries == 1, "not before its time"
    ch.down = None
    now[0] += 2
    assert outbox.flush() == 3 and outbox.waiting() == 0
    assert ch.took == [("alert 1", "text 1"), ("alert 2", "text 2"), ("alert 3", "text 3")]
    now[0] += 600
    assert outbox.flush() == 0 and alert(ch, 4) is None and len(ch.took) == 4
    assert [level for level, _ in said] == ["warn", "info"] and "took 3 that waited" in said[1][1]


def test_it_is_tried_less_and_less_often_but_at_least_every_minute(clock):
    now, _said = clock
    ch = Channel()
    ch.down = OSError()
    alert(ch, 1)
    tried = [0.0]
    for _ in range(400):
        now[0] += 1
        before = ch.tries
        outbox.flush()
        if ch.tries > before:
            tried.append(now[0] - 1000)
    gaps = [b - a for a, b in zip(tried, tried[1:], strict=False)]
    assert gaps[:5] == [5, 10, 20, 40, 60] and set(gaps[4:]) == {60}
    ch.down = None
    now[0] += 60
    outbox.flush()
    (_title, text), = ch.took
    assert "It could not be sent until now" in text and "Raised at" in text


def test_one_that_is_refused_does_not_keep_the_others_waiting_for_ever(clock):
    now, said = clock
    ch = Channel()

    def picky(title, text, kind, level):
        if title == "alert 1":
            ch.tries += 1
            raise http(400)
        ch(title, text, kind, level)

    outbox.send("telegram", picky, "alert 1", "SOLD AT\n101", "exit", "info")
    outbox.send("telegram", picky, "alert 2", "text 2", "exit", "info")
    for _ in range(30):
        now[0] += 5
        outbox.flush()
    assert [t for t, _ in ch.took] == ["alert 2"] and outbox.waiting() == 0
    given_up = [text for level, text in said if level == "error"]
    assert len(given_up) == 1 and "'alert 1'" in given_up[0] and "SOLD AT 101" in given_up[0] and "HTTP 400" in given_up[0]
    assert not any("example.invalid" in text for _, text in said), "the channel's address is a secret"


@pytest.mark.parametrize("code", [408, 429, 500, 503])
def test_a_channel_that_is_busy_or_broken_is_not_a_refusal(clock, code):
    now, _said = clock
    ch = Channel()
    ch.down = http(code)
    alert(ch, 1)
    for _ in range(100):
        now[0] += 60
        outbox.flush()
    assert outbox.waiting() == 1
    ch.down = None
    now[0] += 60
    assert outbox.flush() == 1


def test_nothing_waits_for_ever_and_what_is_given_up_is_in_the_journal(clock, monkeypatch):
    now, said = clock
    monkeypatch.setattr(outbox, "KEEP", 3)
    ch = Channel()
    ch.down = OSError()
    for n, level in enumerate(["critical", "info", "critical", "info"], 1):
        alert(ch, n, level)
    assert outbox.waiting("telegram") == 3 and "'alert 2'" in said[-1][1], "one that is not critical goes first"
    now[0] += outbox.GIVE_UP_SEC + 1
    outbox.flush()
    assert outbox.waiting() == 0 and sum("6 hours old" in text for _, text in said) == 3


def test_one_channel_does_not_wait_for_another(clock, monkeypatch, tmp_db):
    telegram, hook = Channel(), Channel()
    telegram.down = TimeoutError()
    monkeypatch.setattr(notify, "channels", lambda: {"telegram": True, "webhook": True})
    monkeypatch.setattr(notify, "_telegram", telegram)
    monkeypatch.setattr(notify, "_webhook", hook)
    assert notify.send("A", "a", "entry", "info") == {"telegram": False, "telegram_error": "TimeoutError", "webhook": True}
    assert notify.send("B", "b", "exit", "info") == {"telegram": False, "telegram_error": "waiting", "webhook": True}
    assert telegram.tries == 1 and [t for t, _ in hook.took] == ["A", "B"]
    # "Send a test alert" is about now: it tries at once, and what waited goes first.
    telegram.down = None
    assert notify.test_message(tmp_db)["ok"] is True
    assert [t for t, _ in telegram.took] == ["A", "B", notify.TITLES["test"]]


def test_a_reminder_does_not_queue_up_beside_its_alert(clock, monkeypatch):
    ch = Channel()
    ch.down = OSError()
    monkeypatch.setattr(notify, "channels", lambda: {"telegram": True, "webhook": False})
    monkeypatch.setattr(notify, "_telegram", ch)
    notify.send("NO PRICE", "x", "no_price", "critical")
    for n in range(4):
        notify._remind(f"REMINDER {n}", "x", "no_price", "critical")
    assert outbox.waiting() == 1 and ch.tries == 1


def test_the_desk_sends_them_again_by_itself_and_says_so(monkeypatch, tmp_db):
    """The follower of the journal, with its own clock."""
    outbox.reset()
    ch = Channel()
    ch.down = OSError()
    monkeypatch.setattr(notify, "channels", lambda: {"telegram": True, "webhook": False})
    monkeypatch.setattr(notify, "_telegram", ch)
    monkeypatch.setattr(outbox, "FIRST_WAIT_SEC", 0.0)
    escalation.attach(None)
    n = notify.Notifier(tmp_db)
    n.tick()
    tmp_db.add_event("info", "EXIT TARGET CE 25500 (made up)", algo_id="og", source="engine")
    n.tick()
    assert ch.tries == 1 and not ch.took
    ch.down = None
    n.tick()
    assert len(ch.took) == 1 and "EXIT TARGET" in ch.took[0][1]
    outbox.reset()


# ── the news: nobody waits for a publisher that does not answer, one after the other ─────────────────────
def test_with_no_news_source_answering_only_one_reader_waits(monkeypatch):
    tries = []

    def dead(url):
        tries.append(url)
        raise TimeoutError

    monkeypatch.setattr(feeds, "_fetch", dead)
    news = feeds.NewsFeed(feeds=(("one", "https://one.invalid"), ("two", "https://two.invalid")))
    for _ in range(5):
        got = news.get()
        assert got["items"] == [] and got["errors"]
    assert len(tries) == 2, "one try of each, for all five"
    news._cache.fetched_at -= news.MIN_FORCE_INTERVAL + 1
    news.get()
    assert len(tries) == 4
