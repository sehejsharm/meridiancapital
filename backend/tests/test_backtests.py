"""Backtest import: checked first, stored only without errors, owner-only with the step-up, compared day by day.

The rows below are test fixtures; the product stores only what the owner imports.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from app import backtests
from tests.test_fortress import _no_key, client, operator, owner, stale_owner  # noqa: F401  (fixtures)

CSV = """date,entry_time,exit_time,entry_price,exit_price,qty,pnl,reason
2026-11-02,10:05,11:40,120.5,150.25,65,1850.40,TRAIL
2026-11-02,13:10,13:55,98,80,65,-1230.10,STOP
2026-11-03,09:50,15:09,140,141,65,-20.00,EOD
"""


def test_a_clean_csv_previews_with_daily_totals():
    pv = backtests.preview(CSV, today=date(2026, 12, 1))
    assert pv["ok"] and pv["format"] == "csv" and pv["valid"] == 3 and pv["error_count"] == 0
    assert pv["summary"]["net"] == 600.30 and pv["summary"]["wins"] == 1 and pv["summary"]["days"] == 2
    assert pv["daily"] == [{"day": "2026-11-02", "trades": 2, "net": 620.30},
                           {"day": "2026-11-03", "trades": 1, "net": -20.0}]


def test_json_with_other_column_names_and_full_timestamps_is_read():
    rows = [{"Session Date": "2026-11-02", "entry_ts": "2026-11-02T10:05:30", "exit_ts": "2026-11-02 11:40",
             "entry_prem": "120.5", "exit_prem": 150.25, "Quantity": 65, "Net": "1,850.40", "exit_reason": "TRAIL"}]
    pv = backtests.preview(json.dumps({"trades": rows}), today=date(2026, 12, 1))
    assert pv["ok"] and pv["format"] == "json"
    t = pv["sample"][0]
    assert (t["date"], t["entry_time"], t["exit_time"], t["pnl"]) == ("2026-11-02", "10:05:30", "11:40", 1850.40)


def test_every_error_is_reported_by_row_and_field():
    bad = (CSV.splitlines()[0] + "\n"
           "2026-13-02,10:05,11:40,120,150,65,100,X\n"           # not a date
           "2026-11-02,10:05,09:40,120,150,65,1950,X\n"          # exit before entry
           "2026-11-02,08:05,11:40,0,150,65.5,abc,X\n"           # out of hours, price 0, part qty, P&L text
           "2027-01-04,10:05,11:40,120,150,65,1950,X\n"          # in the future
           "2026-11-02,,11:40,120,150,65,1950,X\n")              # missing entry time
    pv = backtests.preview(bad, today=date(2026, 12, 1))
    assert not pv["ok"] and pv["valid"] == 0
    got = {(e["row"], e["field"]) for e in pv["errors"]}
    assert {(1, "date"), (2, "exit_time"), (3, "entry_time"), (3, "entry_price"), (3, "qty"), (3, "pnl"),
            (4, "date"), (5, "entry_time")} <= got


def test_warnings_flag_what_may_be_wrong_without_refusing():
    rows = (CSV.splitlines()[0] + "\n"
            "2026-11-07,10:05,11:40,120,150,65,50,TRAIL\n"        # a Saturday; P&L far from prices x qty
            "2026-11-07,10:05,11:40,120,150,65,50,TRAIL\n")       # the same trade again
    pv = backtests.preview(rows, today=date(2026, 12, 1))
    assert pv["ok"]
    text = " ".join(w["message"] for w in pv["warnings"])
    assert "Saturday" in text and "far from" in text and "same trade as row 1" in text


@pytest.mark.parametrize("content,msg", [
    ("[1, 2]", "each an object"), ("{not json", "not valid JSON"), ("date,qty\n", "no trades"),
    ("x" * (backtests.MAX_BYTES + 1), "MB"),
])
def test_unreadable_files_are_refused_whole(content, msg):
    with pytest.raises(backtests.ImportRefused, match=msg):
        backtests.preview(content)


def test_compare_lines_live_days_up_with_backtest_days(tmp_db):
    pv = backtests.preview(CSV, today=date(2026, 12, 1))
    bid = backtests.save(tmp_db, "Study 7 (2 years)", "research harness export", "csv", pv["sha256"], pv["_trades"], "owner")
    for day, net in (("2026-11-02", 900.0), ("2026-11-04", -300.0)):
        tmp_db.add_trade({"entry_ts": f"{day}T10:00", "exit_ts": f"{day}T11:00", "session_date": day, "mode": "live",
                          "net": net, "qty": 65, "algo_id": "og"})
    tmp_db.add_trade({"entry_ts": "2026-11-03T10:00", "exit_ts": "2026-11-03T11:00", "session_date": "2026-11-03",
                      "mode": "paper", "net": 5000.0, "algo_id": "og"})          # paper is not live
    out = backtests.compare(tmp_db, bid)
    assert out["overlap"] == {"from": "2026-11-02", "to": "2026-11-03"}
    assert [(d["day"], d["live"], d["backtest"]) for d in out["days"]] == [
        ("2026-11-02", 900.0, 620.30), ("2026-11-03", None, -20.0)]
    assert out["totals"]["days_both"] == 1 and out["totals"]["days_backtest_only"] == 1
    assert out["days"][-1]["backtest_cumulative"] == 600.30


# ── the API ─────────────────────────────────────────────────────────────────

def test_only_the_owner_with_a_fresh_password_imports(client, owner, operator, stale_owner):  # noqa: F811
    body = {"name": "Study 7", "source_note": "harness export", "content": CSV, "dry_run": True}
    r = client.post("/api/backtests", json=body, headers=operator)
    assert r.status_code == 403 and r.json()["detail"] == "owner only"
    r = client.post("/api/backtests", json=body, headers=stale_owner)
    assert r.status_code == 403 and r.json()["detail"] == "verify password"
    # The dry run stores nothing.
    r = client.post("/api/backtests", json=body, headers=owner)
    assert r.status_code == 200 and r.json()["stored"] is False and r.json()["ok"]
    assert client.get("/api/backtests", headers=owner).json()["backtests"] == []
    r = client.post("/api/backtests", json={**body, "dry_run": False}, headers=owner)
    assert r.status_code == 200 and r.json()["stored"] is True
    bid = r.json()["id"]
    # Anyone signed in reads it; the same file twice is refused.
    listed = client.get("/api/backtests", headers=operator).json()["backtests"]
    assert [b["name"] for b in listed] == ["Study 7"] and listed[0]["trades_count"] == 3
    assert client.post("/api/backtests", json={**body, "dry_run": False}, headers=owner).status_code == 409
    assert client.get(f"/api/backtests/{bid}/compare", headers=operator).status_code == 200
    assert client.delete(f"/api/backtests/{bid}", headers=operator).status_code == 403
    assert client.delete(f"/api/backtests/{bid}", headers=owner).status_code == 200
    assert client.get(f"/api/backtests/{bid}", headers=owner).status_code == 404


def test_a_file_with_errors_is_previewed_but_never_stored(client, owner):  # noqa: F811
    bad = CSV + "2026-11-04,10:05,09:00,120,150,65,10,X\n"
    r = client.post("/api/backtests", json={"name": "x", "content": bad, "dry_run": True}, headers=owner)
    assert r.status_code == 200 and not r.json()["ok"] and r.json()["errors"][0]["row"] == 4
    r = client.post("/api/backtests", json={"name": "x", "content": bad, "dry_run": False}, headers=owner)
    assert r.status_code == 400
    r = client.post("/api/backtests", json={"name": "x", "content": "{oops", "dry_run": True}, headers=owner)
    assert r.status_code == 400 and "JSON" in r.json()["detail"]

