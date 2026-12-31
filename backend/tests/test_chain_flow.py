"""Option flow: minute snapshots of the chain become money flow and positioning by strike."""

from __future__ import annotations

import json
import time

from app import chain_flow
from shared.db import Database


def chain(ts, ce, pe, strike=25300):
    """ce/pe: (ltp, day volume, oi)."""
    side = lambda tok, v: {"token": tok, "ltp": v[0], "volume": v[1], "oi": v[2]}  # noqa: E731
    return {"ts": ts, "rows": [{"strike": strike, "ce": side("c1", ce), "pe": side("p1", pe)}]}


def test_readings_follow_the_standard_table():
    assert chain_flow.reading(+2, +100) == "long_buildup"
    assert chain_flow.reading(-2, +100) == "short_buildup"
    assert chain_flow.reading(+2, -100) == "short_covering"
    assert chain_flow.reading(-2, -100) == "long_unwinding"
    assert chain_flow.reading(0, 100) == "quiet" and chain_flow.reading(None, 1) == "quiet"


def test_one_snapshot_a_minute_and_the_flow_it_gives(tmp_path):
    db = Database(tmp_path / "f.db")
    assert chain_flow.for_day(db, "2026-11-18")["available"] is False
    assert chain_flow.record(db, chain("2026-11-18T09:30:05", (100, 1000, 5000), (90, 2000, 8000)))
    assert chain_flow.record(db, chain("2026-11-18T09:30:50", (101, 1300, 5000), (90, 2100, 8000)))   # same minute: replaced
    assert chain_flow.record(db, chain("2026-11-18T09:31:10", (104, 2300, 5600), (86, 2600, 7700)))
    assert not chain_flow.record(db, chain("2026-11-18T09:29:00", (1, 1, 1), (1, 1, 1)))              # older: ignored
    f = chain_flow.for_day(db, "2026-11-18")
    assert f["available"] and (f["since"], f["to"]) == ("09:30", "09:31")
    # 09:31: calls traded 1,000 more at 104 = 1,04,000; puts 500 more at 86 = 43,000.
    assert f["timeline"] == [{"t": "09:31", "ce": 104000.0, "pe": 43000.0}]
    row = f["strikes"][0]
    assert row["strike"] == 25300
    assert row["ce"]["reading"] == "long_buildup" and row["ce"]["oi_change"] == 600
    assert row["pe"]["reading"] == "long_unwinding" and row["pe"]["oi_change"] == -300
    assert f["totals"]["put_call_ratio"] == round(43000 / 104000, 3)


def test_a_volume_that_goes_backwards_is_not_counted_as_trading(tmp_path):
    db = Database(tmp_path / "f.db")
    chain_flow.record(db, chain("2026-11-18T09:30:00", (100, 5000, 1), (90, 5000, 1)))
    chain_flow.record(db, chain("2026-11-18T09:31:00", (100, 10, 1), (90, 5000, 1)))     # a reset feed
    assert chain_flow.for_day(db, "2026-11-18")["timeline"][0]["ce"] == 0.0


def test_a_program_that_writes_its_chain_feeds_the_desk(tmp_path):
    from types import SimpleNamespace

    from app.program_output import ProgramOutput
    from engine.market_feed import K_CHAIN

    db = Database(tmp_path / "f.db")
    folder = tmp_path / "prog"
    folder.mkdir()
    sup = SimpleNamespace(program_path=folder / "gk.py")
    po = ProgramOutput(db, SimpleNamespace(all=lambda: {}))
    assert po.publish_chain("og", sup) is False                       # no file: nothing (v15 and older)
    (folder / "gk50k_chain.json").write_text(json.dumps(chain("2026-11-18T09:31:00", (1, 2, 3), (4, 5, 6))))
    assert po.publish_chain("og", sup) is True
    assert db.kv_get(K_CHAIN)["publisher"] == "og"
    assert po.publish_chain("og", sup) is False                       # the same chain is not published twice
    old = folder / "gk50k_chain.json"
    t = time.time() - 300
    import os
    os.utime(old, (t, t))
    (folder / "x").write_text("")
    assert po.publish_chain("og", sup) is False                       # a stale file is ignored


def test_a_minute_is_one_small_row_and_old_days_are_dropped(tmp_path, monkeypatch):
    monkeypatch.setenv("MERIDIAN_CHAIN_KEEP_DAYS", "10")
    db = Database(tmp_path / "f.db")
    db.kv_set(chain_flow._key("2026-10-01"), {"minutes": [], "meta": {}})        # a blob from before the table
    db.chain_minute_put("2026-11-01", "09:30", {"c1": [1, 2, 3, 25300, "CE"]})   # twelve days back
    db.chain_minute_put("2026-11-10", "09:30", {"c1": [1, 2, 3, 25300, "CE"]})   # three days back
    assert chain_flow.record(db, chain("2026-11-13T09:30:05", (100, 1000, 5000), (90, 2000, 8000)))
    assert db.chain_minutes("2026-11-01") == [] and db.kv_get(chain_flow._key("2026-10-01")) is None
    assert len(db.chain_minutes("2026-11-10")) == 1
    # The same chain again (the upkeep job re-reads it every few seconds): no write.
    before = db.chain_minutes_version("2026-11-13")
    assert not chain_flow.record(db, chain("2026-11-13T09:30:20", (100, 1000, 5000), (90, 2000, 8000)))
    assert db.chain_minutes_version("2026-11-13") == before


def test_the_answer_is_reused_until_a_minute_changes(tmp_path):
    db = Database(tmp_path / "f.db")
    chain_flow.record(db, chain("2026-11-18T09:30:00", (100, 1000, 5000), (90, 2000, 8000)))
    chain_flow.record(db, chain("2026-11-18T09:31:00", (104, 2000, 5600), (86, 2500, 7700)))
    first = chain_flow.for_day(db, "2026-11-18")
    assert chain_flow.for_day(db, "2026-11-18") is first                  # nothing new: the same answer
    chain_flow.record(db, chain("2026-11-18T09:31:40", (105, 2600, 5700), (85, 2600, 7600)))
    again = chain_flow.for_day(db, "2026-11-18")
    assert again is not first and again["timeline"][-1]["ce"] == 1600 * 105.0


def test_a_day_kept_as_one_blob_before_the_table_still_reads(tmp_path):
    db = Database(tmp_path / "f.db")
    db.kv_set(chain_flow._key("2026-11-17"), {
        "minutes": [["09:30", {"c1": [100, 1000, 5000]}], ["09:31", {"c1": [104, 2000, 5600]}]],
        "meta": {"c1": [25300, "CE"]}})
    f = chain_flow.for_day(db, "2026-11-17")
    assert f["available"] and f["timeline"] == [{"t": "09:31", "ce": 104000.0, "pe": 0.0}]


def test_chain_retention_is_a_setting_with_a_floor(monkeypatch):
    monkeypatch.delenv("MERIDIAN_CHAIN_KEEP_DAYS", raising=False)
    assert chain_flow.keep_days() == 30
    monkeypatch.setenv("MERIDIAN_CHAIN_KEEP_DAYS", "90")
    assert chain_flow.keep_days() == 90
    monkeypatch.setenv("MERIDIAN_CHAIN_KEEP_DAYS", "0")
    assert chain_flow.keep_days() == chain_flow.MIN_KEEP_DAYS
    monkeypatch.setenv("MERIDIAN_CHAIN_KEEP_DAYS", "lots")
    assert chain_flow.keep_days() == 30


def test_each_minute_keeps_the_symbol_and_nifty_and_the_flow_ignores_them(tmp_path):
    db = Database(tmp_path / "f.db")
    c = chain("2026-11-13T09:30:05", (100, 1000, 5000), (90, 2000, 8000))
    c["spot"] = 25310.5
    for row in c["rows"]:
        for side in ("ce", "pe"):
            row[side]["tsym"] = f"NIFTY18NOV26{row['strike']}{side.upper()}"
    assert chain_flow.record(db, c)
    (hhmm, snap), = db.chain_minutes("2026-11-13")
    assert snap["_spot"] == [25310.5]
    assert any(v[5] and v[5].startswith("NIFTY18NOV26") for k, v in snap.items() if not k.startswith("_"))
    c2 = chain("2026-11-13T09:31:05", (101, 1500, 5100), (89, 2500, 8100))
    c2["spot"] = 25312.0
    chain_flow.record(db, c2)
    out = chain_flow.for_day(db, "2026-11-13")
    assert out["available"] and all(s["strike"] for s in out["strikes"])


def test_a_minute_added_to_the_day_gives_what_the_whole_day_would(tmp_path):
    """The day is read once and added to. Whatever is added or replaced, and in whatever order, the answer is the one
    worked out from the whole day."""
    import random

    rnd = random.Random(11)
    db = Database(tmp_path / "f.db")
    day, now = "2026-11-18", {}

    def put(hhmm):
        for tok in ("c1", "p1", "c2", "p2"):
            if rnd.random() < 0.9:                                                 # a contract may be missing for a minute
                old = now.get(tok, [100.0, 1000, 5000])
                now[tok] = [round(max(0.5, old[0] + rnd.uniform(-5, 5)), 2), max(0, old[1] + rnd.randrange(-50, 900)),
                            old[2] + rnd.randrange(-90, 90)]
        db.chain_minute_put(day, hhmm, {"_spot": [25300.0], **{t: [*v, 25300 if t[1] == "1" else 25350, "CE" if t[0] == "c" else "PE", t]
                                                               for t, v in now.items()}})

    def whole():
        with chain_flow._day_lock:
            chain_flow._days.clear()
            return chain_flow.flow(chain_flow._day_data(db, day, db.chain_minutes_version(day)))

    minutes = [f"{9 + (15 + i) // 60:02d}:{(15 + i) % 60:02d}" for i in range(80)]
    for i, m in enumerate(minutes):
        if i % 13 == 5:
            continue                                                               # a minute without a reading
        put(m)
        if i % 3 == 0:
            put(m)                                                                 # the same minute, a later reading
        if i in (30, 31, 55):
            put(minutes[i - 7])                                                    # an earlier minute is written again
        if i % 17 == 4:
            put(minutes[max(0, i - 2)])
        got = chain_flow.for_day(db, day)
        kept = dict(chain_flow._days)
        assert got == whole(), m
        chain_flow._days.clear()
        chain_flow._days.update(kept)                                              # go on from what for_day had kept
    assert len(got["timeline"]) > 60


def test_a_new_minute_costs_one_row_not_the_day(tmp_path, monkeypatch):
    db = Database(tmp_path / "f.db")
    for i in range(30):
        chain_flow.record(db, chain(f"2026-11-18T09:{30 + i}:05", (100 + i, 1000 * (i + 1), 5000), (90, 2000 * (i + 1), 8000)))
    chain_flow.for_day(db, "2026-11-18")
    read = []
    real = db.chain_minutes
    monkeypatch.setattr(db, "chain_minutes", lambda day, since=0.0: read.append(real(day, since=since)) or read[-1])
    chain_flow.record(db, chain("2026-11-18T10:00:05", (140, 50_000, 5000), (80, 90_000, 8000)))
    f = chain_flow.for_day(db, "2026-11-18")
    assert len(f["timeline"]) == 30 and f["to"] == "10:00"
    assert len(read) == 1 and len(read[0]) <= 2, "the last one known and the new one"
    # Minutes gone from the table (a restored backup): the day is read in full again.
    with db.conn() as c:
        c.execute("DELETE FROM chain_minutes WHERE hhmm < '09:40'")
    assert chain_flow.for_day(db, "2026-11-18")["since"] == "09:40"
    # Another day, and back.
    chain_flow.record(db, chain("2026-11-19T09:30:05", (1, 1, 1), (1, 1, 1)))
    assert chain_flow.for_day(db, "2026-11-19")["available"] is False and len(chain_flow._days) == 1
    assert chain_flow.for_day(db, "2026-11-18")["since"] == "09:40"
