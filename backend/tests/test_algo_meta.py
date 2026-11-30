"""Algorithm display names, Angel account labels, the change summary on an update,
and the audit log's filters and algorithm ids."""

from __future__ import annotations

import pytest

from app import algo_meta
from tests.test_operators import OWNER_PIN, _bearer, _login, client  # noqa: F401

# Fake credentials, shaped like the real ones, so a leak would be visible.
FAKE_KEY = "Zx9QwErTy7"
FAKE_CLIENT = "A1234567"
FAKE_PIN = "4321"
FAKE_TOTP = "JBSWY3DPEHPK3PXPJBSWY3DP"

V1 = f'''import sys
ANGEL_API_KEY = "{FAKE_KEY}"
ANGEL_CLIENT_ID = "{FAKE_CLIENT}"
ANGEL_PIN = "{FAKE_PIN}"
ANGEL_TOTP_SECRET = "{FAKE_TOTP}"
ANGEL_MPIN_NUM = 9876
STATIC_IP_OCTET = 41
CODE_REV = "r17"
STOP_FRAC = 0.30
LOTS = 2
OLD_KNOB = 5
MODES = ("--paper", "--live")


def login():
    return ("{FAKE_CLIENT}", "{FAKE_PIN}")


def entry_signal(x):
    return x > 1


def unchanged(y):
    return y


def gone():
    return None


if __name__ == "__main__":
    print(sys.argv)
'''

V2 = f'''import sys
ANGEL_API_KEY = "{FAKE_KEY}"
ANGEL_CLIENT_ID = "{FAKE_CLIENT}"
ANGEL_PIN = "{FAKE_PIN}"
ANGEL_TOTP_SECRET = "{FAKE_TOTP}"
ANGEL_MPIN_NUM = 1111
STATIC_IP_OCTET = 42
CODE_REV = "r18"
STOP_FRAC = 0.35
LOTS = 2
TRAIL_START = 0.275
MODES = ("--paper", "--live")


def login():
    return ("{FAKE_CLIENT}", "{FAKE_PIN}", "{FAKE_TOTP}")


def entry_signal(x):
    return x > 2


def unchanged(y):
    return y


def exit_signal(z):
    return z < 0


if __name__ == "__main__":
    print(sys.argv)
'''

SECRETS = (FAKE_KEY, FAKE_CLIENT, FAKE_PIN, FAKE_TOTP, "9876", "1111", "ANGEL", "MPIN", "STATIC_IP", "login")


@pytest.fixture
def owner(client):  # noqa: F811
    return _bearer(_login(client, {"password": OWNER_PIN}))


def _upload(client, owner, source, name="Ganesh Kavach 3"):  # noqa: F811
    r = client.post("/api/algos", json={"name": name, "source": source, "mode": "paper"}, headers=owner)
    assert r.status_code == 200, r.text
    return r.json()


# ── the summary itself ───────────────────────────────────────────────────────
def test_summary_lists_settings_functions_revision_and_lines():
    bullets = algo_meta.summarize(V1, V2)
    assert "STOP_FRAC 0.3 → 0.35" in bullets
    assert "Setting added: TRAIL_START = 0.275" in bullets
    assert "Setting removed: OLD_KNOB (was 5)" in bullets
    assert "CODE_REV r17 → r18" in bullets
    assert "Functions added: exit_signal" in bullets
    assert "Functions removed: gone" in bullets
    assert "Functions changed: entry_signal" in bullets
    assert not any("unchanged" in b for b in bullets)
    assert not any("LOTS" in b for b in bullets)
    a, b = len(V1.splitlines()), len(V2.splitlines())
    assert bullets[-1] == f"Lines {a} → {b} ({b - a:+d})"


def test_summary_never_carries_a_credential_or_a_source_line():
    bullets = algo_meta.summarize(V1, V2)
    text = "\n".join(bullets)
    for s in SECRETS:
        assert s not in text, s
    # Credential-like names that changed are counted, never named.
    assert any("credential-like names, not listed" in b for b in bullets)
    src_lines = {ln.strip() for ln in (V1 + V2).splitlines() if ln.strip()}
    assert not any(b in src_lines for b in bullets)


def test_summary_of_identical_and_unparseable_sources():
    assert algo_meta.summarize(V1, V1) == ["Same code as the previous version"]
    out = algo_meta.summarize(V1, V1 + "\ndef broken(:\n")
    assert out[0].startswith("One of the two versions does not parse")
    assert all(FAKE_KEY not in b for b in out)


def test_default_display_name_drops_a_trailing_version():
    assert algo_meta.default_display_name("Ganesh Kavach 3") == "Ganesh Kavach"
    assert algo_meta.default_display_name("ganesh_kavach_v9") == "ganesh_kavach_v9"
    assert algo_meta.default_display_name("GANESH KAVACH 50K") == "GANESH KAVACH 50K"
    assert algo_meta.default_display_name("Algo v2.1") == "Algo"


# ── through the API ──────────────────────────────────────────────────────────
def test_upload_then_update_returns_and_stores_changes(client, owner):  # noqa: F811
    first = _upload(client, owner, V1)
    assert first["changes"] == []
    second = _upload(client, owner, V2)
    assert "STOP_FRAC 0.3 → 0.35" in second["changes"]
    v = client.get(f"/api/algos/{second['algo_id']}/versions/{second['version_id']}", headers=owner).json()
    assert v["changes"] == second["changes"] and "source" not in v
    algo = client.get(f"/api/algos/{second['algo_id']}", headers=owner).json()
    assert algo["versions"][0]["changes"] == second["changes"]

    audit = client.get(f"/api/audit?algo_id={second['algo_id']}", headers=owner).json()["rows"]
    actions = [r["action"] for r in audit]
    assert "algo.added" in actions and "algo.updated" in actions and "algo.upload" in actions
    updated = next(r for r in audit if r["action"] == "algo.updated")
    assert "STOP_FRAC 0.3 → 0.35" in updated["detail"] and " • " in updated["detail"]
    everything = client.get("/api/audit?limit=500", headers=owner).text + str(second)
    for s in (FAKE_KEY, FAKE_CLIENT, FAKE_TOTP):
        assert s not in everything


def test_display_name_and_account_label(client, owner):  # noqa: F811
    up = _upload(client, owner, V1)
    algo_id = up["algo_id"]
    view = client.get(f"/api/algos/{algo_id}", headers=owner).json()
    assert view["display_name"] == "Ganesh Kavach" and view["angel_account_label"] is None
    assert view["name"] == "Ganesh Kavach 3"  # the registration is untouched

    r = client.patch(f"/api/algos/{algo_id}", json={"display_name": "Ganesh Kavach",
                                                    "angel_account_label": "Account 2"}, headers=owner)
    assert r.status_code == 200
    assert r.json()["display_name"] == "Ganesh Kavach" and r.json()["angel_account_label"] == "Account 2"
    listed = {a["id"]: a for a in client.get("/api/algos", headers=owner).json()["algos"]}
    assert listed[algo_id]["angel_account_label"] == "Account 2"
    assert listed[algo_id]["display_name_set"] is True

    meta = client.get(f"/api/audit?action=algo.meta&algo_id={algo_id}", headers=owner).json()["rows"]
    assert meta and "Account 2" in meta[0]["detail"]


@pytest.mark.parametrize("body", [{"display_name": ""}, {"display_name": "x" * 41},
                                  {"angel_account_label": FAKE_CLIENT}, {"angel_account_label": "acct 12345678"},
                                  {}])
def test_meta_patch_validates(client, owner, body):  # noqa: F811
    algo_id = _upload(client, owner, V1)["algo_id"]
    assert client.patch(f"/api/algos/{algo_id}", json=body, headers=owner).status_code == 400


def test_meta_patch_unknown_algo(client, owner):  # noqa: F811
    assert client.patch("/api/algos/nope", json={"display_name": "X"}, headers=owner).status_code == 404


# ── audit filters ────────────────────────────────────────────────────────────
def test_audit_filters_and_paging(client, owner):  # noqa: F811
    algo_id = _upload(client, owner, V1)["algo_id"]
    client.post(f"/api/algos/{algo_id}/start", json={"mode": "paper"}, headers=owner)
    client.post(f"/api/algos/{algo_id}/stop", headers=owner)
    for on in (True, False, True):
        client.post("/api/audit/presentation", json={"on": on}, headers=owner)

    body = client.get("/api/audit?limit=2", headers=owner).json()
    assert len(body["rows"]) == 2 and body["entries"] == body["rows"]
    assert body["rows"][0]["id"] > body["rows"][1]["id"]
    assert set(body["rows"][0]) >= {"id", "ts", "actor", "action", "detail", "ip", "algo_id"}
    nxt = client.get(f"/api/audit?limit=2&before_id={body['next_before_id']}", headers=owner).json()
    assert all(r["id"] < body["rows"][-1]["id"] for r in nxt["rows"])

    pres = client.get("/api/audit?action=presentation", headers=owner).json()
    assert [r["action"] for r in pres["rows"]] == ["presentation.on", "presentation.off", "presentation.on"]
    assert pres["next_before_id"] is None

    starts = client.get(f"/api/audit?action=algo.start&algo_id={algo_id}", headers=owner).json()["rows"]
    assert len(starts) == 1 and starts[0]["algo_id"] == algo_id
    stops = client.get("/api/audit?action=algo.stop", headers=owner).json()["rows"]
    assert stops[0]["algo_id"] == algo_id
    assert client.get("/api/audit?actor=nobody", headers=owner).json()["rows"] == []
    assert client.get("/api/audit?algo_id=other", headers=owner).json()["rows"] == []


def test_control_route_entries_carry_the_algorithm(client, owner):  # noqa: F811
    from app import audit
    from app.deps import ctx

    algo_id = _upload(client, owner, V1)["algo_id"]
    assert audit.algo_from_detail(ctx().db, f"{algo_id} week=2026-W48") == algo_id
    assert audit.algo_from_detail(ctx().db, "emergency stop") is None
    assert audit.algo_from_detail(ctx().db, "") is None
