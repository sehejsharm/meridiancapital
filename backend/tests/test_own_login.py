"""One server, two Angel accounts: a program can have a login of its own. It is the only one it is given, and no other
program is given it.

Every program used to be handed the server's one login (seen on 30 December 2026): an algorithm meant for another
account would have logged in, and traded, on the first one's.
"""

from __future__ import annotations

import importlib.util
import json
import re
import sqlite3
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pyotp
import pytest

from app import child_env, close_check, known_secrets
from app.routers import algos
from app.supervisor import Supervisor
from shared import redact

SERVER = {"ANGEL_API_KEY": "serverkey1", "ANGEL_CLIENT_ID": "SRV11111", "ANGEL_PASSWORD": "1111",
          "ANGEL_TOTP_SECRET": pyotp.random_base32(), "ANGEL_PUBLIC_IP": "203.0.113.7"}      # all made up
TRISHUL = {"ANGEL_API_KEY": "trishulkey2", "ANGEL_CLIENT_ID": "TRI22222", "ANGEL_PASSWORD": "2222",
           "ANGEL_TOTP_SECRET": pyotp.random_base32()}
OWN = {f"{k}__TRISHUL": v for k, v in TRISHUL.items()}
DAY = "2026-11-10"

spec = importlib.util.spec_from_file_location("sac_own", Path(__file__).resolve().parent.parent / "scripts" / "set_angel_credentials.py")
sac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sac)


def angel(env) -> dict:
    return {k: v for k, v in env.items() if k.startswith("ANGEL_")}


@pytest.fixture
def both(monkeypatch):
    """The server's login and Trishul's own, both in the settings."""
    for k, v in {**SERVER, **OWN}.items():
        monkeypatch.setenv(k, v)


# ── what a program is given ──────────────────────────────────────────────────

def test_a_program_with_its_own_login_is_given_that_one_and_no_other():
    assert angel(child_env.for_program({**SERVER, **OWN}, "trishul")) == {**TRISHUL, "ANGEL_PUBLIC_IP": "203.0.113.7"}
    assert angel(child_env.for_program(OWN, "trishul")) == TRISHUL            # also when the server has none


def test_every_other_program_starts_exactly_as_before():
    base = {"PATH": "/usr/bin", "MERIDIAN_DATA_DIR": "/var/lib/meridian"}
    for settings in ({**base, **SERVER}, base):               # base: its login is written in its own file
        assert child_env.for_program({**settings, **OWN}, "ganesh-kavach-og-real-3") == settings
        assert child_env.for_program({**settings, **OWN}) == settings


@pytest.mark.parametrize("name", child_env.LOGIN)
@pytest.mark.parametrize("left", [None, "", "  "])
def test_a_login_with_a_part_missing_is_refused_and_never_filled_from_the_servers(name, left):
    settings = {**SERVER, **OWN, f"{name}__TRISHUL": left}
    if left is None:
        del settings[f"{name}__TRISHUL"]
    with pytest.raises(child_env.LoginIncomplete) as e:
        child_env.for_program(settings, "trishul")
    assert f"{name}__TRISHUL missing" in str(e.value)
    assert not [v for v in {**SERVER, **OWN}.values() if v in str(e.value)]


def test_what_the_settings_are_called():
    for key in child_env.LOGIN:
        for algo_id, ends in (("trishul", "TRISHUL"), ("ganesh-kavach-og-real-3", "GANESH_KAVACH_OG_REAL_3"),
                              ("trishul-shadow", "TRISHUL")):           # a paper copy trades on its original's account
            assert child_env.own_name(key, algo_id) == sac.own_name(key, algo_id) == f"{key}__{ends}"
            assert re.fullmatch(r"[A-Z][A-Z0-9_]*", child_env.own_name(key, algo_id)), "systemd takes no other name"


def test_the_gate_is_given_none_and_the_journal_shows_none():
    assert not angel(child_env.for_gate({**SERVER, **OWN}))
    assert set(OWN.values()) <= known_secrets.in_settings({**SERVER, **OWN})
    for name in ("ANGEL_API_KEY__TRISHUL", "ANGEL_CLIENT_ID__GANESH_KAVACH_OG_REAL_3"):
        assert redact.redact(f"{name}=qwerty ok") == f"{name}={redact.MASK} ok"      # also a value nobody told it about


# ── two programs at once, as they really run ─────────────────────────────────
PROGRAM = """
import json, os, signal, sys, time
signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
with open("login.tmp", "w") as f:
    json.dump({k: v for k, v in os.environ.items() if k.startswith("ANGEL_")}, f)
os.replace("login.tmp", "login.json")
print("up", flush=True)
while True:
    time.sleep(0.05)
"""


def program(db, folder: Path, algo_id: str) -> Supervisor:
    folder.mkdir()
    db.upsert_algo(algo_id, algo_id.title())
    sup = Supervisor(db, algo_id)
    sup.pidfile, sup.outfile, sup.program_path = folder / "engine.pid", folder / "engine.out", folder / f"{algo_id}.py"
    sup.program_path.write_text(PROGRAM)
    return sup


def test_two_programs_at_once_each_log_in_to_their_own_account(tmp_db, tmp_path, both):
    og, trishul = program(tmp_db, tmp_path / "og", "og"), program(tmp_db, tmp_path / "trishul", "trishul")
    try:
        assert og.start()["ok"] and trishul.start()["ok"]
        files = [tmp_path / "og/login.json", tmp_path / "trishul/login.json"]
        until = time.time() + 20
        while not all(f.exists() for f in files) and time.time() < until:
            time.sleep(0.02)
        given = [json.loads(f.read_text()) for f in files]
    finally:
        og.stop(), trishul.stop()
    assert given == [SERVER, {**TRISHUL, "ANGEL_PUBLIC_IP": SERVER["ANGEL_PUBLIC_IP"]}]
    said = {e["algo_id"]: e["message"] for e in tmp_db.events(limit=20) if e["message"].startswith("engine started")}
    assert said["trishul"].endswith("with its own Angel login") and "login" not in said["og"]


def test_a_program_whose_login_is_not_complete_is_not_started(tmp_db, tmp_path, both, monkeypatch):
    monkeypatch.delenv("ANGEL_PASSWORD__TRISHUL")
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("it was started"))
    sup = program(tmp_db, tmp_path / "trishul", "trishul")
    res = sup.start()
    assert res == {"ok": False, "detail": "not started: its own Angel login is not complete in the server's settings "
                                          "(ANGEL_PASSWORD__TRISHUL missing)"}
    assert not sup.state.running and not sup.pidfile.exists()


# ── what the desk says ───────────────────────────────────────────────────────

def test_the_owner_sees_which_login_a_program_has_and_nobody_sees_the_login(tmp_db, both, monkeypatch):
    monkeypatch.setattr(algos, "ctx", lambda: SimpleNamespace(db=tmp_db))
    for algo_id in ("trishul", "og"):
        tmp_db.upsert_algo(algo_id, algo_id.title())

    def view(algo_id, owner=True):
        return algos._for(SimpleNamespace(has_owner_powers=owner), algos._algo_view(tmp_db, tmp_db.algo(algo_id)))

    assert (view("trishul")["angel_login"], view("og")["angel_login"]) == ("own", "server")
    assert "angel_login" not in view("trishul", owner=False)
    assert not [v for v in {**SERVER, **OWN}.values() if v in json.dumps([view("trishul"), view("og")], default=str)]
    monkeypatch.setenv("ANGEL_PASSWORD__TRISHUL", "")
    monkeypatch.delenv("ANGEL_API_KEY")
    assert (view("trishul")["angel_login"], view("og")["angel_login"]) == ("incomplete", "none")


# ── after the close: each trade against the account it was made on ───────────

def traded(db, algo_id: str, tsym: str) -> None:
    db.upsert_algo(algo_id, algo_id.title())
    db.add_trade({"entry_ts": f"{DAY}T10:30:00", "exit_ts": f"{DAY}T11:00:00", "session_date": DAY, "mode": "live",
                  "tsym": tsym, "qty": 65, "entry_prem": 150.0, "exit_prem": 180.0, "algo_id": algo_id})


def fills(tsym: str) -> list[dict]:
    return [{"tsym": tsym, "side": "BUY", "qty": 65, "price": 150.0, "order_id": "1"},
            {"tsym": tsym, "side": "SELL", "qty": 65, "price": 180.0, "order_id": "2"}]


def test_each_account_is_compared_with_its_own_trades(tmp_db, both):
    traded(tmp_db, "og", "NIFTY17NOV2625500CE")
    traded(tmp_db, "trishul", "RELIANCE-EQ")
    books = {(): fills("NIFTY17NOV2625500CE"), ("trishul",): fills("RELIANCE-EQ")}
    r = close_check.run(tmp_db, DAY, angel=lambda db, day, *own: {"ok": True, "fills": books[own], "positions": []})
    assert (r["status"], r["independent"], r["findings"]) == ("ok", True, [])
    assert [f["tsym"] for f in tmp_db.kv_get(f"angel:fills:{DAY}")] == ["NIFTY17NOV2625500CE"] * 2 + ["RELIANCE-EQ"] * 2
    # What is wrong on one account is said with whose it is
    books["trishul",] = []
    r = close_check.run(tmp_db, DAY, angel=lambda db, day, *own: {"ok": True, "fills": books[own], "positions": []})
    assert [f["text"] for f in r["findings"]] == ["Trishul's own account: the desk recorded a trade in RELIANCE-EQ but "
                                                  "Angel's trade book has no fill for it"]


def test_one_account_that_does_not_answer_is_not_passed_as_clean(tmp_db, both):
    traded(tmp_db, "og", "NIFTY17NOV2625500CE")
    traded(tmp_db, "trishul", "RELIANCE-EQ")
    for silent in ((), ("trishul",)):
        r = close_check.run(tmp_db, DAY, angel=lambda db, day, *own, silent=silent: {"ok": False, "reason": "no answer"} if own == silent
                            else {"ok": True, "fills": fills("RELIANCE-EQ" if own else "NIFTY17NOV2625500CE"), "positions": []})
        assert (r["status"], r["independent"], [f["kind"] for f in r["findings"]]) == ("check", False, ["angel_unread"])
        assert r["findings"][0]["text"].startswith("Trishul's own account: " if silent else "Angel's books were not read")


def test_an_own_account_is_checked_also_when_the_server_has_no_login(tmp_db, monkeypatch):
    for k in SERVER:
        monkeypatch.delenv(k, raising=False)
    for k, v in OWN.items():
        monkeypatch.setenv(k, v)
    traded(tmp_db, "trishul", "RELIANCE-EQ")
    asked = []
    r = close_check.run(tmp_db, DAY, angel=lambda db, day, *own: asked.append(own) or {"ok": True, "fills": fills("RELIANCE-EQ"), "positions": []})
    assert asked == [("trishul",)] and r["status"] == "ok"


def test_angel_is_asked_with_the_login_of_that_account(tmp_db, both, monkeypatch):
    ran = []

    def run(cmd, **kw):
        ran.append((angel(kw["env"]), "--no-candles" in cmd))
        Path(cmd[cmd.index("--out") + 1]).write_text('{"ok": true}')
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(close_check.subprocess, "run", run)
    assert close_check.ask_angel(tmp_db, DAY)["ok"] and close_check.ask_angel(tmp_db, DAY, "trishul")["ok"]
    assert ran == [(SERVER, False), ({**TRISHUL, "ANGEL_PUBLIC_IP": SERVER["ANGEL_PUBLIC_IP"]}, True)]
    monkeypatch.setenv("ANGEL_PASSWORD__TRISHUL", "")
    assert "ANGEL_PASSWORD__TRISHUL missing" in close_check.ask_angel(tmp_db, DAY, "trishul")["reason"] and len(ran) == 2


# ── saving it ────────────────────────────────────────────────────────────────

def written_in(login: dict) -> str:
    return "\n".join(f'if not os.environ.get("{k}", "").strip(): os.environ["{k}"] = "{v}"' for k, v in login.items())


@pytest.fixture
def files(tmp_path):
    """The settings with the server's login, and a desk with Ganesh Kavach and, newer, Trishul."""
    env, db = tmp_path / "meridian.env", tmp_path / "m.db"
    env.write_text("# settings\nMERIDIAN_PASSWORD_HASH=abc\n" + "".join(f"{k}={v}\n" for k, v in SERVER.items()))
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE algos (id TEXT PRIMARY KEY, kind TEXT)")
    con.execute("CREATE TABLE algo_versions (id INTEGER PRIMARY KEY, algo_id TEXT, version INT, source TEXT)")
    con.executemany("INSERT INTO algos VALUES (?, ?)", [("gk50k", "builtin"), ("og", "uploaded"), ("trishul", "uploaded")])
    con.executemany("INSERT INTO algo_versions(algo_id, version, source) VALUES (?, ?, ?)",
                    [("og", 25, written_in({k: SERVER[k] for k in sac.KEYS})), ("trishul", 2, written_in(TRISHUL))])
    con.commit()
    con.close()
    return env, ["--env", str(env), "--db", str(db), "--no-restart"]


@pytest.mark.parametrize("way", ["typed", "from its file"])
def test_saving_one_programs_login_leaves_every_other_line(files, capsys, monkeypatch, way):
    env, args = files
    before = env.read_text().splitlines()
    typed = iter(TRISHUL[k] for k in sac.KEYS)
    monkeypatch.setattr(sac.getpass, "getpass", lambda prompt: next(typed))
    assert sac.main(["--for", "trishul", *(["--from-program"] if way != "typed" else []), *args]) == 0
    after = env.read_text().splitlines()
    assert after == [*before, *(f"{k}__TRISHUL={v}" for k, v in TRISHUL.items())]
    out = "".join(capsys.readouterr())
    assert not [v for v in {**SERVER, **TRISHUL}.values() if v in out] and "for trishul alone" in out
    # And it is what the program is then given
    settings = dict(line.split("=", 1) for line in after if "=" in line)
    assert child_env.own_login("trishul", settings) == TRISHUL and child_env.own_login("og", settings) == {}


def test_a_name_that_is_not_on_the_desk_is_refused(files, capsys):
    env, args = files
    before = env.read_text()
    assert sac.main(["--for", "trishool", *args]) == 1
    assert "There is no program 'trishool' on the desk. There is: og, trishul." in capsys.readouterr().err
    assert env.read_text() == before


def test_the_servers_login_is_not_taken_from_the_newest_program_when_two_have_different_ones(files, capsys):
    """It took the newest: with Trishul uploaded last, every program would have started on Trishul's account."""
    env, args = files
    before = env.read_text()
    assert sac.main(["--from-program", *args]) == 1
    said = capsys.readouterr().err
    assert "og, trishul" in said and not [v for v in {**SERVER, **TRISHUL}.values() if v in said]
    assert env.read_text() == before
