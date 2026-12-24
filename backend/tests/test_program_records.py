"""What a standalone program leaves behind reaches the desk, and only that.

* Its once-a-minute status board stays out of the journal: logged line by line
  it was 1,900 of a day's 2,000 rows, and its "N REJECTED by Angel" counter
  was filed as an error every minute.
* Its own trade log reaches the blotter and reports, once per trade.
* With nothing running, the desk shows the last snapshot recorded, every card
  keeps its last figures, and the equity chart shows the last session.
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path

import pytest

from app.program_output import ProgramOutput
from app.program_status import compact_snapshot, live_snapshot_key
from app.program_trades import STILL_SEC, TradeLogs, read_rows, read_trade_log, tsym_for
from engine.clock import now_ist
from shared.db import K_SNAPSHOT, snapshot_key

# One board exactly as the operator's script prints it (colour codes removed).
BOARD = """
════════════════════════════════════════════════════════════════
  गणेश कवच  ·  GANESH KAVACH 50K  ·  Config #5 v3
  2026-09-30 14:42:32 IST      IN POSITION
════════════════════════════════════════════════════════════════
  Equity                Rs 43,006.57  (start cash + Angel day P&L)
  Day P&L               Rs -5,700.50  (Angel position book, before charges)
  Angel API             8,262 calls | 6/40 per min | 2358 self-throttled | 121 REJECTED by Angel
  ────────────────────────────────────────────────────────────
  NIFTY spot            22,610.4
  POSITION              CE 22700 (ITM) x1 lot = 65 qty
════════════════════════════════════════════════════════════════
""".strip("\n").split("\n")

REAL = [
    "[14:42:59] exchange STOP filled 65 of 65 on NIFTY06OCT2622700CE @ 111.45 — cancelling the other exit order first",
    "[14:43:05] EXIT SL@EXCH  CE 22700 x65  202.70->111.45  P&L Rs -5931.250",
]

IP_WARNING = [
    "================================================================",
    " IP MISMATCH — orders will be rejected by Angel (AG7002)",
    "================================================================",
    "   code says PUBLIC_IP = 130.210.12.190",
    "   real IP right now   = 137.23.55.120",
]


def run(lines):
    out = ProgramOutput(db=None, fleet=None)
    kept = []
    for line in lines:
        if line.strip():
            kept.extend(out._filter("og", line.strip()))
    return kept


def test_the_status_board_stays_out_of_the_journal():
    assert run(BOARD + REAL + BOARD + REAL) == REAL + REAL


def test_reading_that_starts_inside_a_board_rejoins_it():
    # After an API restart the follower can start part way through a board.
    mid_header = BOARD[2:]           # from the timestamp line on
    mid_body = BOARD[5:]             # from the body on: its lines leak once, then it resyncs
    assert run(mid_header + REAL + BOARD + REAL) == REAL + REAL
    leaked = run(mid_body + REAL + BOARD + REAL)
    assert leaked[-len(REAL):] == REAL and all(r in leaked for r in REAL)
    assert "Equity" not in " ".join(leaked[len(BOARD[5:]):]), "back in step after one board"


def test_other_framed_messages_are_never_swallowed():
    # The script's IP warning is framed with "=", not the board's "═".
    assert run(IP_WARNING + REAL) == [line.strip() for line in IP_WARNING] + REAL


def test_a_border_alone_does_not_hide_what_follows():
    lone = ["═" * 64] + REAL + ["more", "and more"]
    assert run(lone) == REAL + ["more", "and more"]


# ── the program's own trade log ──────────────────────────────────────────────
HEADER = ("entry_ts,exit_ts,view,right,strike,expiry,lots,qty,entry_prem,exit_prem,spot_entry,"
          "spot_exit,peak_pct,gross,charges,net,reason,hold_min,equity")
ROWS = [
    "2026-09-29T11:12,2026-09-29 15:10,P,PE,22650,2026-10-06,1,65,180.0,170.65,22640.2,22612.0,"
    "8.0,-607.75,61.2,-668.95,EOD,238.0,48269.21",
    "2026-09-30T10:22,2026-09-30 14:43,C,CE,22700,2026-10-06,1,65,202.7,111.45,22655.0,22560.4,"
    "1.5,-5931.25,67.0468,-5998.2968,SL@EXCH,261.0,42315.32",
]


def write_log(folder: Path, name: str, rows) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / name
    p.write_text(HEADER + "\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return p


def test_the_trade_log_reads_into_the_blotters_shape(tmp_path):
    trades = read_trade_log(write_log(tmp_path, "gk50k_trades.csv", ROWS))
    assert len(trades) == 2
    t = trades[1]
    assert t["session_date"] == "2026-09-30" and t["mode"] == "live"
    assert t["side"] == "CE" and t["strike"] == 22700 and t["qty"] == 65
    assert t["tsym"] == "NIFTY06OCT2622700CE"
    assert t["net"] == pytest.approx(-5998.2968) and t["reason"] == "SL@EXCH"
    paper = read_trade_log(write_log(tmp_path, "gk50k_paper_trades.csv", ROWS[:1]))
    assert paper[0]["mode"] == "paper"


def test_each_trade_is_recorded_once(tmp_db, tmp_path):
    logs = TradeLogs(tmp_db)
    path = write_log(tmp_path, "gk50k_trades.csv", ROWS[:1])
    assert logs.ingest("og", tmp_path) == 1
    assert logs.ingest("og", tmp_path) == 0, "an unchanged file is not re-read"
    path.write_text(HEADER + "\n" + "\n".join(ROWS) + "\n", encoding="utf-8")
    assert logs.ingest("og", tmp_path) == 1, "only the new trade is added"
    assert TradeLogs(tmp_db).ingest("og", tmp_path) == 0, "a fresh follower adds nothing twice"
    rows = tmp_db.trades(algo_id="og")
    assert [r["reason"] for r in rows] == ["SL@EXCH", "EOD"]
    assert sum(r["net"] for r in rows) == pytest.approx(-6667.2468)


def _run(db, mode: str, start: str, stop: str | None, algo_id: str = "og") -> None:
    with db.conn() as c:
        c.execute("INSERT INTO engine_runs(started_ts, stopped_ts, pid, mode, trigger, algo_id) VALUES(?,?,?,?,?,?)",
                  (start, stop, 1, mode, "manual:op", algo_id))


@pytest.mark.parametrize("stop", ["2026-09-29T15:20:00", None], ids=["run over", "still running"])
def test_a_simulated_trade_is_never_booked_as_real_money(tmp_db, tmp_path, stop):
    """Only the file's name decided. A program started on paper that wrote gk50k_trades.csv had its simulated
    profit booked as real money for good: in the blotter, the reports and the tax sheet."""
    _run(tmp_db, "paper", "2026-09-29T09:05:00", stop)
    if stop:
        _run(tmp_db, "live", "2026-09-30T09:05:00", "2026-09-30T15:20:00")
    write_log(tmp_path, "gk50k_trades.csv", ROWS if stop else ROWS[:1])
    assert TradeLogs(tmp_db).ingest("og", tmp_path) == (2 if stop else 1)
    assert [r["mode"] for r in tmp_db.trades(algo_id="og")] == (["live", "paper"] if stop else ["paper"])
    said = [e["message"] for e in tmp_db.events(limit=5) if e["level"] == "warn"]
    assert len(said) == 1 and "1 trade in gk50k_trades.csv booked as paper" in said[0]
    assert TradeLogs(tmp_db).ingest("og", tmp_path) == 0, "nor booked again when the file is read afresh"


def test_the_files_name_decides_when_no_run_is_on_record(tmp_db, tmp_path):
    _run(tmp_db, "paper", "2026-09-29T09:05:00", "2026-09-29T10:00:00")            # over before the trade
    _run(tmp_db, "paper", "2026-09-29T09:05:00", None, algo_id="another")
    write_log(tmp_path, "gk50k_trades.csv", ROWS)
    TradeLogs(tmp_db).ingest("og", tmp_path)
    assert {r["mode"] for r in tmp_db.trades(algo_id="og")} == {"live"}


def test_a_trade_already_booked_the_old_way_is_not_booked_twice(tmp_db, tmp_path):
    write_log(tmp_path, "gk50k_trades.csv", ROWS[:1])
    TradeLogs(tmp_db).ingest("og", tmp_path)
    _run(tmp_db, "paper", "2026-09-29T09:05:00", "2026-09-29T15:20:00")
    assert TradeLogs(tmp_db).ingest("og", tmp_path) == 0
    assert [r["mode"] for r in tmp_db.trades(algo_id="og")] == ["live"], "a trade on record is never changed"


def test_junk_in_the_trade_log_is_skipped(tmp_path):
    p = write_log(tmp_path, "gk50k_trades.csv", ["", "garbage,row", ROWS[0]])
    assert len(read_trade_log(p)) == 1
    assert tsym_for(None, "CE", "2026-10-06") is None
    assert tsym_for(22700, "CE", "not a date") == "NIFTY 22700 CE"


def _said(db) -> list[str]:
    return [e["message"] for e in db.events(limit=50) if e["message"].startswith("Trade log:")]


def test_a_figure_that_cannot_be_read_costs_no_other_trade(tmp_db, tmp_path):
    """One strike too large to store used to keep every trade of its log out of the blotter, with a warning every
    two seconds; an infinite result was added into the totals."""
    odd = [ROWS[0].replace(",22650,", ",1e30,").replace("T11:12", "T11:30"),
           ROWS[0].replace(",-668.95,", ",inf,").replace("T11:12", "T11:45"),
           ROWS[0].replace(",-668.95,", ",1e308,").replace("T11:12", "T11:50")]
    write_log(tmp_path, "gk50k_trades.csv", [ROWS[0], *odd, ROWS[1]])
    logs = TradeLogs(tmp_db)
    assert [logs.ingest("og", tmp_path) for _ in range(3)] == [5, 0, 0]
    by_entry = {t["entry_ts"][11:]: t for t in tmp_db.trades(algo_id="og")}
    assert by_entry["11:30"]["strike"] is None and by_entry["11:30"]["net"] == pytest.approx(-668.95)
    assert by_entry["11:45"]["net"] is None and by_entry["11:45"]["gross"] == pytest.approx(-607.75)
    assert by_entry["11:50"]["net"] is None
    assert sorted(_said(tmp_db)) == [
        "Trade log: line 3 of gk50k_trades.csv: strike cannot be read, so the blotter shows the trade without it. "
        "Compare that day with Angel One",
        *(f"Trade log: line {n} of gk50k_trades.csv: net cannot be read, so the blotter shows the trade without it. "
          "Compare that day with Angel One" for n in (4, 5))]
    TradeLogs(tmp_db).ingest("og", tmp_path)                       # after a restart every log is read again
    assert len(_said(tmp_db)) == 3, "said once"


def test_a_row_without_a_readable_time_is_not_booked(tmp_db, tmp_path):
    """It used to be, for good, and the pages that place trades in time answered with an error from then on."""
    rows = [ROWS[0].replace("2026-09-29T11:12", "29 Sep 2026 11:12"), ROWS[1]]
    write_log(tmp_path, "gk50k_paper_trades.csv", rows)
    assert TradeLogs(tmp_db).ingest("og", tmp_path) == 1
    assert _said(tmp_db) == ["Trade log: line 2 of gk50k_paper_trades.csv has no readable entry time "
                             "('29 Sep 2026 11:12'): it is not in the blotter"]


def test_a_row_cut_off_anywhere_costs_only_that_row(tmp_path):
    """A full disk cuts a write short, and the next trade lands on the same line. The two used to be read as one
    trade that never happened, and the second was lost."""
    first, cut, after = (ROWS[0].replace("T11:12", f"T11:{m}").replace(",EOD,", ',"stop, then target",')
                         for m in ("01", "02", "03"))
    path = write_log(tmp_path, "gk50k_trades.csv", [first, cut, after])
    whole = read_trade_log(path)
    assert [t["entry_ts"][-5:] for t in whole] == ["11:01", "11:02", "11:03"]
    for at in range(1, len(cut) + 1):
        path.write_text(f"{HEADER}\n{first}\n{cut[:at]}{after}\n", encoding="utf-8")
        trades, unread, _ = read_rows(path)
        assert trades == [whole[0], whole[2]], cut[:at]
        assert len(unread) == 1 and unread[0].startswith("line 3 of gk50k_trades.csv"), cut[:at]


def test_the_last_line_is_left_until_it_is_whole(tmp_db, tmp_path):
    """Half a row read as a trade would be booked for good."""
    path = write_log(tmp_path, "gk50k_trades.csv", ROWS[:1])
    logs = TradeLogs(tmp_db)
    assert logs.ingest("og", tmp_path) == 1
    with path.open("a", encoding="utf-8") as fh:
        fh.write(ROWS[1][:60])
    assert logs.ingest("og", tmp_path) == 0 and not _said(tmp_db)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(ROWS[1][60:] + "\n")
    assert logs.ingest("og", tmp_path) == 1
    assert tmp_db.trades(algo_id="og")[0]["net"] == pytest.approx(-5998.2968)

    path.write_text(f"{HEADER}\n{ROWS[0]}\n{ROWS[1]}", encoding="utf-8")            # a program that ends no line
    fresh = TradeLogs(tmp_db)
    assert fresh.ingest("other", tmp_path) == 1
    old = path.stat().st_mtime - 2 * STILL_SEC
    os.utime(path, (old, old))
    assert fresh.ingest("other", tmp_path) == 1, "nothing more came: it is taken as it is"


def test_columns_added_later_and_odd_bytes_are_no_reason_to_lose_a_trade(tmp_path):
    path = write_log(tmp_path, "gk50k_trades.csv", [ROWS[0] + ",extra,2026-09-29 15:10", "entry_ts,exit_ts", ROWS[1]])
    assert read_rows(path) == (read_trade_log(write_log(tmp_path, "plain_trades.csv", ROWS)), [], False)
    path.write_bytes(path.read_bytes().replace(b"EOD", b"E\xffD") + b"\0" * 40)
    assert [t["net"] for t in read_trade_log(path)] == [pytest.approx(-668.95), pytest.approx(-5998.2968)]


def test_a_log_that_cannot_be_opened_is_said_once(tmp_db, tmp_path, monkeypatch):
    """The logs are looked at every two seconds."""
    from app import program_output, program_trades

    tmp_db.upsert_algo("og", "og", kind="uploaded")
    write_log(tmp_path, "gk50k_trades.csv", ROWS)
    monkeypatch.setattr(program_output.programs, "program_path", lambda _id: tmp_path / "og.py")
    real = program_trades.read_rows

    def denied(*_a, **_k):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(program_trades, "read_rows", denied)
    out = ProgramOutput(tmp_db, None)
    for _ in range(5):
        out.ingest_trades()
    assert len([e for e in tmp_db.events(limit=50) if "could not read og's trade log" in e["message"]]) == 1
    monkeypatch.setattr(program_trades, "read_rows", real)
    assert out.ingest_trades() == 2


# ── with nothing running ─────────────────────────────────────────────────────
class _Sup:
    def __init__(self, running, mode="paper"):
        self.state = type("S", (), {"running": running, "mode": mode})()


class _Fleet:
    def __init__(self, sups):
        self._s = sups

    def all(self):
        return self._s


def test_with_nothing_running_the_desk_shows_the_last_recorded_snapshot(tmp_db):
    tmp_db.upsert_algo("og", "og", kind="uploaded")
    tmp_db.kv_set(K_SNAPSHOT, {"ts": "2026-08-01T15:20:00", "engine": {"pid": 1}})
    tmp_db.kv_set(snapshot_key("og"), {"ts": "2026-09-30T15:24:30", "engine": {"pid": 2}})
    stopped = _Fleet({"gk50k": _Sup(False), "og": _Sup(False)})
    assert live_snapshot_key(tmp_db, stopped) == snapshot_key("og")
    # The built-in, once running, still takes the desk.
    assert live_snapshot_key(tmp_db, _Fleet({"gk50k": _Sup(True), "og": _Sup(False)})) == K_SNAPSHOT


def test_the_real_money_algorithm_holds_the_desk_over_a_newer_paper_one(tmp_db):
    """A paper algorithm publishing after the live one used to take the desk's headline,
    so the real-money desk showed a paper account's equity."""
    tmp_db.upsert_algo("og", "og", kind="uploaded")
    tmp_db.upsert_algo("trishul", "trishul", kind="uploaded")
    tmp_db.kv_set(snapshot_key("og"), {"ts": "2026-12-18T13:14:00", "engine": {"pid": 1}})
    tmp_db.kv_set(snapshot_key("trishul"), {"ts": "2026-12-18T13:14:42", "engine": {"pid": 2}})
    both = _Fleet({"og": _Sup(True, "live"), "trishul": _Sup(True, "paper")})
    assert live_snapshot_key(tmp_db, both) == snapshot_key("og")
    # Two on paper: the most recent, as before.
    papers = _Fleet({"og": _Sup(True), "trishul": _Sup(True)})
    assert live_snapshot_key(tmp_db, papers) == snapshot_key("trishul")


def test_a_card_keeps_its_last_figures():
    last = compact_snapshot({
        "ts": "2026-09-30T15:24:30", "engine": {"pid": 9, "mode": "live", "phase": "MARKET CLOSED"},
        "account": {"equity": 42315.32, "day_pl": -5931.25, "day_pl_pct": -12.3, "peak_equity": 51099.16},
        "position": None,
    })
    assert last["account"]["equity"] == 42315.32 and last["position"] is None
    assert last["ts"] == "2026-09-30T15:24:30" and last["mode"] == "live"
    assert compact_snapshot(None) is None and compact_snapshot({"engine": {}}) is None
    json.dumps(last)


def test_the_equity_chart_falls_back_to_the_last_session(tmp_db, monkeypatch):
    from app.routers import data

    yesterday = (now_ist() - timedelta(days=1)).strftime("%Y-%m-%d")
    tmp_db.add_equity_sample(yesterday, 42315.32, -5931.25, 51099.16, -5931.25, algo_id="og")
    assert tmp_db.latest_equity_session() == yesterday

    class Ctx:
        db = tmp_db

    monkeypatch.setattr(data, "ctx", lambda: Ctx)
    # A plain function now (run on a worker thread by FastAPI), so it is called directly.
    out = data.equity(session_date=None, limit=100)
    assert out["recorded"] is True and out["session_date"] == yesterday
    assert out["intraday"][0]["equity"] == 42315.32
    today = data.equity(session_date=now_ist().strftime("%Y-%m-%d"), limit=100)
    assert today["intraday"] == [] and today["recorded"] is False
