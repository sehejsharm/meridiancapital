"""The fund API: owner-only writes with the step-up, operators read, everything audited,
contact details sealed and never logged, investor sign-in, and investors kept to their own data.

All names, amounts and codes are made up for the test.
"""

from __future__ import annotations

import base64
import time
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pyotp
import pytest
from fastapi.testclient import TestClient

from app import crypto_store
from app.security import hash_password
from tests.auth_helpers import approve, device_headers, owner_name

OWNER_PIN = "owner-fund-pin-5151"
OP_PW = "operator-fund-777"
INV_PW = "investor-password-long-1"
KEY = base64.b64encode(b"F" * 32).decode()
KYC_DONE = {k: {"status": "done"} for k in ("eligibility", "pan", "identity", "address", "bank", "photo", "fatca_crs",
                                             "pep_sanctions", "risk_profile", "nominee", "fee_schedule",
                                             "offering_document", "subscription_agreement")} | {"side_letter": {"status": "na"}}


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    from app import security
    from app.fund import investors

    monkeypatch.setenv(crypto_store.KEY_ENV, KEY)
    security.forget_verifications()
    for d in (investors.throttle._hits, investors.throttle._locked, investors.throttle._strikes):
        d.clear()
    yield
    security.forget_verifications()


@pytest.fixture
def client(monkeypatch, tmp_path):
    from app import deps, notify, operators
    from app.config import settings
    from app.fund import investors
    from tests.test_algos import FakeSupervisor

    monkeypatch.setattr(settings, "db_path", tmp_path / "fund.db")
    monkeypatch.setattr(settings, "password_hash", hash_password(OWNER_PIN, rounds=1000))
    monkeypatch.setattr(deps, "Supervisor", FakeSupervisor)
    monkeypatch.setattr(operators, "hash_password", lambda p: hash_password(p, rounds=1000))
    monkeypatch.setattr(investors, "hash_password", lambda p: hash_password(p, rounds=1000))
    monkeypatch.setattr(notify, "send", lambda *a, **k: {})
    from app.main import app

    with TestClient(app) as c:
        yield c


def _bearer(r) -> dict:
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _login(client, body: dict, device: str | None = None):
    kw = {"device": device} if device else {}
    approve(**kw)
    return client.post("/api/auth/login", json={"operator": owner_name(), **body}, headers=device_headers(**kw))


@pytest.fixture
def owner(client):
    return _bearer(_login(client, {"password": OWNER_PIN}))


@pytest.fixture
def operator(client, owner):
    r = client.post("/api/operators", json={"name": "fundop", "password": OP_PW}, headers=owner)
    assert r.status_code == 200, r.text
    return _bearer(_login(client, {"operator": "fundop", "password": OP_PW}, device="op-device-" + "o" * 40))


@pytest.fixture
def stale_owner(client):
    from app.config import settings
    from app.security import issue_token

    device_id = approve()
    tok = issue_token(settings.operator, 3600, auth_time=int(time.time()) - 1200, device=device_id,
                      extra={"role": "owner"})
    return {"Authorization": f"Bearer {tok}"}


def _day(n: int) -> str:
    from engine.clock import now_ist

    return (now_ist().date() - timedelta(days=n)).isoformat()


def _db():
    from app.deps import ctx

    return ctx().db


@pytest.fixture
def books(client, owner):
    """A fund with one algorithm, two investors (A and B) and a house account, and 20 days of equity."""
    db = _db()
    db.upsert_algo("fundalgo", "Fund Algo")
    db.upsert_algo("other", "Other Algo")
    f = client.post("/api/fund/funds", json={"name": "Alpha Fund", "inception": _day(30),
                                             "terms": {"crystallization": "quarterly"}}, headers=owner)
    assert f.status_code == 200, f.text
    fid = f.json()["fund"]["id"]
    assert client.post(f"/api/fund/funds/{fid}/algos", json={"algo_id": "fundalgo"}, headers=owner).status_code == 200
    ids = {}
    for name, extra in (("Investor A", {"contact": {"email": "a@example.invalid", "phone": "+91 98765 43210"}}),
                        ("Investor B", {}), ("House", {"fee_exempt": True})):
        r = client.post("/api/fund/investors", json={"name": name, "type": "individual", "onboarding": KYC_DONE,
                                                     **extra}, headers=owner)
        assert r.status_code == 200, r.text
        ids[name] = r.json()["investor"]["id"]
    for name, amt in (("Investor A", 300_000), ("Investor B", 200_000), ("House", 100_000)):
        r = client.post(f"/api/fund/investors/{ids[name]}/commitments",
                        json={"fund_id": fid, "amount": amt * 2, "date": _day(30)}, headers=owner)
        assert r.status_code == 200, r.text
        for kind in ("call", "contribution"):
            r = client.post("/api/fund/transactions", json={"investor_id": ids[name], "fund_id": fid, "type": kind,
                                                           "amount": amt, "date": _day(30)}, headers=owner)
            assert r.status_code == 200, r.text
    eq = 600_000.0
    for n in range(30, 0, -1):
        eq *= 1.002
        db.add_equity_sample(_day(n), round(eq, 2), 0.0, eq, 0.0, algo_id="fundalgo")
    return {"fund": fid, **ids}


# ── who may write ────────────────────────────────────────────────────────────
def _writes(books) -> list[tuple[str, str, dict | None]]:
    fid, a = books["fund"], books["Investor A"]
    return [
        ("post", "/api/fund/funds", {"name": "Another"}),
        ("patch", f"/api/fund/funds/{fid}", {"name": "Renamed"}),
        ("post", f"/api/fund/funds/{fid}/algos", {"algo_id": "other"}),
        ("delete", f"/api/fund/funds/{fid}/algos/fundalgo", None),
        ("post", "/api/fund/investors", {"name": "New"}),
        ("patch", f"/api/fund/investors/{a}", {"notes": "x"}),
        ("post", f"/api/fund/investors/{a}/commitments", {"fund_id": fid, "amount": 1}),
        ("post", "/api/fund/transactions", {"investor_id": a, "fund_id": fid, "type": "call", "amount": 1}),
        ("delete", "/api/fund/transactions/1", None),
        ("post", f"/api/fund/funds/{fid}/crystallize", {"period_end": _day(1)}),
        ("post", f"/api/fund/investors/{a}/invite", None),
        ("delete", f"/api/fund/investors/{a}/login", None),
        ("post", "/api/fund/updates", {"title": "t", "body": "b"}),
    ]


def _call(client, method, url, body, headers):
    return client.request(method.upper(), url, json=body, headers=headers)


def test_operators_read_but_never_write(client, books, operator):
    for url in ("/api/fund/overview", "/api/fund/funds", f"/api/fund/funds/{books['fund']}/nav",
                "/api/fund/investors", f"/api/fund/investors/{books['Investor A']}", "/api/fund/transactions",
                "/api/fund/fees", "/api/fund/updates", "/api/fund/analytics?scope=firm"):
        r = client.get(url, headers=operator)
        assert r.status_code == 200, (url, r.text)
    for method, url, body in _writes(books):
        r = _call(client, method, url, body, operator)
        assert r.status_code == 403 and "cannot do this" in r.json()["detail"], (url, r.text)


def test_the_owner_needs_a_fresh_password_for_every_write(client, books, stale_owner):
    for method, url, body in _writes(books):
        r = _call(client, method, url, body, stale_owner)
        assert r.status_code == 403 and r.json()["detail"] == "verify password", (url, r.text)
    assert client.get("/api/fund/overview", headers=stale_owner).status_code == 200
    assert client.post("/api/auth/verify", json={"password": OWNER_PIN}, headers=stale_owner).status_code == 200
    r = client.post("/api/fund/updates", json={"title": "Q3 letter", "body": "Dear investors"}, headers=stale_owner)
    assert r.status_code == 200, r.text


def test_writes_are_audited_and_contact_details_sealed_never_logged(client, books, owner, operator):
    from app import audit

    db = _db()
    rows = audit.query(db, limit=500, action="fund")["rows"]
    actions = {r["action"] for r in rows}
    assert {"fund.fund.create", "fund.algo.add", "fund.investor.create", "fund.commitment.add", "fund.tx.call",
            "fund.tx.contribution"} <= actions
    assert all(r["actor"] for r in rows)
    r = client.patch(f"/api/fund/investors/{books['Investor A']}",
                     json={"contact": {"email": "new@example.invalid"}}, headers=owner)
    assert r.status_code == 200 and r.json()["investor"]["contact"] == {"email": "new@example.invalid"}
    detail = " ".join(r["detail"] for r in audit.query(db, limit=500)["rows"])
    assert "example.invalid" not in detail and "98765" not in detail
    with db.conn() as c:
        stored = c.execute("SELECT contact FROM fund_investors WHERE id = ?", (books["Investor A"],)).fetchone()[0]
    assert stored.startswith(crypto_store.PREFIX) and "example" not in stored
    assert client.get(f"/api/fund/investors/{books['Investor A']}", headers=operator).json()["investor"]["contact"] is None
    assert client.get(f"/api/fund/investors/{books['Investor A']}",
                      headers=owner).json()["investor"]["contact"] == {"email": "new@example.invalid"}


def _on_the_books() -> list[str]:
    """Everything the partner books and the audit log hold."""
    import sqlite3

    c = sqlite3.connect(f"file:{_db().path}?mode=ro", uri=True)
    try:
        return [line for line in c.iterdump() if line.startswith(('INSERT INTO "fund_', 'INSERT INTO "audit_log'))]
    finally:
        c.close()


def test_a_change_whose_audit_line_cannot_be_saved_is_not_made(client, books, owner, monkeypatch):
    """The change used to stay, while the answer said it was not done: money entered again was counted twice."""
    import sqlite3

    from shared import audit_chain

    before, append = _on_the_books(), audit_chain.append

    def full(conn, ts, actor, action, *rest):
        if action.startswith("fund."):
            raise sqlite3.OperationalError("database or disk is full")
        return append(conn, ts, actor, action, *rest)

    monkeypatch.setattr(audit_chain, "append", full)
    for method, url, body in _writes(books):
        r = _call(client, method, url, body, owner)
        assert r.status_code == 503 and "cannot save anything right now" in r.json()["detail"], (method, url, r.text)
        assert _on_the_books() == before, (method, url)
    monkeypatch.setattr(audit_chain, "append", append)
    money = {"investor_id": books["Investor A"], "fund_id": books["fund"], "type": "contribution", "amount": 50_000}
    assert client.post("/api/fund/transactions", json=money, headers=owner).status_code == 200
    assert len(_on_the_books()) == len(before) + 2                                      # the money, and the line about it
    assert client.get("/api/audit/verify", headers=owner).json()["ok"]


def test_transactions_are_checked(client, books, owner):
    fid, a = books["fund"], books["Investor A"]

    def post(**kw):
        return client.post("/api/fund/transactions", json={"fund_id": fid, "investor_id": a, **kw}, headers=owner)

    assert post(type="contribution", amount="10.001").status_code == 400          # more than paisa
    assert post(type="contribution", amount=-5).status_code == 400
    assert post(type="gift", amount=5).status_code == 400
    assert post(type="contribution", amount=5, date=_day(-3)).status_code == 400    # in the future
    assert post(type="contribution", amount=5, date=_day(400)).status_code == 400   # before inception
    assert post(type="redemption", amount=10_000_000).status_code == 400            # more than the account
    r = post(type="redemption", amount=50_000, note="partial")
    assert r.status_code == 200, r.text
    assert client.post("/api/fund/transactions", json={"fund_id": fid, "type": "fee_payment", "amount": 10**9},
                       headers=owner).status_code == 400
    tid = r.json()["transaction"]["id"]
    assert client.delete(f"/api/fund/transactions/{tid}", headers=owner).status_code == 200
    assert client.delete(f"/api/fund/transactions/{tid}", headers=owner).status_code == 400


def test_the_books_over_the_api(client, books, owner):
    fid = books["fund"]
    nav = client.get(f"/api/fund/funds/{fid}/nav", headers=owner).json()
    rows = nav["rows"]
    assert rows[0]["date"] == _day(30) and rows[0]["flows"] == 600_000.0
    assert set(rows[0]) >= {"date", "nav", "flows", "gross_pnl", "mgmt_fee", "perf_fee_accrued",
                            "perf_fee_crystallized", "net_return_pct"}
    for r in rows:
        assert round(r["investor_capital"] + r["manager_balance"], 2) == r["nav"]
    ov = client.get("/api/fund/overview", headers=owner).json()
    assert ov["firm"]["aum"] == rows[-1]["nav"]
    assert ov["firm"]["committed"] == 1_200_000.0 and ov["firm"]["called"] == 600_000.0
    assert ov["firm"]["uncalled"] == 600_000.0
    assert {"day", "mtd", "ytd", "itd"} <= set(ov["firm"]["returns"])
    assert any(a["algo_id"] == "other" and a["fund_id"] is None for a in ov["algos"])
    fees = client.get(f"/api/fund/fees?fund_id={fid}", headers=owner).json()["funds"][0]
    house = next(i for i in fees["investors"] if i["investor_id"] == books["House"])
    assert house["mgmt_fee_itd"] == 0 and fees["management"]["collected_itd"] > 0
    an = client.get(f"/api/fund/analytics?scope=fund:{fid}", headers=owner).json()
    assert an["metrics"]["days"] >= 1 and an["attribution"][0]["algo_id"] == "fundalgo"
    assert client.get("/api/fund/analytics?scope=algo:other", headers=owner).status_code == 200
    assert client.get("/api/fund/analytics?scope=algo:nope", headers=owner).status_code == 404
    r = client.post(f"/api/fund/funds/{fid}/crystallize", json={"period_end": _day(1)}, headers=owner)
    assert r.status_code == 200 and r.json()["total"] > 0


def test_paper_money_is_in_no_figure_of_the_firms(client, books, owner):
    """An algorithm on paper is listed as that and adds to nothing: not the assets, the profit, the firm's own capital
    or the alerts. A second fund with one in it, and one in no fund, had their whole paper balances in the figures."""
    db, fid = _db(), books["fund"]
    before = client.get("/api/fund/overview", headers=owner).json()
    assert not any(a["paper"] for a in before["algos"]) and before["firm"]["paper_algos"] == 0
    f2 = client.post("/api/fund/funds", json={"name": "Second Fund", "inception": _day(20)}, headers=owner).json()["fund"]["id"]
    assert client.post(f"/api/fund/funds/{f2}/algos", json={"algo_id": "other"}, headers=owner).status_code == 200
    db.upsert_algo("free", "In no fund")
    for n in range(20, 0, -1):
        db.add_equity_sample(_day(n), 50_000.0 + 100 * n, 0.0, 60_000.0, 0.0, algo_id="other", mode="paper")
        db.add_equity_sample(_day(n), 9_000_000.0 - 1000 * n, 0.0, 9_000_000.0, 0.0, algo_id="free", mode="paper")
    ov = client.get("/api/fund/overview", headers=owner).json()
    firm, was = ov["firm"], before["firm"]
    assert (firm["proprietary_capital"], firm["proprietary_algos"], firm["paper_algos"]) == (0.0, 0, 2)
    assert {k: v for k, v in firm.items() if k not in ("paper_algos", "funds")} == \
        {k: v for k, v in was.items() if k not in ("paper_algos", "funds")}, "nothing else has moved"
    second = next(f for f in ov["funds"] if f["id"] == f2)
    assert second["nav"] == 0 and second["paper_algos"] == ["other"] and second["partners"]["rows"] == []
    assert next(f for f in ov["funds"] if f["id"] == fid)["paper_algos"] == []
    on_paper = {a["algo_id"]: a["equity"] for a in ov["algos"] if a["paper"]}
    assert on_paper == {"other": 50_100.0, "free": 8_999_000.0}, "their own figures, called paper"
    assert not [a for a in ov["alerts"] if a.get("algo_id") in on_paper]
    assert client.get("/api/fund/analytics?scope=algo:free", headers=owner).json()["paper"] is True
    fund_scope = client.get(f"/api/fund/analytics?scope=fund:{f2}", headers=owner).json()
    assert fund_scope["paper"] is False and fund_scope["attribution"] == []
    assert client.get("/api/fund/analytics?scope=firm", headers=owner).json()["attribution"][0]["algo_id"] == "fundalgo"
    # Its first real-money balance is the firm's own capital from then on.
    db.add_equity_sample(_day(0), 25_000.0, 0.0, 25_000.0, 0.0, algo_id="free", mode="live")
    firm = client.get("/api/fund/overview", headers=owner).json()["firm"]
    assert (firm["proprietary_capital"], firm["proprietary_algos"], firm["paper_algos"]) == (25_000.0, 1, 1)


def test_each_partners_money_is_told_the_same_way_everywhere(client, books, owner):
    """The overview, the fund, the investor's own page and the partner's portal: one set of figures."""
    fid, a = books["fund"], books["Investor A"]
    r = client.post("/api/fund/transactions", json={"investor_id": a, "fund_id": fid, "type": "distribution",
                                                    "amount": 1_000, "date": _day(5)}, headers=owner)
    assert r.status_code == 200, r.text
    ov = client.get("/api/fund/overview", headers=owner).json()
    listed = next(f for f in ov["funds"] if f["id"] == fid)["partners"]
    assert client.get(f"/api/fund/funds/{fid}", headers=owner).json()["partners"] == listed
    assert listed["nav"] == ov["firm"]["aum"] == round(listed["total"]["current_value"] + listed["fees_in_fund"], 2)
    line = next(r for r in listed["rows"] if r["investor_id"] == a)
    page = client.get(f"/api/fund/investors/{a}", headers=owner).json()
    _, secret = _activate(client, owner, a, "inv.a")
    portal = _investor_login(client, "inv.a", secret)
    own = client.get("/api/investor/accounts", headers=portal).json()["accounts"]
    money = [k for k in line if k not in ("investor_id", "name", "fee_exempt")]
    assert {"contributed", "distributed", "paid_from_profit", "paid_from_capital", "capital_in", "current_value", "profit_in",
            "pnl", "realised", "unrealised", "share_of_capital_pct", "share_of_fund_pct"} == set(money)
    for one in (page["accounts"][0], own[0]):
        assert {k: one[k] for k in money} == {k: line[k] for k in money}
    # 3, 2 and 1 lakh were put in; the 1,000 A took out was profit, so A still owns half.
    assert (line["share_of_capital_pct"], line["capital_in"], line["paid_from_profit"]) == (50.0, 300_000.0, 1_000.0)
    for rows in (page["transactions"], client.get(f"/api/fund/transactions?investor_id={a}", headers=owner).json()["transactions"],
                 client.get("/api/investor/transactions", headers=portal).json()["transactions"]):
        out = next(t for t in rows if t["type"] == "distribution")
        assert (out["from_profit"], out["from_capital"]) == (1_000.0, 0.0)
    assert set(own[0]) & {"name", "investor_id", "partners"} == set(), "nobody else's"
    # What it said before it was opened, for an investor with no money in yet.
    r = client.post("/api/fund/investors", json={"name": "New One"}, headers=owner).json()["investor"]["id"]
    client.post(f"/api/fund/investors/{r}/commitments", json={"fund_id": fid, "amount": 5, "date": _day(1)}, headers=owner)
    empty = client.get(f"/api/fund/investors/{r}", headers=owner).json()["accounts"][0]
    assert {empty[k] for k in money} == {0.0} and empty["pnl_pct"] is None


def test_statement_pdf(client, books, owner):
    from engine.clock import now_ist

    period = now_ist().strftime("%Y-%m")
    r = client.get(f"/api/fund/investors/{books['Investor A']}/statement?period={period}", headers=owner)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF-1.4") and b"Capital account statement" in r.content
    assert b"High-water mark" in r.content and b"Alpha Fund".upper() in r.content
    assert client.get(f"/api/fund/investors/{books['Investor A']}/statement?period=2026-13",
                      headers=owner).status_code == 400
    from app.fund import statements

    st = statements.statement(_db(), books["Investor A"], period)
    s = st["funds"][0]
    assert round(s["opening_value"] + s["contributions"] - s["redemptions"] + s["gross_pnl"] - s["mgmt_fee"]
                 - s["perf_fee"], 2) == s["closing_value"]


# ── investor sign-in ─────────────────────────────────────────────────────────
def _code(secret: str, offset: int = 0) -> str:
    t = pyotp.TOTP(secret)
    left = t.interval - time.time() % t.interval
    if left < 2:                       # made in a step's last moments, it is another step's when it is checked
        time.sleep(left + 0.05)
    return t.generate_otp(int(time.time() // t.interval) + offset)


def _activate(client, owner, investor_id: int, username: str) -> tuple[str, str]:
    r = client.post(f"/api/fund/investors/{investor_id}/invite", headers=owner)
    assert r.status_code == 200, r.text
    code = r.json()["code"]
    r = client.post("/api/investor/activate", json={"code": code, "username": username, "password": INV_PW})
    assert r.status_code == 200, r.text
    uri = r.json()["otpauth_uri"]
    secret = parse_qs(urlparse(uri).query)["secret"][0]
    r = client.post("/api/investor/activate/confirm", json={"code": code, "totp": _code(secret, -1)})
    assert r.status_code == 200, r.text
    return code, secret


def _investor_login(client, username: str, secret: str, offset: int = 0) -> dict:
    r = client.post("/api/investor/login", json={"username": username, "password": INV_PW,
                                                 "totp": _code(secret, offset)})
    return _bearer(r)


def test_invite_is_single_use_and_the_authenticator_is_required(client, books, owner):
    code, secret = _activate(client, owner, books["Investor A"], "inv.a")
    # Used: neither step accepts it again.
    assert client.post("/api/investor/activate", json={"code": code, "username": "inv.a2",
                                                       "password": INV_PW}).status_code == 400
    assert client.post("/api/investor/activate/confirm", json={"code": code, "totp": _code(secret)}).status_code == 400
    # No TOTP, a wrong one, or the one already used: refused.
    for totp in ("", "000000", _code(secret, -1)):
        r = client.post("/api/investor/login", json={"username": "inv.a", "password": INV_PW, "totp": totp or "x"})
        assert r.status_code in (401, 422), totp
    hdr = _investor_login(client, "inv.a", secret)
    assert client.get("/api/investor/me", headers=hdr).json()["investor_id"] == books["Investor A"]
    with _db().conn() as c:
        row = c.execute("SELECT code_hash, used_ms FROM fund_invites").fetchone()
        totp_stored = c.execute("SELECT totp_secret FROM fund_logins").fetchone()[0]
    assert code not in row[0] and row[1] is not None
    assert totp_stored.startswith(crypto_store.PREFIX) and secret not in totp_stored
    r = client.post("/api/investor/logout", headers=hdr)
    assert r.status_code == 200
    assert client.get("/api/investor/me", headers=hdr).status_code == 401


def test_invite_expires_after_72_hours_and_a_new_one_cancels_the_old(client, books, owner, monkeypatch):
    from app.fund import investors

    first = client.post(f"/api/fund/investors/{books['Investor B']}/invite", headers=owner).json()["code"]
    second = client.post(f"/api/fund/investors/{books['Investor B']}/invite", headers=owner).json()["code"]
    assert client.post("/api/investor/activate", json={"code": first, "username": "inv.b",
                                                       "password": INV_PW}).status_code == 400
    real = investors._now_ms
    monkeypatch.setattr(investors, "_now_ms", lambda: real() + investors.INVITE_TTL_MS + 1000)
    r = client.post("/api/investor/activate", json={"code": second, "username": "inv.b", "password": INV_PW})
    assert r.status_code == 400 and "not valid" in r.json()["detail"]
    monkeypatch.setattr(investors, "_now_ms", real)
    assert client.post("/api/investor/activate", json={"code": second, "username": "inv.b",
                                                       "password": "short"}).status_code == 400
    assert client.post("/api/investor/activate", json={"code": second, "username": "inv.b",
                                                       "password": INV_PW}).status_code == 200


def test_investor_login_locks_out(client, books, owner):
    _, secret = _activate(client, owner, books["Investor A"], "inv.a")
    for _ in range(5):
        r = client.post("/api/investor/login", json={"username": "inv.a", "password": "wrong-password-xx",
                                                     "totp": _code(secret)})
        assert r.status_code == 401
    r = client.post("/api/investor/login", json={"username": "inv.a", "password": INV_PW, "totp": _code(secret)})
    assert r.status_code == 429
    # The desk's own sign-in is not locked by an investor's mistakes.
    assert _login(client, {"password": OWNER_PIN}).status_code == 200


# ── isolation ────────────────────────────────────────────────────────────────
def test_investors_see_only_their_own_data(client, books, owner):
    from app.main import app
    from fastapi.routing import APIRoute

    fid = books["fund"]
    _, sa = _activate(client, owner, books["Investor A"], "inv.a")
    _, sb = _activate(client, owner, books["Investor B"], "inv.b")
    a, b = _investor_login(client, "inv.a", sa), _investor_login(client, "inv.b", sb)
    # A second fund that only B is in.
    f2 = client.post("/api/fund/funds", json={"name": "Beta Fund", "inception": _day(10)}, headers=owner).json()["fund"]
    client.post(f"/api/fund/investors/{books['Investor B']}/commitments",
                json={"fund_id": f2["id"], "amount": 1000, "date": _day(10)}, headers=owner)
    from app.fund import models

    models.add_update(_db(), "To Beta only", "x", f2["id"], None, "owner", status="published")
    models.add_update(_db(), "To everyone", "y", None, None, "owner", status="published")
    models.add_update(_db(), "Draft to everyone", "z", None, None, "owner")

    acc_a = client.get("/api/investor/accounts", headers=a).json()["accounts"]
    assert [x["fund_id"] for x in acc_a] == [fid] and acc_a[0]["contributed"] == 300_000.0
    assert sorted(x["fund_id"] for x in client.get("/api/investor/accounts", headers=b).json()["accounts"]) == \
        sorted([fid, f2["id"]])
    assert client.get(f"/api/investor/nav?fund_id={f2['id']}", headers=a).status_code == 404
    nav = client.get(f"/api/investor/nav?fund_id={fid}", headers=a).json()["rows"]
    assert nav and "nav" not in nav[-1] and nav[0]["contributions"] == 300_000.0
    txs = client.get("/api/investor/transactions", headers=a).json()["transactions"]
    assert txs and all(t["amount"] in (300_000.0,) for t in txs)
    titles = [u["title"] for u in client.get("/api/investor/updates", headers=a).json()["updates"]]
    assert "To everyone" in titles and "To Beta only" not in titles and "Draft to everyone" not in titles
    periods = client.get("/api/investor/statements", headers=a).json()["statements"]
    r = client.get(periods[0]["url"], headers=a)
    assert r.status_code == 200 and r.content.startswith(b"%PDF") and b"Investor A" in r.content
    assert b"Investor B" not in r.content
    assert client.get("/api/investor/statements/1999-01.pdf", headers=a).status_code == 404
    # A's token, anywhere else: refused. B's data never reachable from A's session.
    for path in ("/api/fund/overview", f"/api/fund/investors/{books['Investor B']}", "/api/algos",
                 "/api/desk/metrics", "/api/control/holidays", "/api/auth/me", "/api/operators", "/api/events"):
        r = client.get(path, headers=a)
        assert r.status_code == 401, (path, r.status_code)
    # Every route outside /api/investor refuses the investor token unless it is open to anyone.
    for route in app.routes:
        if not isinstance(route, APIRoute) or route.path.startswith("/api/investor"):
            continue
        url = route.path
        for p in route.param_convertors:
            url = url.replace("{" + p + "}", "1")
        for method in route.methods - {"HEAD", "OPTIONS"}:
            anon = client.request(method, url, json={})
            if 200 <= anon.status_code < 300:
                continue
            r = client.request(method, url, json={}, headers=a)
            assert not 200 <= r.status_code < 300, (method, url, r.status_code)
    # The desk's tokens do not open the investor routes either.
    assert client.get("/api/investor/me", headers=owner).status_code == 401


def test_the_relay_lock_covers_the_investor_routes(client, books):
    r = client.post("/api/investor/login", json={"username": "x", "password": "y", "totp": "123456"},
                    headers={"X-Meridian-Relay": "v1.0.bad"})
    assert r.status_code == 403
    assert client.get("/api/investor/me", headers={"X-Meridian-Relay": "nope"}).status_code == 403


# ── money goes out once ──────────────────────────────────────────────────────
@pytest.fixture
def pool(client, owner):
    """A fund with two investors, 100,000 each, put in ten days ago."""
    fund = client.post("/api/fund/funds", json={"name": "Pool", "inception": _day(20), "is_test": True}, headers=owner).json()["fund"]["id"]
    who = {n: client.post("/api/fund/investors", json={"name": n, "is_test": True}, headers=owner).json()["investor"]["id"]
           for n in ("A", "B")}

    def book(name: str | None, kind: str, amount: float, day: str):
        return client.post("/api/fund/transactions", headers=owner, json={
            "fund_id": fund, "investor_id": who.get(name), "type": kind, "amount": amount, "date": day})
    deposits = {n: book(n, "contribution", 100_000, _day(10)).json()["transaction"]["id"] for n in who}

    def problems() -> list[str]:
        return client.get(f"/api/fund/funds/{fund}/nav", headers=owner).json()["problems"]
    return {"id": fund, "who": who, "book": book, "deposits": deposits, "problems": problems}


def test_the_same_money_is_not_paid_out_twice_on_one_day(pool):
    assert pool["book"]("A", "redemption", 90_000, _day(0)).status_code == 200
    r = pool["book"]("A", "redemption", 90_000, _day(0))
    assert r.status_code == 400 and "pays out more than there is" in r.json()["detail"]
    assert pool["book"]("A", "distribution", 90_000, _day(0)).status_code == 400
    assert pool["book"]("A", "redemption", 5_000, _day(0)).status_code == 200        # what is left may go
    assert pool["book"]("B", "redemption", 90_000, _day(0)).status_code == 200       # and nobody else is held up
    assert pool["problems"]() == []


def test_a_payout_dated_before_another_counts_the_later_one(pool):
    assert pool["book"]("A", "redemption", 90_000, _day(1)).status_code == 200
    r = pool["book"]("A", "redemption", 90_000, _day(5))
    assert r.status_code == 400 and _day(1) in r.json()["detail"]
    assert pool["problems"]() == []


def test_the_managers_fees_are_paid_out_once(client, pool, owner):
    balance = client.get(f"/api/fund/funds/{pool['id']}/nav", headers=owner).json()["rows"][-2]["manager_balance"]
    assert balance > 1
    assert pool["book"](None, "fee_payment", balance, _day(0)).status_code == 200
    r = pool["book"](None, "fee_payment", balance, _day(0))
    assert r.status_code == 400 and "fee payment" in r.json()["detail"]
    assert pool["problems"]() == []


def test_a_contribution_stays_while_money_paid_out_of_it_is_booked(client, pool, owner):
    out = pool["book"]("A", "redemption", 90_000, _day(2)).json()["transaction"]["id"]
    url = f"/api/fund/transactions/{pool['deposits']['A']}"
    r = client.request("DELETE", url, json={"reason": "typed twice"}, headers=owner)
    assert r.status_code == 400 and "Void that payout first" in r.json()["detail"]
    assert client.request("DELETE", f"/api/fund/transactions/{out}", json={"reason": "typed twice"}, headers=owner).status_code == 200
    assert client.request("DELETE", url, json={"reason": "typed twice"}, headers=owner).status_code == 200


def test_an_old_problem_in_the_books_holds_nothing_else_up(client, pool, owner):
    """Entered before this was checked: it is shown, and the entry that puts it right goes in."""
    from decimal import Decimal

    from app.fund import models

    for _ in range(2):
        models.insert_transaction(_db(), pool["id"], pool["who"]["A"], "redemption", Decimal(90_000), _day(3), "", None, "test")
    assert len(pool["problems"]()) == 1
    assert pool["book"]("B", "redemption", 1_000, _day(0)).status_code == 200
    assert pool["book"]("A", "contribution", 100_000, _day(4)).status_code == 200
    assert pool["problems"]() == []


def test_test_data_does_not_become_an_active_investor_without_kyc(client, owner):
    made = client.post("/api/fund/investors", json={"name": "Shortcut", "is_test": True, "status": "active"}, headers=owner).json()
    url = f"/api/fund/investors/{made['investor']['id']}"
    for change in ({"is_test": False}, {"is_test": False, "status": "active"}):
        r = client.patch(url, json=change, headers=owner)
        assert r.status_code == 400 and "KYC" in r.json()["detail"]
    r = client.patch(url, json={"is_test": False, "status": "onboarding"}, headers=owner)
    assert r.status_code == 200 and r.json()["investor"]["is_test"] is False
    assert client.patch(url, json={"status": "active"}, headers=owner).status_code == 400


def test_voided_commitments_do_not_hold_an_investor_to_test_data(client, pool, owner):
    iid = client.post("/api/fund/investors", json={"name": "C", "is_test": True}, headers=owner).json()["investor"]["id"]
    com = client.post(f"/api/fund/investors/{iid}/commitments", json={"fund_id": pool["id"], "amount": 10}, headers=owner).json()
    url = f"/api/fund/investors/{iid}"
    assert client.patch(url, json={"is_test": False}, headers=owner).status_code == 400
    client.request("DELETE", f"/api/fund/commitments/{com['commitment']['id']}", json={"reason": "typed twice"}, headers=owner)
    assert client.patch(url, json={"is_test": False}, headers=owner).status_code == 200


# ── alerts about partners ────────────────────────────────────────────────────
def test_a_slow_alert_channel_holds_up_neither_the_partner_nor_the_desk(client, books, owner, monkeypatch):
    """Sent on the request's own thread, it stopped the whole API for as long as the channel took to answer."""
    import threading

    from app import notify

    go, sent = threading.Event(), []

    def slow(title, *_a, **_k):
        go.wait(20)
        sent.append(title)
    _name, secret = _activate(client, owner, books["Investor A"], "inv.a")
    monkeypatch.setattr(notify, "send", slow)
    before = time.monotonic()
    body = {"username": "inv.a", "password": INV_PW}
    for _ in range(3):
        assert client.post("/api/investor/reset-request", json=body).json() == {"ok": True}
    assert client.get("/health").status_code == 200
    assert time.monotonic() - before < 10 and sent == []
    go.set()
    for t in threading.enumerate():
        if t.name == "investor-alert":
            t.join(5)
    assert sent == ["Partner asks for an authenticator reset"]            # one request, one alert, however often it is asked
