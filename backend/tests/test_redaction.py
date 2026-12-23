"""Credentials never reach the journal, whatever is written around them, and trading text is left as it is.

The patterns (``password=…``, headers, tokens, addresses) are held by test_journal_events.py. Here: a credential
said in plain words, and the exact ones this server holds (app/known_secrets.py). All values are made up.
"""

from __future__ import annotations

import pytest

from app import known_secrets
from shared import redact

from tests.test_programs import fleet, register, wait_for  # noqa: F401  (fixture)

API, CLIENT, PIN, SEED, PASSWORD = "Ab3dEf7h", "A1234567", "4826", "JBSWY3DPEHPK3PXPJBSWY3DP", "Tr0ub4dor&3x"

PROGRAM = f'''#!/usr/bin/env python3
import argparse, time
API_KEY = "{API}"
CLIENT = "{CLIENT}"          # the account
CREDS = {{
    "password": "{PASSWORD}",
    "pin": "{PIN}",
    'totp_secret': '{SEED}',
}}
START, SPOT_TOKEN, LOGIN_URL = "2026-12-22", "99926000", "https://example.com/rest/v1/loginByPassword"
CONTRACT = "NIFTY29DEC2624400CE"; user_file = "user_state_v2.json"; login_note = "try 3 times"

def trade(dry_run=True):
    print("starting", API_KEY, "for", CLIENT, "from", START, "token", SPOT_TOKEN, flush=True)
    print("login " + CLIENT + " with PIN " + CREDS["pin"] + " and " + CREDS["totp_secret"] + "/" + CREDS["password"], flush=True)
    print("ERROR POST", LOGIN_URL, "failed for", CONTRACT, "see", user_file, flush=True)
    try:
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--paper", action="store_true"); ap.add_argument("--live", action="store_true")
    a = ap.parse_args(); trade(dry_run=not a.live)
'''


@pytest.fixture(autouse=True)
def nothing_known(monkeypatch):
    """What one test makes known stays in it."""
    monkeypatch.setattr(redact, "_known", frozenset())
    monkeypatch.setattr(redact, "_by_value", None)
    monkeypatch.setattr(redact, "_by_number", None)
    monkeypatch.setattr(known_secrets, "_read", {})


@pytest.mark.parametrize("line, gone", [
    ("login client A1234567 password 4826 totp 123456", ("A1234567", "4826", "123456")),
    ("PIN is 4826", ("4826",)),
    ("using api key Ab3dEf7h, client code AB12345", ("Ab3dEf7h", "AB12345")),
    ('my mpin "4826" was refused', ("4826",)),
    ("Password -> Tr0ub4dor&3x", ("Tr0ub4dor",)),
    ("OTP code 654321 sent", ("654321",)),
])
def test_a_credential_said_in_words_is_blanked(line, gone):
    out = redact.redact(line)
    assert redact.MASK in out and not [g for g in gone if g in out], out


@pytest.mark.parametrize("line", [
    "password accepted at 09:15:03", "PIN refused 3 times", "TOTP accepted, session until 15:30", "wrong password for clerk2",
    "pin bar on the 5-minute chart at 24500", "key level 24512.35 broken", "client connected on port 8765 after 120 ms",
    "BUY 65 NIFTY29DEC2624400CE @ 151.20 order 251222000123456", "EXIT TRAIL CE 24400: 182.50 -> 201.00, net +1,202.50",
    "Angel refused the password change of 22 December",
])
def test_ordinary_lines_are_left_alone(line):
    assert redact.redact(line) == line


def test_the_secrets_of_a_program_are_found_and_nothing_else():
    assert known_secrets.in_source(PROGRAM) == {API, CLIENT, PASSWORD, SEED, PIN}


@pytest.mark.parametrize("line, found", [
    ('API_KEY = "hJkLmNpQ"', "hJkLmNpQ"),                                    # a key that happens to hold no digit
    ('api_key: str = "hJkLmNpQ"', "hJkLmNpQ"),
    ('os.environ.get("ANGEL_API_KEY", "hJkLmNpQ")', "hJkLmNpQ"),
    ('os.environ["ANGEL_TOTP_SECRET"] = "ABCDEFGHIJKLMNOP"', "ABCDEFGHIJKLMNOP"),
    ("MPIN = 4826", "4826"),
    ('smart.generateSession("A1234567", "4826", totp)', "A1234567"),
    ('KEY = "Ab3dEf7hAb3dEf7hAb3d"', "Ab3dEf7hAb3dEf7hAb3d"),                # long, under no name of its own
])
def test_a_secret_is_found_however_it_is_written(line, found):
    assert found in known_secrets.in_source(line)


@pytest.mark.parametrize("line", [
    'PINNED = "2026-12-22"', 'SPINNING = 4000', 'LOT, STRIKE_STEP = 65, 50', 'API_KEY = os.environ.get("ANGEL_API_KEY", "")',
    'password_env = "ANGEL_PASSWORD"', 'totp_file = "totp_state_v2.json"', 'STATE = "gk50k_state_v21.json"', 'login_at = "09:05:30"',
    'LOGIN = "https://example.com/v1/login2"', 'symbol = "NIFTY29DEC2624400CE"  # login first', 'EXPIRIES = ["29DEC2026", "05JAN2027"]',
])
def test_what_is_no_secret_is_not_taken_for_one(line):
    assert known_secrets.in_source(line) == set()


def test_a_program_that_does_not_parse_gives_what_was_found():
    assert known_secrets.in_source(f'API_KEY = "{API}"\nx = (') == {API}
    assert known_secrets.in_source("") == set()


def test_the_secrets_of_the_settings_are_found_and_nothing_else():
    env = {"ANGEL_API_KEY": API, "ANGEL_CLIENT_ID": CLIENT, "ANGEL_PASSWORD": PIN, "ANGEL_TOTP_SECRET": SEED, "ANGEL_LOCAL_IP": "127.0.0.1",
           "MERIDIAN_JWT_SECRET": "s3cret" * 8, "MERIDIAN_TELEGRAM_BOT_TOKEN": "123456789:AAx7bCdEfGh", "MERIDIAN_TOKEN_TTL_MIN": "30",
           "MERIDIAN_ALERT_WEBHOOK": "https://hooks.example.com/services/T0AB12/B9xY77", "MERIDIAN_HEARTBEAT_URL": "https://hc.example.com/3f2a-11aa-9",
           "MERIDIAN_BACKUP_URL": "https://up:Xy12zz99@store.example.com/desk", "MERIDIAN_OPERATOR": "owner1", "PATH": "/usr/bin1", "HOME": "/root"}
    assert known_secrets.in_settings(env) == {API, CLIENT, PIN, SEED, "s3cret" * 8, "123456789:AAx7bCdEfGh", "T0AB12", "B9xY77", "3f2a-11aa-9", "Xy12zz99"}


def test_a_known_secret_is_blanked_whatever_stands_around_it():
    redact.know([API, CLIENT])
    redact.know([PASSWORD])
    assert redact.redact(f"tried {API}/{CLIENT} then ({PASSWORD}) at 24400") == "tried •••/••• then (•••) at 24400"
    assert redact.redact(f"x{API}y") == f"x{API}y", "whole words only"
    assert redact.redact_extra({"note": [f"with {API}"]}) == {"note": ["with •••"]}


def test_a_pin_is_blanked_where_a_login_is_spoken_of_and_a_price_stays_a_price():
    redact.know([PIN, CLIENT])
    assert redact.redact(f"login refused for {CLIENT} / {PIN}") == "login refused for ••• / •••"
    assert redact.redact(f"sent {CLIENT} and {PIN}") == "sent ••• and •••"
    assert redact.redact(f'    obj.generateSession(cid, "{PIN}", code)') == '    obj.generateSession(cid, "•••", code)'
    for line in (f"EXIT TRAIL net +{PIN} at 24{PIN}", f"spot {PIN}.50, day P&L Rs {PIN}"):
        assert redact.redact(line) == line


def test_a_program_that_prints_its_login_leaves_none_of_it_in_the_journal(fleet, tmp_db):  # noqa: F811
    from app.program_output import ProgramOutput

    register(tmp_db, "og", PROGRAM, mode="live")
    assert fleet.start("og")["ok"] is True
    follower = ProgramOutput(tmp_db, fleet)

    def lines():
        follower.pump()
        return [e["message"] for e in tmp_db.events(50) if e["source"] == "program"]

    assert wait_for(lambda: len(lines()) >= 3)
    kept = "\n".join(reversed(lines()))
    fleet.stop("og", force=True)
    assert not [s for s in (API, CLIENT, PIN, SEED, PASSWORD) if s in kept], kept
    assert "starting ••• for ••• from 2026-12-22 token 99926000" in kept
    assert "ERROR POST https://example.com/rest/v1/loginByPassword failed for NIFTY29DEC2624400CE see user_state_v2.json" in kept


def test_what_an_alert_says_of_a_crash_holds_none_of_it(fleet, tmp_db):  # noqa: F811
    """The last line printed goes to the phone, before the journal's reader has seen the program."""
    crash = PROGRAM.replace("    try:\n        while True:", "    raise SystemExit(API_KEY + ' was refused, or was it ' + CREDS['pin'] + ' of ' + CLIENT)\n    try:\n        while True:")
    register(tmp_db, "og", crash, mode="live")
    fleet.start("og")
    sup = fleet.get("og")
    assert wait_for(lambda: (sup.refresh(), not sup.state.running)[1])
    said = "\n".join(e["message"] for e in tmp_db.events(50))
    assert "last output: ••• was refused, or was it ••• of •••" in said, said
    # What every account's Controls page is sent of it.
    shown = sup.snapshot()["last_output"]
    assert len(shown) >= 4 and not [s for s in (API, CLIENT, PIN, SEED, PASSWORD) if s in "\n".join(shown)], shown


def test_a_crash_found_after_an_api_restart_is_blanked_too(fleet, tmp_db):  # noqa: F811
    """The API that finds it gone never started it, and has not read its source."""
    register(tmp_db, "og", PROGRAM, mode="live")
    fleet.start("og")
    sup = fleet.get("og")
    assert wait_for(lambda: sup.outfile.exists() and "login" in sup.outfile.read_text())
    fleet.stop("og", force=True)
    redact._known, redact._by_value, redact._by_number = frozenset(), None, None
    known_secrets._read.clear()
    sup.program_path = None
    sup._say_ended(None, None, "it was gone, and the API has been restarted since its start")
    shown = "\n".join(sup.snapshot()["last_output"])
    assert "login" in shown and not [s for s in (API, CLIENT, PIN, SEED, PASSWORD) if s in shown], shown


def test_what_a_program_says_in_its_status_and_its_trade_log_is_blanked(tmp_path):
    from app import program_status
    from app.program_trades import read_trade_log

    redact.know([API, CLIENT])
    now = program_status.now_ist().isoformat(timespec="seconds")
    snap = program_status.program_snapshot({"ts": now, "equity": 1.0, "signal": f"no login with {API}", "version": f"v1 {CLIENT}",
                                    "position": {"strike": 24400, "side": "CE", "qty": 65, "entry": 100.0}}, name="p", mode="paper", pid=1, uptime_sec=60)
    assert API not in str(snap) and CLIENT not in str(snap) and "no login with •••" in str(snap)
    log = tmp_path / "p_trades.csv"
    log.write_text("entry_ts,exit_ts,mode,right,strike,expiry,lots,qty,entry_prem,exit_prem,net,reason,equity\n"
                   f"2026-12-22T09:30:00,2026-12-22T10:00:00,paper,CE,24400,2026-12-29,1,65,100,110,600,EXIT after {API} was refused,100600\n"
                   "2026-12-22T11:30:00,2026-12-22T12:00:00,paper,PE,24300,2026-12-29,1,65,100,95,-400,SL HIT -5%,100200\n")
    assert [t["reason"] for t in read_trade_log(log)] == ["EXIT after ••• was refused", "SL HIT -5%"]
