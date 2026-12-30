# ruff: noqa: F811  (pytest fixtures imported from test_fortress are parameters here)
"""The journal: typed events, severity from the type, collapsed repeats, filters, paging and redaction.

Every credential and address below is made up (RFC 5737 / RFC 3849 documentation addresses, generated
seeds); none is a real value.
"""

from __future__ import annotations

import pytest

from app import journal
from app.program_output import classify, event_type
from app.security import Principal, can_read_raw_logs
from shared import event_types as ET
from shared.redact import MASK, redact
from tests.test_fortress import _no_key, client, operator, owner  # noqa: F401 (fixtures)


@pytest.fixture
def auth(owner):
    return owner

# ── the taxonomy ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("line, kind", [
    # Startup settings are settings, whatever words they hold.
    ("[09:05:21]   failed brk : v19: sell when NIFTY closes back past the channel's far edge, or 1 x IV-sigma",
     "config.loaded"),
    ("[09:06:41]   daily kill : stop the day at Rs 12,000 realised loss", "config.loaded"),
    ("[09:05:11] daily kill : 6% of the book · weekly kill : 10%", "config.loaded"),        # not indented: red until now
    ("[09:05:11] Weekly kill: Rs 18,000", "config.loaded"),
    ("[11:02:00] daily kill: 6.2% lost today, no new trades", "risk.kill_switch"),            # this one did happen
    ("[11:02:00] DAILY KILL: 12,400", "risk.kill_switch"),
    ("[09:06:41] DAY / WEEK KILL SWITCHES (money terms):", "config.loaded"),
    ("[09:06:41] PROFIT LADDER (per trade):", "config.loaded"),
    ("[09:06:41] entries 10:15–14:00, flat by 15:10. Ctrl-C to stop.", "config.loaded"),
    ("[09:06:41] drawdown halt -45% from peak | deploy 40%/trade | position cap 60% | max 10 lots",
     "config.loaded"),
    ("MAX_FAILED_ORDERS = 3", "config.loaded"),
    ("[09:06:41] EXIT SETTINGS: built-in", "config.loaded"),
    # Trading events.
    ("[10:30:01] ENTER BUY CE 25500 x1 lot @ 150.00", "trade.entry"),
    ("[13:16:40] EXIT TRAIL  CE 24500 x65  150.00->210.96  P&L Rs 3962.250", "trade.exit"),
    ("[13:16:40] EXIT ORDER FAILED (timeout) — retry 1", "order.failed"),
    ("[15:10:02] EXIT COULD NOT BE PLACED for NIFTY17NOV2625500CE: timeout", "order.failed"),
    ("[14:42:59] exchange STOP filled 65 of 65 on NIFTY06OCT2622700CE @ 111.45 — cancelling the other exit order",
     "order.filled"),
    ("[11:03:38] cancelling SELL order 24 on NIFTY17NOV2625500CE: not filled after 10s", "order.cancelled"),
    ("[11:03:39] order 24 cancelled: SELL filled 0 of 130 NIFTY17NOV2625500CE", "order.cancelled"),
    ("[11:10:35] exchange STOP filled 65 of 130 on NIFTY17NOV2625500CE @ 131.5 — finishing the trade", "order.filled"),
    ("[12:00:00] order REJECTED by Angel: insufficient funds", "order.rejected"),
    # An open trade that is not being watched, or not what the program thinks it is. All were plain output.
    ("[11:04:11] NO PRICE from Angel for NIFTY17NOV2625500CE for 54s — the bot cannot check its own exits meanwhile.",
     "risk.unprotected"),
    ("[11:02:06] ANGEL LOGIN LOST and logging in again failed (Read timed out) — trying again in 31s.",
     "risk.unprotected"),
    ("[11:03:23] SERVER STOPPING with NIFTY17NOV2625500CE open — left as it is under Angel's own stop at 131.50",
     "risk.unprotected"),
    ("[15:10:02] stopped by user. NIFTY17NOV2625500CE IS STILL OPEN — square it off in the Angel app.",
     "risk.unprotected"),
    ("[11:00:24] ENTRY UNVERIFIED for NIFTY17NOV2625500CE: Read timed out. Angel has not said whether the BUY went "
     "through", "risk.mismatch"),
    ("[11:00:08] UNTRACKED NIFTY OPTION at Angel: NIFTY17NOV2625500PE qty 65 — the bot does NOT manage it",
     "risk.mismatch"),
    ("[11:09:00] ANGEL SHOWS NIFTY17NOV2625500CE SHORT -130. The bot will send NO more orders on it. BUY IT BACK IN "
     "THE ANGEL APP NOW. New entries halted for the day.", "risk.mismatch"),
    ("[11:02:00] DAILY KILL — realised -Rs 12,400 today. Done for the day.", "risk.kill_switch"),
    ("[11:02:00] MAX DRAWDOWN -45.2% breached. Halting all new entries.", "risk.kill_switch"),
    ("[11:02:00] 4 losses in a row — pausing new entries for the day.", "risk.halt"),
    ("[11:02:00] PROFIT LOCK — up Rs 20,300 today. Banking it, done for the day.", "risk.profit_lock"),
    ("[11:20:00] signal C but no ITM contract at DTE 2-6", "signal.skipped"),
    ("[11:20:00] price stream vs Angel's candles: closes differ by up to 4.2 pts in the last 15 min",
     "feed.divergence"),
    ("[11:20:00] Access denied because of exceeding access rate", "broker.rate_limited"),
    ("[13:09:11] Error occurred while making a POST request to Angel (candle.data): DataException: Couldn't parse the "
     "JSON response received from the server: b'Access denied because of exceeding access rate'", "broker.candles_refused"),
    ("[13:09:11] Error occurred while making a POST request to Angel (order.place): DataException: Couldn't parse the "
     "JSON response received from the server: b'Access denied because of exceeding access rate'", "broker.rate_limited"),
    ("[11:32:00] candle feed RATE-LIMITED by Angel (Access denied) - backing off 2s", "broker.rate_limited"),
    ("[11:32:00] NO CANDLES for 61s: rate-limited by Angel (Access denied). No new trade until they come",
     "broker.rate_limited"),
    ("[11:20:00] candles stale for 3 min", "feed.stale"),
    ("Traceback (most recent call last):", "program.crashed"),
    ("ValueError: could not convert string to float: 'x'", "system.error"),
    ("[12:20:00] waiting for the stop", "signal.waiting"),
    ("[12:20:00] heartbeat", "program.output"),
])
def test_a_line_is_typed_by_what_it_is(line, kind):
    assert event_type(line) == kind
    assert classify(line) == ET.SEVERITY[kind]


def test_a_config_line_containing_failed_is_not_an_error():
    line = "[09:05:21]   failed brk : v19: sell when NIFTY closes back past the channel's far edge"
    assert classify(line) == "info", "the keyword grading filed this as an error every morning"
    assert classify("[13:16:40] EXIT ORDER FAILED (timeout)") == "error", "an order that failed still is one"


def test_every_type_has_a_known_severity():
    assert set(ET.SEVERITY.values()) <= set(ET.LEVELS)
    for lvl in ET.LEVELS:
        assert ET.SEVERITY[f"system.{lvl}"] == lvl


def test_a_writer_given_level_stands():
    # Desk housekeeping says "warn": the type follows the level, never the other way round.
    assert ET.infer_type("warn", "api", "could not read a's trade log: x") == "system.warn"
    assert ET.infer_type("info", "api", "3 trades recorded from the program's trade log") == "trade.recorded"
    assert ET.infer_type("critical", "supervisor", "program exited with code 1") == "program.crashed"


def test_repeats_share_a_fingerprint_and_trades_never_collapse():
    a = ET.fingerprint("signal.skipped", "[10:01:00] signal C but no ITM contract at DTE 2-6 (spot 24,312.5)")
    b = ET.fingerprint("signal.skipped", "[10:02:00] signal C but no ITM contract at DTE 2-6 (spot 24,318.0)")
    assert a and a == b
    assert ET.fingerprint("signal.skipped", "[10:02:00] signal P but no ITM contract") != a
    assert ET.fingerprint("trade.entry", "ENTER BUY CE 24500") is None
    assert ET.fingerprint("config.loaded", "  hard stop : -45%") is None


# ── redaction ────────────────────────────────────────────────────────────────

SEED = "JBSWY3DPEHPK3PXP" + "Q7"                       # a made-up base32 seed
JWT = "eyJhbGciOiJIUzUxMiJ9" + ".eyJzdWIiOiJ4In0.c2lnbmF0dXJl"


@pytest.mark.parametrize("line, gone, kept", [
    ("login ok from 203.0.113.7 (public IP)", ["203.0.113.7"], ["login ok from"]),
    ("bound to 198.51.100.4:8443", ["198.51.100.4", "8443"], ["bound to"]),
    ("ipv6 2001:db8::8a2e:370:7334 and ::1 and fe80::1ff:fe23:4567:890a", ["2001:db8", "fe80", "::1"], ["ipv6"]),
    ("mac 02:00:17:04:19:10 / 0A-1B-2C-3D-4E-5F", ["02:00:17:04:19:10", "0A-1B-2C-3D-4E-5F"], ["mac"]),
    ("Authorization: Bearer " + JWT, [JWT, "eyJ"], ["Authorization:"]),
    ("Cookie: meridian_session=abc123; other=zz", ["abc123", "zz"], ["Cookie:"]),
    ("Set-Cookie: sid=s3ss10n; Path=/", ["s3ss10n"], ["Set-Cookie:"]),
    ("headers {'X-Api-Key': 'k3y-v4lue', 'X-Auth-Token': 't0k3n', 'X-UserType': 'USER'}",
     ["k3y-v4lue", "t0k3n"], ["'X-UserType': 'USER'"]),
    ('session {"jwtToken": "abc.def", "feedToken": "f33d", "clientcode": "Z99999"}', ["abc.def", "f33d", "Z99999"],
     ['"jwtToken": "' + MASK + '"']),
    ("client Z123456 logged in", ["Z123456"], ["logged in"]),
    ("logged in as ZZ12345", ["ZZ12345"], ["logged in as"]),
    ("api_key=fakeKey99 and pin: 0000", ["fakeKey99", "0000"], ["api_key="]),
    ("seed " + SEED, [SEED], ["seed"]),
])
def test_credentials_and_addresses_are_masked(line, gone, kept):
    out = redact(line)
    for g in gone:
        assert g not in out, (g, out)
    for k in kept:
        assert k in out, (k, out)


@pytest.mark.parametrize("line", [
    "[10:30:01] ENTER BUY CE 25500 x1 lot @ 150.00",
    "[14:42:59] exchange STOP filled 65 of 65 on NIFTY06OCT2622700CE @ 111.45",
    "BANKNIFTY27NOV25FUT 52,310.25 at 09:15:00 on 2026-11-06",
    "[09:06:41] entries 10:15–14:00, flat by 15:10. Ctrl-C to stop.",
    "price 24350.5 strike 24500 v1.2.3",
])
def test_trading_text_survives_redaction(line):
    assert redact(line) == line


def test_the_writer_stores_lines_redacted(client, auth):
    from app.deps import ctx

    db = ctx().db
    i = db.add_event("warn", "public IP 203.0.113.9 rejected; Authorization: Bearer " + JWT, source="program",
                     extra={"headers": {"Cookie": "sid=s3cr3t"}, "ip": "198.51.100.77"}, algo_id="a1")
    with db.conn() as c:
        row = dict(c.execute("SELECT message, extra FROM events WHERE id = ?", (i,)).fetchone())
    assert "203.0.113.9" not in row["message"] and "eyJ" not in row["message"]
    assert "s3cr3t" not in row["extra"] and "198.51.100.77" not in row["extra"]


def test_archived_lines_are_redacted(tmp_path):
    import gzip
    import json

    from app import retention

    retention._append(tmp_path / "j.jsonl.gz", [{"id": 1, "message": "old 203.0.113.5", "extra": {"x": "::1"}}])
    text = gzip.open(tmp_path / "j.jsonl.gz", "rt").read()
    assert "203.0.113.5" not in text and "::1" not in json.loads(text)["extra"]["x"]


def test_raw_logs_are_one_rule():
    assert can_read_raw_logs(Principal(subject="o", scope="desk", role="owner"))
    assert not can_read_raw_logs(Principal(subject="x", scope="desk", role="operator"))
    assert not can_read_raw_logs(None)


# ── the API ──────────────────────────────────────────────────────────────────

def _seed_day(db, algo="a1"):
    for i in range(5):
        db.add_event("info", f"[10:0{i}:00] signal C but no ITM contract at DTE 2-6 spot 2431{i}",
                     source="program", algo_id=algo, type=ET.classify_line("signal C but no ITM contract"))
    db.add_event("ok", "[10:30:01] ENTER BUY CE 25500 x1 lot @ 150.00", source="program", algo_id=algo,
                 type="trade.entry")
    db.add_event("error", "[10:31:00] order REJECTED by Angel", source="program", algo_id=algo,
                 type="order.rejected")
    db.add_event("info", "[09:05:21]   failed brk : v19: sell when NIFTY closes back", source="program",
                 algo_id=algo, type="config.loaded")


def test_repeats_collapse_into_one_row_with_count(client, auth):
    from app.deps import ctx
    from engine.clock import now_ist

    _seed_day(ctx().db)
    day = now_ist().date().isoformat()
    body = client.get(f"/api/events?group=1&algo=a1&day={day}", headers=auth).json()
    rows = body["events"]
    sig = [r for r in rows if r["type"] == "signal.skipped"]
    assert len(sig) == 1 and sig[0]["count"] == 5
    assert sig[0]["first_ts"] <= sig[0]["last_ts"] and sig[0]["first_id"] < sig[0]["id"]
    assert sum(1 for r in rows if r["type"] == "trade.entry") == 1
    # The group's lines, for expanding it.
    members = client.get(f"/api/events?algo=a1&day={day}&fp={sig[0]['fp']}", headers=auth).json()["events"]
    assert len(members) == 5


def test_filters_by_type_severity_text_and_dates(client, auth):
    from app.deps import ctx
    from engine.clock import now_ist

    _seed_day(ctx().db, algo="a2")
    day = now_ist().date().isoformat()
    get = lambda q: client.get(f"/api/events?algo=a2&{q}", headers=auth).json()["events"]  # noqa: E731
    assert {r["type"] for r in get("type=order")} == {"order.rejected"}
    assert {r["type"] for r in get("type=trade.entry&type=order.rejected")} == {"trade.entry", "order.rejected"}
    assert {r["level"] for r in get("severity=error")} == {"error"}
    assert not [r for r in get("severity=error") if r["type"] == "config.loaded"], "the failed-brk line is info"
    assert len(get("q=ITM%20contract")) == 5
    assert len(get(f"date_from={day}&date_to={day}")) == 8
    assert get("date_from=2001-01-01&date_to=2001-01-02") == []


def test_cursor_paging_walks_every_line_once(client, auth):
    from app.deps import ctx

    db = ctx().db
    for i in range(25):
        db.add_event("info", f"line {i}", source="api", algo_id="pg")
    seen, cursor = [], None
    while True:
        q = "/api/events?algo=pg&limit=10" + (f"&before_id={cursor}" if cursor else "")
        body = client.get(q, headers=auth).json()
        seen += [r["id"] for r in body["events"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == 25 and len(set(seen)) == 25 and seen == sorted(seen, reverse=True)


def test_grouped_paging_has_no_repeats(client, auth):
    from app.deps import ctx

    db = ctx().db
    for i in range(12):
        db.add_event("info", f"distinct message {chr(97 + i)}", source="api", algo_id="gp")
        db.add_event("info", "a repeated note", source="api", algo_id="gp")
    seen, cursor = [], None
    for _ in range(10):
        q = "/api/events?group=1&algo=gp&limit=5" + (f"&before_id={cursor}" if cursor else "")
        body = client.get(q, headers=auth).json()
        seen += [(r["message"], r.get("count")) for r in body["events"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break
    msgs = [m for m, _ in seen]
    assert len(msgs) == len(set(msgs)) == 13
    assert dict(seen)["a repeated note"] == 12


def test_a_search_cannot_find_what_the_screen_hides(client, operator, owner):
    from app.deps import ctx

    with ctx().db.conn() as c:   # a row stored before the writer redacted
        c.execute("INSERT INTO events(ts, level, source, message, algo_id) VALUES(?,?,?,?,?)",
                  ("2026-01-06T10:00:00", "info", "program", "login from 203.0.113.44", "sx"))
    q = "/api/events?algo=sx&day=2026-01-06&q=203.0.113"
    assert client.get(q, headers=operator).json()["events"] == []
    assert len(client.get(q + "&raw=1", headers=owner).json()["events"]) == 1


def test_old_lines_are_backfilled_with_a_type(client, auth):
    from app.deps import ctx

    db = ctx().db
    with db.conn() as c:
        c.execute("INSERT INTO events(ts, level, source, message, algo_id) VALUES(?,?,?,?,?)",
                  ("2026-01-07T09:05:21", "error", "program", "[09:05:21]   failed brk : v19: sell when", "bf"))
        c.execute("INSERT INTO events(ts, level, source, message, algo_id) VALUES(?,?,?,?,?)",
                  ("2026-01-07T09:06:00", "warn", "api", "could not read bf's status file", "bf"))
    # Read before the backfill: the API types it on the fly.
    first = client.get("/api/events?algo=bf&day=2026-01-07", headers=auth).json()["events"]
    assert {r["type"] for r in first} == {"config.loaded", "system.warn"}
    while journal.backfill(db):
        pass
    rows = db.events(algo_id="bf", day="2026-01-07")
    by = {r["type"]: r for r in rows}
    assert by["config.loaded"]["level"] == "info", "a program line is re-graded from its type"
    assert by["system.warn"]["level"] == "warn", "another writer's level stands"
    assert not db.untyped_events()


def test_type_list_endpoint(client, auth):
    body = client.get("/api/events/types", headers=auth).json()
    assert {"type": "config.loaded", "severity": "info"} in body["types"]
    assert body["levels"][-1] == "critical"
