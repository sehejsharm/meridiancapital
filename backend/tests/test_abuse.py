"""What a hostile or broken caller sends, against the running app: guesses all at once, odd values in every
parameter the API takes, ids and bodies out of range, a used ticket, a download that would run in a spreadsheet.

Requests are raced on one event loop, as uvicorn serves them, with the password check on another thread.
"""

from __future__ import annotations

import asyncio
import time
from urllib.parse import parse_qs, quote, urlparse

import httpx
import pyotp
from pathlib import Path

import pytest

from app import devices, params
from app.security import LoginThrottle, issue_token
from tests.auth_helpers import DEVICE, approve, device_headers, owner_name
from tests.test_operators import OWNER_PIN, RAGHAV_PW, _bearer, _create_raghav, _login, client, owner  # noqa: F401

INV_PW = "partner-pass-12345"


# ── guesses sent at once ─────────────────────────────────────────────────────
@pytest.fixture
def slow_hash(monkeypatch):
    """A password check that takes as long as the real one, and says how many were made."""
    from app.fund import investors
    from app.routers import auth

    made = []

    def verify(password, stored):
        made.append(password)
        time.sleep(0.05)
        return password in (OWNER_PIN, INV_PW)

    monkeypatch.setattr("app.security.verify_password", verify)
    monkeypatch.setattr(auth, "verify_password", verify)
    monkeypatch.setattr(investors, "verify_password", verify)
    return made


def _at_once(calls: list[dict]) -> list[int]:
    """Send every request before any is answered; their status codes."""
    from app.config import settings
    from app.main import app
    from app.security import relay_token

    async def run():
        relay = {"X-Meridian-Relay": relay_token(settings.relay_secret)}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
            return await asyncio.gather(*(c.post(x["url"], json=x["json"], headers={**relay, **x.get("headers", {})})
                                          for x in calls))

    return [r.status_code for r in asyncio.run(run())]


def test_wrong_pins_sent_at_once_are_held_to_five(client, slow_hash, monkeypatch):  # noqa: F811
    from app.config import settings

    monkeypatch.setattr(settings, "rate_auth", "10000/60")
    approve()
    codes = _at_once([{"url": "/api/auth/login", "json": {"operator": owner_name(), "password": f"guess-{i}"},
                       "headers": device_headers()} for i in range(40)])
    assert len(slow_hash) == 5
    assert codes.count(401) == 5 and codes.count(429) == 35
    # and the device is locked now, for the right PIN too
    assert _login(client, {"password": OWNER_PIN}).status_code == 429


def test_guesses_from_new_devices_share_one_budget_even_at_once(client, slow_hash, monkeypatch):  # noqa: F811
    from app.config import settings

    monkeypatch.setattr(settings, "rate_auth", "10000/60")
    codes = _at_once([{"url": "/api/auth/login", "json": {"operator": owner_name(), "password": f"guess-{i}"},
                       "headers": {**device_headers(device=f"stranger-{i:04d}-" + "s" * 32),
                                   "X-Meridian-Client-IP": f"198.51.100.{i}"}} for i in range(60)])
    assert len(slow_hash) == devices.unknown_budget.max_failures
    assert codes.count(429) == 60 - devices.unknown_budget.max_failures


def _partner(client, owner, username="race.partner") -> str:  # noqa: F811
    r = client.post("/api/fund/investors", json={"name": "Race", "type": "individual"}, headers=owner)
    assert r.status_code == 200, r.text
    r = client.post(f"/api/fund/investors/{r.json()['investor']['id']}/invite", headers=owner)
    code = r.json()["code"]
    r = client.post("/api/investor/activate", json={"code": code, "username": username, "password": INV_PW})
    secret = parse_qs(urlparse(r.json()["otpauth_uri"]).query)["secret"][0]
    r = client.post("/api/investor/activate/confirm", json={"code": code, "totp": _code(secret, -1)})
    assert r.status_code == 200, r.text
    return secret


def _code(secret: str, offset: int = 0) -> str:
    """A code that is still the same step's when it is checked: not made in a step's last moments."""
    t = pyotp.TOTP(secret)
    left = t.interval - time.time() % t.interval
    if left < 2:
        time.sleep(left + 0.05)
    return t.generate_otp(int(time.time() // t.interval) + offset)


def test_a_partner_code_opens_one_session_however_many_ask_at_once(client, owner, slow_hash):  # noqa: F811
    secret = _partner(client, owner)
    code = _code(secret)
    codes = _at_once([{"url": "/api/investor/login", "json": {"username": "race.partner", "password": INV_PW, "totp": code},
                       "headers": {"X-Meridian-Client-IP": f"198.51.100.{i}"}} for i in range(5)])
    assert sorted(codes) == [200, 401, 401, 401, 401]


def test_a_partner_password_cannot_be_tried_through_the_reset_page(client, owner, slow_hash):  # noqa: F811
    """From one address each: the limit is per username too, as at sign-in."""
    _partner(client, owner)
    made = len(slow_hash)
    for i in range(12):
        client.post("/api/investor/reset-request", json={"username": "race.partner", "password": f"guess-{i}"},
                    headers={"X-Meridian-Client-IP": f"203.0.113.{i}"})
    assert len(slow_hash) - made == 5


def test_a_guess_that_breaks_off_leaves_no_one_locked_out():
    t = LoginThrottle()
    for _ in range(50):
        with pytest.raises(RuntimeError), t.attempt("k"):
            raise RuntimeError("the caller went away")
    assert not t._checking
    with t.attempt("k"):
        t.succeed("k")


def test_a_flood_of_addresses_does_not_stay_in_memory(monkeypatch):
    monkeypatch.setattr(LoginThrottle, "MAX_KEYS", 100)
    t = LoginThrottle()
    now = [1_000_000.0]
    monkeypatch.setattr("app.security.time.time", lambda: now[0])
    for _ in range(5):
        t.fail("ip:repeat")
    for wave in range(20):
        for i in range(60):
            t.fail(f"ip:{wave}.{i}")
        now[0] += t.window_sec + 1
    assert len(t._hits) <= 2 * t.MAX_KEYS                     # 1,200 addresses came by
    assert t._strikes == {"ip:repeat": 1} and "ip:repeat" in t._locked      # a repeat offender is remembered
    now[0] += t.STRIKES_KEPT_SEC + t.max_lockout_sec
    for i in range(300):
        t.fail(f"ip:late.{i}")
    assert not t._strikes                                     # but not for ever


# ── accounts ─────────────────────────────────────────────────────────────────
def test_giving_access_asks_for_the_password_again_and_taking_it_away_never_does(client, owner, monkeypatch):  # noqa: F811
    from app import security

    _create_raghav(client, owner)
    monkeypatch.setattr(security, "recently_verified", lambda _p, now=None: False)
    new = {"name": "Mallory", "password": "mallory-pass-1", "role": "founder"}
    for method, path, body in (("POST", "/api/operators", new),
                               ("POST", "/api/operators/raghav/password", {"password": "another-pass-1"}),
                               ("POST", "/api/operators/raghav/enable", None)):
        r = client.request(method, path, json=body, headers=owner)
        assert (r.status_code, r.json()["detail"]) == (403, "verify password"), path
    assert client.post("/api/operators/raghav/disable", headers=owner).status_code == 200
    assert client.delete("/api/operators/raghav", headers=owner).status_code == 200
    assert client.get("/api/operators", headers=owner).json()["operators"][1:] == []


def test_a_new_account_does_not_get_a_deleted_ones_fund_role(client, owner):  # noqa: F811
    from app.deps import ctx
    from app.fund import governance, models

    _create_raghav(client, owner)
    governance.grant(ctx().db, "raghav", "fund_admin", "owner")
    client.delete("/api/operators/raghav", headers=owner)
    _create_raghav(client, owner)
    assert [r["role"] for r in governance.list_roles(ctx().db)[1:]] == [governance.DEFAULT_ROLE]
    # Nor one left behind by a delete that did not clear it.
    client.delete("/api/operators/raghav", headers=owner)
    models.ensure(ctx().db)
    with ctx().db.conn() as c:
        c.execute("INSERT INTO fund_roles(subject, role, granted_by, granted_ts) VALUES('raghav','fund_admin','x','x')")
    _create_raghav(client, owner)
    assert [r["role"] for r in governance.list_roles(ctx().db)[1:]] == [governance.DEFAULT_ROLE]


# ── odd requests ─────────────────────────────────────────────────────────────
def test_a_relay_header_with_an_odd_digit_is_refused_not_an_error():
    """A superscript two is a digit to str.isdigit and an error to int. Asked directly: the test client
    writes that byte as two."""
    from starlette.requests import Request

    from app.config import settings
    from app.security import relay_ok, relay_token

    def answer(value: bytes) -> bool:
        return relay_ok(Request({"type": "http", "headers": [(b"x-meridian-relay", value)]}))

    for value in (b"v1.\xb2.x", b"v1.1\xb3.x", b"\xff", b"v1." + b"9" * 190 + b".x", b"v1..x", b""):
        assert answer(value) is False, value
    assert answer(relay_token(settings.relay_secret).encode()) is True


def test_a_refused_request_is_not_repeated_back(client):  # noqa: F811
    r = client.post("/api/auth/login", json={"operator": "x" * 65, "password": "my-secret-pin"}, headers=device_headers())
    assert r.status_code == 422 and "x" * 65 not in r.text and r.json()["detail"][0]["loc"] == ["body", "operator"]
    # Half of a character pair: valid JSON, impossible as UTF-8, so no answer may repeat it.
    for path in ("/api/auth/login", "/api/investor/login"):
        r = client.post(path, content=b'{"operator":"\\ud800","username":"\\ud800","password":"\\ud800","totp":"1"}',
                        headers={**device_headers(), "Content-Type": "application/json"})
        assert r.status_code == 422, path


def test_a_body_past_the_limit_is_refused_unread(client):  # noqa: F811
    r = client.post("/api/auth/login", content=b"x" * (4 * 1024 * 1024 + 1), headers=device_headers())
    assert r.status_code == 413

    def unsaid(pieces):                                    # sent in pieces, with no Content-Length
        for _ in range(pieces):
            taken.append(1)
            yield b"x" * 1024 * 1024

    taken: list[int] = []
    r = client.post("/api/auth/login", content=unsaid(9), headers=device_headers())
    assert r.status_code == 413 and r.json()["detail"] == "that is too large to send"
    r = client.post("/api/auth/login", content=unsaid(1), headers=device_headers())
    assert r.status_code == 422, "under the limit it is read, and is not a sign-in"


HOSTILE = {
    "integer": [str(2 ** 70), str(-(2 ** 70)), str(2 ** 63)],
    "string": ["\x00", "a\x00b", "अल्गो", "😀", "../../etc/passwd", "a\r\nX-Evil: 1", '"; rm', "x" * 5000, "=1+1"],
    "date": ["2026-02-30", "0000-01-01", "2026-13-01", "9999-12-31", "0001-01-01"],
}
OUTSIDE = {"/api/news", "/api/market/nifty", "/api/desk/metrics", "/api/ticker"}      # they ask other sites


def _reads():
    from app.main import app

    for path, ops in app.openapi()["paths"].items():
        if "get" in ops and path not in OUTSIDE and not path.startswith("/api/investor"):
            yield path, ops["get"].get("parameters", [])


def _kind(p: dict) -> str:
    schema = str(p.get("schema"))
    if "\\d{4}-" in schema or "'date'" in schema or p["name"] in ("day", "date", "start", "end", "date_from", "date_to"):
        return "date"
    return "integer" if "'integer'" in schema else "string"


def test_no_read_answers_500_to_an_odd_parameter(client, owner):  # noqa: F811
    """Every GET route and every parameter it takes, from the API's own schema, so a new route is covered too."""
    # Production answers 500 where a TestClient raises.
    from fastapi.testclient import TestClient

    from app.main import app

    quiet, bad, asked = TestClient(app, raise_server_exceptions=False), [], 0
    for path, parameters in _reads():
        url = path
        for p in parameters:
            if p["in"] == "path":
                url = url.replace("{%s}" % p["name"], "1" if _kind(p) == "integer" else "check")
        needed = {p["name"]: {"integer": "1", "date": "2026-12-21"}.get(_kind(p), "check")
                  for p in parameters if p["in"] == "query" and p.get("required")}
        for p in parameters:
            for value in HOSTILE[_kind(p)] + (HOSTILE["string"][:3] if _kind(p) == "date" else []):
                if p["in"] == "path":
                    at = path.replace("{%s}" % p["name"], quote(value, safe=""))
                    for q in parameters:
                        if q["in"] == "path" and q is not p:
                            at = at.replace("{%s}" % q["name"], "1" if _kind(q) == "integer" else "check")
                    r = quiet.get(at, params=needed, headers=owner)
                else:
                    r = quiet.get(url, params={**needed, p["name"]: value}, headers=owner)
                asked += 1
                if r.status_code >= 500:
                    bad.append(f"{r.status_code} {path} {p['name']}={value[:20]!r}")
                assert "\n" not in r.headers.get("content-disposition", "")
    assert asked > 400 and not bad, "\n".join(bad)


def test_an_id_too_large_for_the_database_is_the_callers_mistake(client, owner):  # noqa: F811
    """Every change that names a row by number, from the schema."""
    from fastapi.testclient import TestClient

    from app.main import app

    quiet, asked = TestClient(app, raise_server_exceptions=False), 0
    for path, ops in app.openapi()["paths"].items():
        for method, op in ops.items():
            ids = [p for p in op.get("parameters", []) if p["in"] == "path"]
            if method == "get" or not any(_kind(p) == "integer" for p in ids):
                continue
            url = path
            for p in ids:
                url = url.replace("{%s}" % p["name"], str(2 ** 70) if _kind(p) == "integer" else "check")
            r = quiet.request(method.upper(), url, json={}, headers=owner)
            asked += 1
            assert 400 <= r.status_code < 500, (method, path, r.status_code, r.text)
    assert asked > 20


# ── uploads, the live feed, downloads ────────────────────────────────────────
PROGRAM = "import sys\nif __name__ == '__main__':\n    print('--paper' in sys.argv, '--live' in sys.argv)\n"


@pytest.mark.parametrize("algo_id", ["x" * 300, "../../escape", "a/b", "-dash", "Upper Case", "a\x00b", "probe-shadow", "é"])
def test_a_new_algorithm_needs_a_plain_id(client, owner, algo_id):  # noqa: F811
    r = client.post("/api/algos", json={"name": "Probe", "algo_id": algo_id, "source": PROGRAM}, headers=owner)
    assert r.status_code == 400, r.text
    assert client.get("/api/status", headers=owner).status_code == 200
    assert not [a for a in client.get("/api/algos", headers=owner).json()["algos"] if a["id"] == algo_id]


def test_an_algorithm_already_on_record_keeps_its_id(client, owner):  # noqa: F811
    from app.deps import ctx

    ctx().db.upsert_algo("Old_Style.Id", "From before the rule")
    r = client.post("/api/algos", json={"name": "Old", "algo_id": "Old_Style.Id", "source": PROGRAM}, headers=owner)
    assert r.status_code == 200, r.text


def test_every_name_makes_an_id_the_rule_allows():
    from app.algo_store import slugify

    for name in ("Ganesh Kavach 50K", "a" * 39 + " b", "अल्गो", "--x--", "Config #5 v3 (final) — Dec 2026, second try!"):
        assert params.NEW_ALGO_ID.match(slugify(name)), slugify(name)


def test_a_feed_ticket_opens_one_feed(client, owner):  # noqa: F811
    from starlette.websockets import WebSocketDisconnect

    ticket = client.post("/api/auth/ws-ticket", headers=owner).json()["ticket"]
    with client.websocket_connect(f"/ws/live?ticket={ticket}") as ws:
        assert ws.receive_json()["type"] == "hello"
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(f"/ws/live?ticket={ticket}") as ws:
        ws.receive_json()


def test_a_client_that_keeps_talking_to_the_feed_is_closed(client, owner):  # noqa: F811
    """A dashboard only listens. Reading what one signed-in client sent without end took two thirds of a core."""
    from starlette.websockets import WebSocketDisconnect

    from app.routers.ws import MAX_HEARD

    ticket = client.post("/api/auth/ws-ticket", headers=owner).json()["ticket"]
    with client.websocket_connect(f"/ws/live?ticket={ticket}") as ws:
        assert ws.receive_json()["type"] == "hello"
        for _ in range(MAX_HEARD):
            ws.send_text("x")
        with pytest.raises(WebSocketDisconnect) as closed:
            while True:
                ws.receive_json()                       # what was on its way already, then the close
    assert closed.value.code == 1008
    for unit in ("meridian-api.service", "meridian-feed.service"):
        assert " --ws-max-size 4096 " in (Path(__file__).parent.parent / "deploy" / unit).read_text(), unit


def test_a_ticket_without_an_id_is_refused():
    """Every ticket the API makes has one; without it nothing could tell a second use from the first."""
    from app import security

    assert security._spend_ticket({"exp": time.time() + 60}) is False
    assert issue_token("x", 60, scope="ws").count(".") == 2


def test_downloads_neither_run_in_a_spreadsheet_nor_change_a_number(client, owner):  # noqa: F811
    from app.deps import ctx
    from engine.clock import now_ist

    day = now_ist().date().isoformat()
    ctx().db.add_event("info", '=HYPERLINK("http://evil.example","click")', source="program", algo_id="gk50k")
    ctx().db.add_trade({"entry_ts": f"{day}T10:00:00", "exit_ts": f"{day}T10:05:00", "session_date": day, "mode": "live",
                        "side": "CE", "strike": 25500, "expiry": day, "tsym": "=cmd|calc", "lots": 1, "qty": 65,
                        "entry_prem": 150.0, "exit_prem": 140.0, "gross": -650.0, "charges": 70.0, "net": -720.0,
                        "reason": "@SUM(A1)", "algo_id": "gk50k"})
    log = client.get(f"/api/logs.csv?day={day}", headers=owner).text
    assert "'=HYPERLINK" in log and ",=HYPERLINK" not in log and ',"=HYPERLINK' not in log
    for path in ("/api/reports.csv", "/api/tax.csv"):
        text = client.get(path, headers=owner).text
        assert "-720.0" in text and "'-720" not in text, path
        assert ",=cmd" not in text and ",@SUM" not in text, path
    assert params.csv_row(["=1", "-x", -5, 1.5, None, "plain"]) == ["'=1", "'-x", -5, 1.5, None, "plain"]
    assert params.attachment('a"b\r\nX: 1अ.csv') == {"Content-Disposition": 'attachment; filename="a_b_X_1_.csv"'}


assert DEVICE and RAGHAV_PW and _bearer      # the shared helpers this file relies on
