"""Is this server still at the address Angel knows? Asked before the open (app/server_address.py; F16).

The addresses are from the ranges set aside for documentation.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from app import server_address, upkeep
from engine import config as engine_config
from tests.test_upkeep import Outbox

HERE, OTHER = "203.0.113.7", "198.51.100.9"
MORNING = datetime(2026, 12, 22, 8, 40)            # a trading Tuesday

PROGRAM = '''
import argparse, os
PUBLIC_IP = {named}
if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--paper", action="store_true")
    ap.add_argument("--live", action="store_true")
'''


@pytest.fixture(autouse=True)
def _nothing_set(monkeypatch):
    monkeypatch.setattr(engine_config, "PUBLIC_IP", "")


def algorithm(db, named=None, mode="live", enabled=1, algo_id="og", more=""):
    db.upsert_algo(algo_id, f"ganesh {algo_id}")
    vid = db.add_version(algo_id, PROGRAM.format(named=repr(named)) + more, f"sha-{algo_id}", "tester")
    db.set_algo_fields(algo_id, active_version=vid, mode=mode, enabled=enabled)


def keeper(db, address=HERE):
    out = Outbox()
    return upkeep.Upkeep(db, sender=out, address=lambda: address), out


@pytest.mark.parametrize("line,found", [
    (f'PUBLIC_IP = "{HERE}"', HERE),
    (f'PUBLIC_IP: str = "{HERE}"', HERE),
    (f'PUBLIC_IP = os.environ.get("ANGEL_PUBLIC_IP", "{HERE}")', HERE),
    ('PUBLIC_IP = os.environ.get("ANGEL_PUBLIC_IP", "")', None),
    ('PUBLIC_IP = ""', None),
    ('PUBLIC_IP = "not an address"', None),
    (f'LOCAL_IP = "{HERE}"', None),
    ("PUBLIC_IP = (", None),
])
def test_the_address_a_program_names_is_read_without_running_it(line, found):
    assert server_address.declared_in(f"import os\n{line}\n") == found


def test_the_right_address_says_nothing(tmp_db, monkeypatch):
    monkeypatch.setattr(engine_config, "PUBLIC_IP", HERE)
    algorithm(tmp_db, named=HERE)
    u, out = keeper(tmp_db)
    assert u.address_check(MORNING) == {"wrong": [], "changed_since": None, "live": False}
    assert out.sent == [] and tmp_db.events(limit=10) == []


def test_a_program_that_names_another_address_is_said_before_it_refuses_to_start(tmp_db):
    algorithm(tmp_db, named=OTHER)
    u, out = keeper(tmp_db)
    u.address_check(MORNING)
    said, = out.sent
    assert (said["kind"], said["level"]) == ("address", "critical")
    assert "ganesh og" in said["text"] and "section 19" in said["text"]
    line, = tmp_db.events(limit=10)
    assert line["level"] == "critical" and line["message"].startswith("address: ")
    for text in (said["text"], line["message"], str(tmp_db.kv_get(server_address.K_SEEN, None))):
        assert HERE not in text and OTHER not in text, "an address is never written down"
    assert u.address_check(MORNING.replace(hour=10)) is None and len(out.sent) == 1, "once a day"


def test_the_servers_own_setting_counts_too(tmp_db, monkeypatch):
    monkeypatch.setattr(engine_config, "PUBLIC_IP", OTHER)
    algorithm(tmp_db)
    u, out = keeper(tmp_db)
    u.address_check(MORNING)
    assert out.sent[0]["level"] == "critical" and "ANGEL_PUBLIC_IP" in out.sent[0]["text"]


@pytest.mark.parametrize("more,setting,alarm", [
    ("", HERE, True),                                                       # v21: only the address written in the file
    ('NEW_PUBLIC_IP = os.environ.get("ANGEL_PUBLIC_IP", "")', HERE, False),   # v23: the server's setting is enough
    ('NEW_PUBLIC_IP = os.environ.get("ANGEL_PUBLIC_IP", "")', "", True),      # nothing is set: only the old one counts
], ids=["an older program", "one that reads the settings", "nothing in the settings"])
def test_after_a_move_the_settings_are_enough_for_a_program_that_reads_them(tmp_db, monkeypatch, more, setting, alarm):
    monkeypatch.setattr(engine_config, "PUBLIC_IP", setting)
    algorithm(tmp_db, named=OTHER, more=more)
    u, out = keeper(tmp_db)
    u.address_check(MORNING)
    assert [m["level"] for m in out.sent] == (["critical"] if alarm else [])


@pytest.mark.parametrize("mode,enabled,want", [("paper", 1, ["warn"]), ("live", 0, [])],
                         ids=["armed on paper", "not armed"])
def test_it_is_urgent_only_for_real_money_that_is_about_to_trade(tmp_db, mode, enabled, want):
    algorithm(tmp_db, named=OTHER, mode=mode, enabled=enabled)
    u, out = keeper(tmp_db)
    u.address_check(MORNING)
    assert [m["level"] for m in out.sent] == want


def test_with_nothing_written_down_a_change_is_said(tmp_db):
    """Neither the settings nor the program name an address: what it was the last time is all there is to go by."""
    algorithm(tmp_db)
    u, out = keeper(tmp_db)
    u.address_check(MORNING)
    assert out.sent == [], "the first look has nothing to compare with"
    moved, out = keeper(tmp_db, OTHER)
    moved.address_check(datetime(2026, 12, 23, 8, 40))
    assert "has changed since 2026-12-22" in out.sent[0]["text"] and out.sent[0]["level"] == "critical"
    settled, out = keeper(tmp_db, OTHER)
    settled.address_check(datetime(2026, 12, 24, 8, 40))
    assert out.sent == []


def test_a_restart_of_the_server_asks_again_the_same_day(tmp_db, monkeypatch):
    algorithm(tmp_db)
    u, _ = keeper(tmp_db)
    u.address_check(MORNING)
    monkeypatch.setattr(server_address, "boot_id", lambda: "another")
    back, out = keeper(tmp_db, OTHER)
    back.address_check(MORNING.replace(hour=11))
    assert len(out.sent) == 1


def test_an_address_that_cannot_be_read_is_asked_again_and_says_nothing(tmp_db, monkeypatch):
    algorithm(tmp_db, named=OTHER)
    asked = []
    u = upkeep.Upkeep(tmp_db, sender=Outbox(), address=lambda: asked.append(1))
    t = {"now": 1000.0}
    monkeypatch.setattr(upkeep.time, "monotonic", lambda: t["now"])
    for _ in range(4):
        assert u.address_check(MORNING) is None
    assert len(asked) == 1, "not every 20 seconds"
    t["now"] += upkeep.ADDRESS_EVERY_SEC
    u.address_check(MORNING)
    assert len(asked) == 2 and tmp_db.events(limit=5) == []


@pytest.mark.parametrize("now", [datetime(2026, 12, 22, 7, 0), datetime(2026, 12, 22, 16, 0), datetime(2026, 12, 20, 9, 0)],
                         ids=["too early", "after the close", "a Sunday"])
def test_it_asks_only_on_a_trading_morning(tmp_db, now):
    asked = []
    upkeep.Upkeep(tmp_db, sender=Outbox(), address=lambda: asked.append(1)).address_check(now)
    assert asked == []
