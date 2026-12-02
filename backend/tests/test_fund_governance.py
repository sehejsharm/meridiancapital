"""Phase 6 of the control center: the whole partner flow end to end, management roles, the KYC
gate and its two-person override, the lifecycle, letters with compliance approval, soft delete /
test records / purge, commitments, partner self-service security and the session policy.

All names, amounts and codes are made up for the test.
"""

# ruff: noqa: F811 - pytest fixtures imported from test_fund_api are redefined as test parameters
from __future__ import annotations

import re
import time
import zlib

import pytest

from tests.test_fund_api import (  # noqa: F401 - fixtures
    INV_PW,
    KYC_DONE,
    _activate,
    _bearer,
    _clean,
    _code,
    _day,
    _db,
    _investor_login,
    _login,
    books,
    client,
    operator,
    owner,
)


def _staff(client, owner, name: str, role: str | None) -> dict:
    r = client.post("/api/operators", json={"name": name, "password": f"{name}-password-1"}, headers=owner)
    assert r.status_code == 200, r.text
    if role:
        r = client.post(f"/api/fund/roles/{name}", json={"role": role}, headers=owner)
        assert r.status_code == 200, r.text
    return _bearer(_login(client, {"operator": name, "password": f"{name}-password-1"},
                          device=f"dev-{name}-" + "x" * 40))


def _pdf_text(pdf: bytes) -> str:
    """The text drawn in a PDF from app/pdf.py (streams may be deflated)."""
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
        out += [t.decode("latin-1") for t in re.findall(rb"\((.*?)(?<!\\)\)\s*Tj", data, re.S)]
    return " ".join(out).replace("\\(", "(").replace("\\)", ")")


def _audit_actions(prefix: str = "fund") -> list[dict]:
    from app import audit

    return audit.query(_db(), limit=1000, action=prefix)["rows"]


# ── 0. the whole flow ────────────────────────────────────────────────────────
def test_end_to_end_partner_flow(client, owner):
    db = _db()
    db.upsert_algo("flowalgo", "Flow Algo")
    compliance = _staff(client, owner, "compl", "compliance")

    # Create a fund and link an algorithm to it.
    f = client.post("/api/fund/funds", json={"name": "Flow Fund", "inception": _day(20)}, headers=owner).json()["fund"]
    r = client.post(f"/api/fund/funds/{f['id']}/algos", json={"algo_id": "flowalgo"}, headers=owner)
    assert r.status_code == 200 and [a["algo_id"] for a in r.json()["fund"]["algos"]] == ["flowalgo"]
    eq = 1_000_000.0
    for n in range(20, 0, -1):
        eq *= 1.001
        db.add_equity_sample(_day(n), round(eq, 2), 0.0, eq, 0.0, algo_id="flowalgo")

    # Add an investor (prospect) and a commitment; a zero commitment is a visible error.
    inv = client.post("/api/fund/investors", json={"name": "Flow Partner"}, headers=owner).json()["investor"]
    assert inv["status"] == "prospect" and inv["kyc"]["clear"] is False
    r = client.post(f"/api/fund/investors/{inv['id']}/commitments", json={"fund_id": f["id"], "amount": 0},
                    headers=owner)
    assert r.status_code == 400 and r.json()["detail"] == \
        "A commitment must be more than zero; to reduce one, amend or void it"
    r = client.post(f"/api/fund/investors/{inv['id']}/commitments",
                    json={"fund_id": f["id"], "amount": 500_000, "date": _day(20)}, headers=owner)
    assert r.status_code == 200, r.text

    # Invite → onboarding (lifecycle); activate with a TOTP from the provisioning URI.
    _code_, secret = _activate(client, owner, inv["id"], "flow.partner")
    assert re.fullmatch(r"MC-[A-HJKMNP-Z2-9]{4}(-[A-HJKMNP-Z2-9]{4}){3}", _code_)
    detail = client.get(f"/api/fund/investors/{inv['id']}", headers=owner).json()
    assert detail["investor"]["status"] == "onboarding" and detail["portal"]["active"]
    a = _investor_login(client, "flow.partner", secret)
    me = client.get("/api/investor/me", headers=a).json()
    assert me["onboarding_total"] == 14 and me["onboarding_done"] == 0 and me["onboarding_complete"] is False
    assert all(i["plain"] for i in me["onboarding"])

    # The KYC gate: no first contribution and no Active until every item is done.
    flow = {"investor_id": inv["id"], "fund_id": f["id"], "date": _day(20)}
    assert client.post("/api/fund/transactions", json={**flow, "type": "call", "amount": 300_000},
                       headers=owner).status_code == 200
    r = client.post("/api/fund/transactions", json={**flow, "type": "contribution", "amount": 300_000}, headers=owner)
    assert r.status_code == 400 and "KYC" in r.json()["detail"]
    r = client.patch(f"/api/fund/investors/{inv['id']}", json={"status": "active"}, headers=owner)
    assert r.status_code == 400 and "KYC" in r.json()["detail"]
    r = client.patch(f"/api/fund/investors/{inv['id']}", json={"onboarding": KYC_DONE}, headers=compliance)
    assert r.status_code == 200 and r.json()["investor"]["kyc"]["complete"]
    me = client.get("/api/investor/me", headers=a).json()
    assert me["onboarding_done"] == 14 and me["onboarding_complete"] is True
    r = client.post("/api/fund/transactions", json={**flow, "type": "contribution", "amount": 300_000}, headers=owner)
    assert r.status_code == 200, r.text
    assert client.get(f"/api/fund/investors/{inv['id']}", headers=owner).json()["investor"]["status"] == "active"

    # A letter: draft → approval by someone other than its author → published to this investor only.
    lt = client.post("/api/fund/updates", json={"title": "Welcome", "body": "Dear partner", "investor_id": inv["id"]},
                     headers=owner).json()["update"]
    assert lt["status"] == "draft"
    assert client.get("/api/investor/updates", headers=a).json()["updates"] == []
    assert client.post(f"/api/fund/updates/{lt['id']}/submit", headers=owner).status_code == 200
    r = client.post(f"/api/fund/updates/{lt['id']}/approve", headers=owner)
    assert r.status_code == 400 and "other than" in r.json()["detail"]
    r = client.post(f"/api/fund/updates/{lt['id']}/approve", headers=compliance)
    assert r.status_code == 200 and r.json()["update"]["status"] == "published"
    ups = client.get("/api/investor/updates", headers=a).json()["updates"]
    assert [u["title"] for u in ups] == ["Welcome"] and ups[0]["personal"] is True

    # Distribution, crystallisation, fee payment.
    assert client.post("/api/fund/transactions", json={**flow, "type": "distribution", "amount": 1_000,
                                                       "date": _day(5)}, headers=owner).status_code == 200
    r = client.post(f"/api/fund/funds/{f['id']}/crystallize", json={"period_end": _day(3)}, headers=owner)
    assert r.status_code == 200, r.text
    fees = client.get(f"/api/fund/fees?fund_id={f['id']}", headers=owner).json()["funds"][0]
    if fees["manager_balance"] > 1:
        r = client.post("/api/fund/transactions", json={"fund_id": f["id"], "type": "fee_payment", "amount": 1,
                                                        "date": _day(1)}, headers=owner)
        assert r.status_code == 200, r.text

    # The statement PDF names the partner and reconciles to the account.
    period = client.get("/api/investor/statements", headers=a).json()["statements"][-1]["period"]
    pdf = client.get(f"/api/investor/statements/{period}.pdf", headers=a)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    text = _pdf_text(pdf.content)
    for words in ("Capital account statement", "Flow Partner", "FLOW FUND", "Opening value", "Contributions",
                  "Closing value", "High-water mark"):
        assert words in text, words

    # Full redemption → redeemed.
    probe = client.post("/api/fund/transactions", json={**flow, "type": "redemption", "amount": 10**9,
                                                        "date": _day(0)}, headers=owner)
    assert probe.status_code == 400
    avail = re.search(r"\(([\d,]+\.\d\d)\)", probe.json()["detail"]).group(1).replace(",", "")
    r = client.post("/api/fund/transactions", json={**flow, "type": "redemption", "amount": avail, "date": _day(0)},
                    headers=owner)
    assert r.status_code == 200, r.text
    after = client.get("/api/investor/accounts", headers=a).json()["accounts"][0]
    assert after["capital"] == 0, after
    assert client.get(f"/api/fund/investors/{inv['id']}", headers=owner).json()["investor"]["status"] == "redeemed"
    moves = [x["detail"] for x in _audit_actions("fund.investor.lifecycle")]
    assert any("prospect -> onboarding (invite)" in d for d in moves)
    assert any("onboarding -> active (contribution)" in d for d in moves)
    assert any("active -> redeemed (redemption)" in d for d in moves)

    # Statements roster: the redeemed partner is still listed.
    roster = client.get(f"/api/fund/statements?period={period}", headers=owner).json()
    assert inv["id"] in [x["investor_id"] for x in roster["included"]]


# ── 2. the KYC override takes two different accounts ─────────────────────────
def test_kyc_override_needs_a_second_approver(client, books, owner):
    admin = _staff(client, owner, "admin1", "fund_admin")
    fid = books["fund"]
    new = client.post("/api/fund/investors", json={"name": "Late Docs"}, headers=owner).json()["investor"]
    client.post(f"/api/fund/investors/{new['id']}/commitments", json={"fund_id": fid, "amount": 1000}, headers=owner)
    body = {"investor_id": new["id"], "fund_id": fid, "type": "contribution", "amount": 1000}
    assert client.post("/api/fund/transactions", json=body, headers=owner).status_code == 400
    r = client.post(f"/api/fund/investors/{new['id']}/kyc-override", json={"reason": "short"}, headers=owner)
    assert r.status_code == 400
    o = client.post(f"/api/fund/investors/{new['id']}/kyc-override",
                    json={"reason": "Address proof courier delayed; PAN verified"}, headers=owner).json()["override"]
    r = client.post(f"/api/fund/investors/{new['id']}/kyc-override/{o['id']}/approve", headers=owner)
    assert r.status_code == 400 and "different account" in r.json()["detail"]
    assert client.post("/api/fund/transactions", json=body, headers=owner).status_code == 400
    r = client.post(f"/api/fund/investors/{new['id']}/kyc-override/{o['id']}/approve", headers=admin)
    assert r.status_code == 200 and r.json()["override"]["approved_by"] == "admin1"
    assert client.post("/api/fund/transactions", json=body, headers=owner).status_code == 200
    rows = [x for x in _audit_actions("fund.kyc") if f"investor {new['id']}" in x["detail"]]
    assert {x["action"] for x in rows} == {"fund.kyc.override_requested", "fund.kyc.override_approved"}
    approved = next(x for x in rows if x["action"] == "fund.kyc.override_approved")
    assert approved["actor"] == "admin1" and "asked by" in approved["detail"]


# ── 12. management roles, enforced on the server ─────────────────────────────
def test_every_role_is_enforced_server_side(client, books, owner):
    fid, a = books["fund"], books["Investor A"]
    hdr = {r: _staff(client, owner, f"r{r[:5]}", r) for r in ("fund_admin", "compliance", "read_only", "auditor",
                                                                 "none")}
    hdr["owner"] = owner
    reads = ["/api/fund/overview", "/api/fund/funds", f"/api/fund/investors/{a}", "/api/fund/transactions",
             "/api/fund/updates", "/api/fund/analytics?scope=firm"]
    for role, h in hdr.items():
        for url in reads:
            assert client.get(url, headers=h).status_code == (403 if role == "none" else 200), (role, url)
        contact = client.get(f"/api/fund/investors/{a}", headers=h)
        if role in ("owner", "fund_admin", "compliance"):
            assert contact.json()["investor"]["contact"] is not None, role
        elif role != "none":
            assert contact.json()["investor"]["contact"] is None, role
    cases = [  # what each role may write
        ("post", "/api/fund/transactions", {"investor_id": a, "fund_id": fid, "type": "call", "amount": 1},
         {"owner", "fund_admin"}),
        ("patch", f"/api/fund/investors/{a}", {"onboarding": {"pan": {"status": "done"}}},
         {"owner", "fund_admin", "compliance"}),
        ("patch", f"/api/fund/investors/{a}", {"name": "Renamed"}, {"owner", "fund_admin"}),
        ("post", "/api/fund/updates", {"title": "t", "body": "b"}, {"owner", "fund_admin", "compliance"}),
        ("get", "/api/fund/audit", None, {"owner", "compliance", "auditor"}),
        ("get", "/api/fund/roles", None, {"owner"}),
        ("post", "/api/fund/roles/rread_", {"role": "auditor"}, {"owner"}),
    ]
    for method, url, body, allowed in cases:
        for role, h in hdr.items():
            r = client.request(method.upper(), url, json=body, headers=h)
            assert (r.status_code == 200) == (role in allowed), (role, method, url, r.status_code, r.text)
            if role not in allowed:
                assert r.status_code == 403
    # An investor never holds a role.
    r = client.post("/api/fund/roles/inv.a", json={"role": "owner"}, headers=owner)
    assert r.status_code == 404


def test_partner_session_cannot_reach_management(client, books, owner):
    _, secret = _activate(client, owner, books["Investor A"], "inv.a")
    a = _investor_login(client, "inv.a", secret)
    for url in ("/api/fund/overview", "/api/fund/roles", "/api/fund/audit", "/api/status", "/api/operators"):
        assert client.get(url, headers=a).status_code == 401, url


# ── 6. soft delete, test records, purge ──────────────────────────────────────
def _totals(client, owner) -> dict:
    o = client.get("/api/fund/overview", headers=owner).json()["firm"]
    return {k: o[k] for k in ("aum", "investor_capital", "committed", "called", "contributed", "investors")}


def test_test_records_never_touch_totals_and_deleted_ones_disappear(client, books, owner):
    before = _totals(client, owner)
    an_before = client.get("/api/fund/analytics?scope=firm", headers=owner).json()["metrics"]["pnl"]
    tf = client.post("/api/fund/funds", json={"name": "Sandbox", "inception": _day(10), "is_test": True},
                     headers=owner).json()["fund"]
    ti = client.post("/api/fund/investors", json={"name": "Tester", "is_test": True}, headers=owner).json()["investor"]
    assert tf["is_test"] and ti["is_test"]
    # Test and real books never mix.
    r = client.post(f"/api/fund/investors/{ti['id']}/commitments", json={"fund_id": books["fund"], "amount": 10},
                    headers=owner)
    assert r.status_code == 400
    client.post(f"/api/fund/investors/{ti['id']}/commitments", json={"fund_id": tf["id"], "amount": 5000}, headers=owner)
    assert client.post("/api/fund/transactions", json={"investor_id": ti["id"], "fund_id": tf["id"],
                                                       "type": "contribution", "amount": 5000, "date": _day(5)},
                       headers=owner).status_code == 200
    assert _totals(client, owner) == before
    assert client.get("/api/fund/analytics?scope=firm", headers=owner).json()["metrics"]["pnl"] == an_before
    roster = client.get(f"/api/fund/statements?period={_day(0)[:7]}", headers=owner).json()
    assert ti["id"] not in [x["investor_id"] for x in roster["included"]]
    assert {"investor_id": ti["id"], "reason": "test record"}.items() <= next(
        x for x in roster["excluded"] if x["investor_id"] == ti["id"]).items()
    # A test investor with a portal login: deleted → 401, purged → gone everywhere.
    _, secret = _activate(client, owner, ti["id"], "tester.one")
    t = _investor_login(client, "tester.one", secret)
    assert client.get("/api/investor/me", headers=t).status_code == 200
    r = client.request("DELETE", f"/api/fund/investors/{ti['id']}", json={"reason": "made for a demo"}, headers=owner)
    assert r.status_code == 200, r.text
    assert client.get("/api/investor/me", headers=t).status_code == 401
    assert ti["id"] not in [i["id"] for i in client.get("/api/fund/investors", headers=owner).json()["investors"]]
    assert client.get(f"/api/fund/investors/{ti['id']}", headers=owner).status_code == 404
    r = client.post("/api/investor/login", json={"username": "tester.one", "password": INV_PW,
                                                 "totp": _code(secret, 1)})
    assert r.status_code == 401
    assert _totals(client, owner) == before
    r = client.request("DELETE", f"/api/fund/investors/{ti['id']}/purge", headers=owner)
    assert r.status_code == 200 and r.json()["removed"]["fund_logins"] == 1
    assert client.request("DELETE", f"/api/fund/funds/{tf['id']}/purge", headers=owner).status_code == 200
    assert tf["id"] not in [f["id"] for f in client.get("/api/fund/funds?include_deleted=1", headers=owner)
                            .json()["funds"]]
    assert _totals(client, owner) == before
    acts = {x["action"]: x for x in _audit_actions()}
    assert acts["fund.investor.delete"]["actor"] and acts["fund.investor.purge"]["ts"]


def test_real_money_records_cannot_be_purged_or_deleted_live(client, books, owner):
    a, fid = books["Investor A"], books["fund"]
    r = client.request("DELETE", f"/api/fund/investors/{a}/purge", headers=owner)
    assert r.status_code == 400 and "money has moved" in r.json()["detail"]
    r = client.request("DELETE", f"/api/fund/investors/{a}", json={"reason": "duplicate"}, headers=owner)
    assert r.status_code == 400 and "void" in r.json()["detail"]
    admin = _staff(client, owner, "admin2", "fund_admin")
    # Hard purge is the owner's alone.
    empty = client.post("/api/fund/investors", json={"name": "Never funded"}, headers=owner).json()["investor"]
    assert client.request("DELETE", f"/api/fund/investors/{empty['id']}/purge", headers=admin).status_code == 403
    assert client.request("DELETE", f"/api/fund/investors/{empty['id']}/purge", headers=owner).status_code == 200
    assert client.get(f"/api/fund/funds/{fid}", headers=owner).status_code == 200


def test_voided_transactions_stay_visible_but_never_count(client, books, owner):
    a, fid = books["Investor A"], books["fund"]
    before = _totals(client, owner)
    t = client.post("/api/fund/transactions", json={"investor_id": a, "fund_id": fid, "type": "contribution",
                                                    "amount": 1234, "date": _day(2)}, headers=owner).json()["transaction"]
    assert _totals(client, owner)["contributed"] == before["contributed"] + 1234
    r = client.request("DELETE", f"/api/fund/transactions/{t['id']}", json={"reason": "booked twice"}, headers=owner)
    assert r.status_code == 200
    assert _totals(client, owner) == before
    rows = client.get(f"/api/fund/transactions?investor_id={a}&include_voided=1", headers=owner).json()["transactions"]
    v = next(x for x in rows if x["id"] == t["id"])
    assert v["voided"] and v["void_reason"] == "booked twice" and v["voided_by"]
    # Then soft-deleted: hidden everywhere, kept in the audit trail.
    r = client.request("DELETE", f"/api/fund/transactions/{t['id']}/record", json={"reason": "clean-up"},
                       headers=owner)
    assert r.status_code == 200
    rows = client.get(f"/api/fund/transactions?investor_id={a}&include_voided=1", headers=owner).json()["transactions"]
    assert t["id"] not in [x["id"] for x in rows]
    assert {"fund.tx.void", "fund.tx.delete"} <= {x["action"] for x in _audit_actions()}


def test_commitments_amend_and_void_and_closing_a_fund(client, books, owner):
    a, fid = books["Investor A"], books["fund"]
    c = client.post(f"/api/fund/investors/{a}/commitments", json={"fund_id": fid, "amount": 1000}, headers=owner)
    cid = c.json()["commitment"]["id"]
    committed = _totals(client, owner)["committed"]
    r = client.patch(f"/api/fund/commitments/{cid}", json={"amount": 0}, headers=owner)
    assert r.status_code == 400 and "more than zero" in r.json()["detail"]
    assert client.patch(f"/api/fund/commitments/{cid}", json={"amount": 2500}, headers=owner).status_code == 200
    assert _totals(client, owner)["committed"] == committed + 1500
    assert client.request("DELETE", f"/api/fund/commitments/{cid}", json={"reason": "withdrawn"},
                          headers=owner).status_code == 200
    assert _totals(client, owner)["committed"] == committed - 1000
    listed = client.get(f"/api/fund/investors/{a}", headers=owner).json()["commitments"]
    assert next(x for x in listed if x["id"] == cid)["voided"]
    # Closing with uncalled commitments needs an override reason.
    r = client.patch(f"/api/fund/funds/{fid}", json={"status": "closed"}, headers=owner)
    assert r.status_code == 400 and "uncalled" in r.json()["detail"]
    r = client.patch(f"/api/fund/funds/{fid}", json={"status": "closed",
                                                     "close_override_reason": "Investors released from calls"},
                     headers=owner)
    assert r.status_code == 200 and r.json()["fund"]["close_reason"] == "Investors released from calls"
    assert any("closed with override" in x["detail"] for x in _audit_actions("fund.fund.update"))


def test_letters_unpublish_edit_and_delete(client, books, owner):
    comp = _staff(client, owner, "compl2", "compliance")
    lt = client.post("/api/fund/updates", json={"title": "Q", "body": "B", "fund_id": books["fund"]},
                     headers=owner).json()["update"]
    r = client.post("/api/fund/updates", json={"title": "x", "body": "y", "fund_id": books["fund"],
                                               "investor_id": books["Investor A"]}, headers=owner)
    assert r.status_code == 400
    client.post(f"/api/fund/updates/{lt['id']}/submit", headers=owner)
    client.post(f"/api/fund/updates/{lt['id']}/approve", headers=comp)
    assert client.patch(f"/api/fund/updates/{lt['id']}", json={"title": "Q2"}, headers=owner).status_code == 400
    assert client.request("DELETE", f"/api/fund/updates/{lt['id']}", json={"reason": "wrong"},
                          headers=owner).status_code == 400
    assert client.post(f"/api/fund/updates/{lt['id']}/unpublish", headers=owner).json()["update"]["status"] == \
        "unpublished"
    r = client.patch(f"/api/fund/updates/{lt['id']}", json={"title": "Q2"}, headers=comp)
    assert r.json()["update"]["status"] == "draft"
    client.post(f"/api/fund/updates/{lt['id']}/submit", headers=comp)
    # The last editor cannot approve their own edit.
    assert client.post(f"/api/fund/updates/{lt['id']}/approve", headers=comp).status_code == 400
    assert client.request("DELETE", f"/api/fund/updates/{lt['id']}", json={"reason": "superseded"},
                          headers=owner).status_code == 400   # waiting for approval: withdraw first
    client.post(f"/api/fund/updates/{lt['id']}/unpublish", headers=owner)
    assert client.request("DELETE", f"/api/fund/updates/{lt['id']}", json={"reason": "superseded"},
                          headers=owner).status_code == 200
    assert lt["id"] not in [u["id"] for u in client.get("/api/fund/updates", headers=owner).json()["updates"]]


# ── 9. invites ───────────────────────────────────────────────────────────────
def test_invite_alphabet_reuse_and_expiry(client, books, owner):
    from app.fund import investors

    for _ in range(50):
        code = investors.new_code()
        assert not set(code.replace("MC-", "").replace("-", "")) & set("0O1IL"), code
    code, secret = _activate(client, owner, books["Investor B"], "inv.b")
    assert client.post("/api/investor/activate", json={"code": code, "username": "inv.bb",
                                                       "password": INV_PW}).status_code == 400
    r = client.post(f"/api/fund/investors/{books['Investor A']}/invite", headers=owner).json()
    with _db().conn() as c:
        c.execute("UPDATE fund_invites SET expires_ms = ? WHERE investor_id = ? AND used_ms IS NULL",
                  (int(time.time() * 1000) - 1, books["Investor A"]))
    assert client.post("/api/investor/activate", json={"code": r["code"], "username": "inv.a",
                                                       "password": INV_PW}).status_code == 400


# ── 10. partner self-service security ────────────────────────────────────────
def test_partner_security_password_recovery_history_and_reset(client, books, owner, monkeypatch):
    from app.fund import investors

    sent = []
    monkeypatch.setattr(investors, "alert_owner", lambda t, x: sent.append((t, x)))
    iid = books["Investor A"]
    _, secret = _activate(client, owner, iid, "inv.a")
    a = _investor_login(client, "inv.a", secret)
    # Recovery codes: shown once, hashed, each works once in place of the authenticator.
    r = client.post("/api/investor/recovery-codes", json={"password": INV_PW, "totp": _code(secret, 1)}, headers=a)
    codes = r.json()["codes"]
    assert len(codes) == 10 and all(re.fullmatch(r"[A-HJKMNP-Z2-9]{4}-[A-HJKMNP-Z2-9]{4}", c) for c in codes)
    with _db().conn() as c:
        stored = [x[0] for x in c.execute("SELECT code_hash FROM fund_recovery_codes WHERE investor_id = ?", (iid,))]
    assert codes[0] not in " ".join(stored)
    r = client.post("/api/investor/login", json={"username": "inv.a", "password": INV_PW, "totp": codes[0]},
                    headers={"User-Agent": "Mozilla/5.0 (iPhone) Safari"})
    assert r.status_code == 200
    assert client.post("/api/investor/login", json={"username": "inv.a", "password": INV_PW,
                                                    "totp": codes[0]}).status_code == 401
    sec = client.get("/api/investor/security", headers=_bearer(r)).json()
    assert sec["recovery_codes_left"] == 9
    ok_events = [h for h in sec["history"] if h["ok"]]
    assert ok_events[0]["kind"] == "recovery_code" and ok_events[0]["device"] == "Safari on iPhone"
    assert not sec["history"][0]["ok"]
    assert any(h["kind"] == "recovery_code" for h in sec["alerts"])
    assert any("recovery code" in t for t, _ in sent)
    # Password change: needs the current password and a fresh code; signs out everywhere.
    a = _bearer(r)
    bad = client.post("/api/investor/password", json={"current": "wrong-password-xx", "new": "a-new-password-12",
                                                      "totp": _code(secret, 1)}, headers=a)
    assert bad.status_code == 400
    # The authenticator moves on 30 seconds (each code is accepted once).
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30)
    r = client.post("/api/investor/password", json={"current": INV_PW, "new": "a-new-password-12",
                                                    "totp": _code(secret, 1)}, headers=a)
    assert r.status_code == 200 and r.json()["signed_out"]
    assert client.get("/api/investor/me", headers=a).status_code == 401
    # Authenticator reset: asked for from the sign-in page, approved by the owner (a one-time code).
    assert client.post("/api/investor/reset-request", json={"username": "inv.a", "password": "nope-nope-nope"}) \
        .json() == {"ok": True}
    assert investors.security_requests(_db(), iid) == []
    client.post("/api/investor/reset-request", json={"username": "inv.a", "password": "a-new-password-12"})
    reqs = client.get("/api/fund/security-requests", headers=owner).json()["requests"]
    assert reqs[0]["investor_id"] == iid and reqs[0]["status"] == "pending"
    reader = _staff(client, owner, "reader", None)
    assert client.post(f"/api/fund/security-requests/{reqs[0]['id']}", json={"approve": True},
                       headers=reader).status_code == 403
    r = client.post(f"/api/fund/security-requests/{reqs[0]['id']}", json={"approve": True}, headers=owner)
    assert r.status_code == 200 and r.json()["code"].startswith("MC-")
    assert any("authenticator reset" in t for t, _ in sent)


def test_login_lockout_is_per_portal(client, books, owner):
    _, secret = _activate(client, owner, books["Investor A"], "inv.a")
    for _ in range(5):
        client.post("/api/investor/login", json={"username": "inv.a", "password": "wrong-password-1", "totp": "000000"})
    r = client.post("/api/investor/login", json={"username": "inv.a", "password": INV_PW, "totp": _code(secret)})
    assert r.status_code == 429
    assert _login(client, {"password": "owner-fund-pin-5151"}).status_code == 200


# ── 4. one session policy for both portals ───────────────────────────────────
def test_partner_sessions_are_capped_idle_limited_and_renew_within_the_cap(client, books, owner, monkeypatch):
    from app import security
    from app.fund import investors

    _, secret = _activate(client, owner, books["Investor A"], "inv.a")
    a = _investor_login(client, "inv.a", secret)
    r = client.post("/api/investor/renew", headers=a)
    assert r.status_code == 200 and 0 < r.json()["expires_in"] <= investors.SESSION_TTL_SEC
    row = investors.login_row(_db(), "inv.a")
    # Signed in 29 minutes ago: a renewal lasts only the minute left in the cap.
    tok, ttl = investors.session_token(row, auth_time=int(time.time()) - 29 * 60)
    assert ttl <= 60
    old = {"Authorization": f"Bearer {tok}"}
    assert client.get("/api/investor/me", headers=old).status_code == 200
    # Past 30 minutes from the password: refused whatever the token says.
    tok, _ = investors.session_token(row, auth_time=int(time.time()) - 31 * 60)
    assert client.get("/api/investor/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    # Idle more than 5 minutes: over.
    real = time.time
    monkeypatch.setattr(security.time, "time", lambda: real() + 6 * 60)
    assert client.get("/api/investor/me", headers=old).status_code == 401


@pytest.mark.parametrize("value,ok", [(0, False), ("0.00", False), (1, True)])
def test_zero_commitment_is_a_visible_error(client, books, owner, value, ok):
    r = client.post(f"/api/fund/investors/{books['Investor B']}/commitments",
                    json={"fund_id": books["fund"], "amount": value}, headers=owner)
    assert (r.status_code == 200) == ok
    if not ok:
        assert r.json()["detail"].startswith("A commitment must be more than zero")
