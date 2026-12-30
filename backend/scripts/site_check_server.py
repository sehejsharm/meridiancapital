"""A throwaway API with a little made-up desk data, for the all-pages check in CI.

    python scripts/site_check_server.py <empty data dir>      # serves on 127.0.0.1:8090
    python scripts/site_check_server.py <that dir> --approve <code>      # lets in the browser that shows this code

Not for production: the password is fixed and public ("site-check"), nothing
trades, and the data directory is whatever empty folder it is given. It talks to
no broker. The figures are invented and exist only so every page has something
to draw.

Fund accounting demo (docs/FUND_ACCOUNTING.md), all made up: "Demo Fund I" holding
the "check" algorithm, with sixty days of invented equity before today, three
investors (one the fee-exempt house), commitments, calls (one of them overdue),
contributions, a redemption and two update letters. Demo credentials, public and
valid only against this local throwaway server:

* investor portal sign-in: username "demo.investor", password "site-check-investor",
  authenticator seed DEMO_TOTP_SECRET below (base32; any TOTP library makes the
  6-digit code, e.g. pyotp or otplib). Each code is accepted once: a second sign-in
  within the same 30 seconds needs the next step's code.
* an unused invite code for the activation pages: DEMO_INVITE_CODE below (for
  "Demo Investor B"; single use, valid 72 hours from the server's start).
"""
import os
from collections import namedtuple
import sys

data = sys.argv[1]
os.makedirs(data, exist_ok=True)
os.environ.update(MERIDIAN_DATA_DIR=data, MERIDIAN_DB_PATH=os.path.join(data, "site-check.db"),
                  MERIDIAN_JWT_SECRET="site-check-" + "x" * 40, MERIDIAN_AUTOSTART="0", MERIDIAN_TRADING_MODE="paper",
                  MERIDIAN_CORS_ORIGINS="http://127.0.0.1:3100")
# The API answers nothing without the relay secret; the dashboard under test holds the same one.
# No outside calls: the index chart comes from recorded bars only, not Yahoo, so a runner that
# can reach Yahoo and one that cannot draw the same desk.
os.environ["MERIDIAN_MARKETDATA_PUBLIC_FALLBACK"] = "0"
os.environ.setdefault("MERIDIAN_RELAY_SECRET", "site-check-relay-" + "r" * 32)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

if sys.argv[2:3] == ["--approve"]:
    from app import devices
    from shared.db import Database

    try:
        who = devices.approve_by_code(Database(os.environ["MERIDIAN_DB_PATH"]), " ".join(sys.argv[3:]), by="console", via="site check")
    except devices.DeviceError as e:
        sys.exit(f"not approved: {e}")
    print(f"approved: {who['label']}. Its sign-in page goes on by itself within a few seconds")
    sys.exit()

from app.config import settings  # noqa: E402
from app.security import hash_password  # noqa: E402

settings.password_hash = hash_password("site-check", rounds=1000)

from app import health, research  # noqa: E402

# A fixed, healthy machine, so the pages (the desk's health strip, the journal, Reliability)
# look the same on a crowded laptop, this container and a CI runner. The real readings and
# their warnings are covered by the backend tests (tests/test_upkeep.py).
# The metrics page's market comparison reads Yahoo's daily index series directly: refuse it here too,
# so a runner that can reach Yahoo and one that cannot draw the same page.
from app import desk_metrics  # noqa: E402


def _no_outside_calls(url: str) -> bytes:
    raise OSError("the site check makes no outside calls")


desk_metrics._fetch = _no_outside_calls
_Usage = namedtuple("_Usage", "total used free")
health._load = lambda: [0.25, 0.25, 0.25]
health._rss_mb = lambda: 180.0
health._meminfo = lambda: {"total_mb": 4096.0, "available_mb": 3072.0, "used_mb": 1024.0, "used_fraction": 0.25,
                           "swap_total_mb": 0.0, "swap_used_mb": 0.0, "swap_used_fraction": 0.0}
health.shutil = type("FixedDisk", (), {"disk_usage": staticmethod(
    lambda _path: _Usage(total=100 * 1024 ** 3, used=40 * 1024 ** 3, free=60 * 1024 ** 3))})
from engine.clock import now_ist  # noqa: E402
from shared.db import Database  # noqa: E402

db = Database(os.environ["MERIDIAN_DB_PATH"])
# The browser check signs in from this device (scripts/site-check.cjs), approved
# up front as an operator would approve it from Controls.
from app import devices  # noqa: E402

devices.approve_secret(db, "site-check-device-" + "c" * 32, "Site check", "127.0.0.1", by="site-check", via="site check")
db.upsert_algo("check", "site check program")
vid = db.add_version("check", "import sys\nMIN_DTE, MAX_DTE = 2, 6\nif __name__ == '__main__':\n    live = '--live' in sys.argv or '--paper' in sys.argv\n",
                     "0" * 64, "site-check")
db.set_algo_fields("check", active_version=vid)

# ── fund accounting demo (made-up figures; see the docstring) ────────────────
DEMO_TOTP_SECRET = "MERIDIANSITECHECKDEMOTOTP234567A"
DEMO_INVESTOR = ("demo.investor", "site-check-investor")
DEMO_INVITE_CODE = "MC-DEMS-STEC-HECK-NVTE"


def _sample(db, at: str, equity: float, peak: float, day_pl: float, spot: float | None = None) -> None:
    """One account value, stamped with its own time. Stamped with the clock's, a server started near 10:30 gave the
    trade below its Greeks and one started later did not, and the reference pictures failed for that hour."""
    db.add_equity_sample(at[:10], equity, 0.0, peak, day_pl, algo_id="check", spot=spot)
    with db.conn() as c:
        c.execute("UPDATE equity_samples SET ts = ? WHERE id = (SELECT MAX(id) FROM equity_samples)", (at,))


def _seed_fund(db) -> None:
    import secrets
    import time
    from datetime import timedelta as _td
    from decimal import Decimal

    from app.fund import investors, models

    models.ensure(db)
    today = now_ist().date()
    days = [d for d in ((today - _td(days=k)) for k in range(60, 0, -1)) if d.weekday() < 5]
    rets = [0.004 * ((k * 7919) % 11 - 4.2) / 4 for k in range(len(days))]     # a fixed, made-up walk
    redeem_day, redeem_amt = days[-14], 2_000.0
    closes = [0.0] * len(days)
    closes[-1] = 50_000.0                      # today's marks (below) open at 50,000
    for i in range(len(days) - 1, 0, -1):
        out = redeem_amt if days[i] == redeem_day else 0.0
        closes[i - 1] = round((closes[i] + out) / (1 + rets[i]), 2)
    opening = round(closes[0] / (1 + rets[0]), 2)
    prev = opening
    for d, c in zip(days, closes):
        _sample(db, f"{d}T09:15:00", prev, prev, 0.0)
        _sample(db, f"{d}T15:29:00", c, max(prev, c), round(c - prev, 2))
        prev = c
    inception = days[0].isoformat()
    f = models.create_fund(db, "Demo Fund I", inception, {"crystallization": "quarterly"}, "site-check",
                           notes="made up for the site check")
    models.add_algo(db, f["id"], "check", "site-check")
    kyc_done = {k: {"status": "done"} for k in models.ONBOARDING_KEYS if k != "side_letter"} | \
        {"side_letter": {"status": "na"}}
    house = models.create_investor(db, "site-check", "Demo House", type="company", status="active", fee_exempt=True,
                                   contact={"email": "house@example.invalid"}, onboarding=kyc_done)
    a = models.create_investor(db, "site-check", "Demo Investor A", type="individual", status="active",
                               contact={"email": "a@example.invalid", "phone": "+91 90000 00000"},
                               onboarding=kyc_done | {"risk_profile": {"status": "done",
                                                                       "expires": (today + _td(days=20)).isoformat()}})
    b = models.create_investor(db, "site-check", "Demo Investor B", type="HUF", status="onboarding")
    total = Decimal(str(opening))
    shares = {house["id"]: (total * Decimal("0.25")).quantize(Decimal("0.01")),
              b["id"]: (total * Decimal("0.30")).quantize(Decimal("0.01"))}
    shares[a["id"]] = total - sum(shares.values())
    for iid, amt in shares.items():
        models.add_commitment(db, iid, f["id"], amt * 2, inception, "site-check")
        models.insert_transaction(db, f["id"], iid, "call", amt, inception, "first close", None, "site-check")
        models.insert_transaction(db, f["id"], iid, "contribution", amt, inception, "first close", None, "site-check")
    models.insert_transaction(db, f["id"], b["id"], "redemption", Decimal(str(redeem_amt)), redeem_day.isoformat(),
                              "partial redemption", None, "site-check")
    models.insert_transaction(db, f["id"], b["id"], "call", Decimal("5000.00"), days[-25].isoformat(),
                              "second call (overdue)", None, "site-check")
    models.insert_transaction(db, f["id"], a["id"], "call", Decimal("4000.00"), days[-3].isoformat(),
                              "second call", None, "site-check")
    models.add_update(db, "Quarterly letter", "Dear investors,\n\nMade-up text for the site check: the fund traded "
                      "as planned this quarter.\n\nMeridian Capital", f["id"], days[-5].isoformat(), "site-check",
                      status="published")
    models.add_update(db, "Holiday calendar", "Made-up text: the desk is closed on exchange holidays.", None,
                      days[-2].isoformat(), "site-check", status="published")
    models.add_update(db, "Draft: next quarter", "Made-up draft waiting for compliance approval.", None,
                      days[-1].isoformat(), "site-check")
    # A test investor in a test fund: visible with a TEST badge, never in any total.
    models.create_fund(db, "Demo Test Fund", inception, None, "site-check", notes="test data", is_test=True)
    models.create_investor(db, "site-check", "Demo Test Investor", is_test=True)
    now_ms = int(time.time() * 1000)
    with db.conn() as c:
        c.execute("INSERT INTO fund_logins(investor_id, username, password_hash, totp_secret, session_id, created_ms) "
                  "VALUES(?,?,?,?,?,?)", (a["id"], DEMO_INVESTOR[0], hash_password(DEMO_INVESTOR[1], rounds=1000),
                                          DEMO_TOTP_SECRET, secrets.token_hex(12), now_ms))
        c.execute("INSERT INTO fund_invites(investor_id, code_hash, created_ms, expires_ms, created_by) "
                  "VALUES(?,?,?,?,?)", (b["id"], investors._code_hash(DEMO_INVITE_CODE), now_ms,
                                        now_ms + investors.INVITE_TTL_MS, "site-check"))


# Before the check algorithm's own marks below, so today's marks stay the latest it wrote.
_seed_fund(db)
day = now_ist().date().isoformat()
TSYM = "NIFTY-CHECK-25500CE"
rec, t = research.TickRecorder(db), 1000.0
for hms, prem, peak, stop in (("10:30:05", 150.5, 0.3, 82.5), ("10:31:02", 158.0, 5.3, 82.5), ("10:32:30", 181.0, 20.7, 151.0),
                              ("10:33:10", 190.0, 26.7, 160.0), ("10:34:15", 159.0, 26.7, 160.0)):
    t += 40
    rec.record("check", {"ts": f"{day}T{hms}", "signal": {"spot": 25510.0}, "position": {
        "tsym": TSYM, "side": "CE", "strike": 25500, "expiry": day, "opened_ts": f"{day}T10:30:00",
        "entry_premium": 150.0, "live_premium": prem, "peak_pct": peak, "stop_price": stop, "qty": 65}}, "live", t)
# On real money, like the account whose balances stand around it: a trade on paper has no place on that account's chart.
trade_id = db.add_trade({"entry_ts": f"{day}T10:30:00", "exit_ts": f"{day}T10:34:20", "session_date": day, "mode": "live",
                         "side": "CE", "strike": 25500, "expiry": day, "tsym": TSYM, "lots": 1, "qty": 65,
                         "entry_prem": 150.0, "exit_prem": 158.0, "gross": 520.0, "charges": 70.0, "net": 450.0,
                         "reason": "TRAIL", "peak_pct": 26.7, "hold_min": 4, "algo_id": "check"})
for k in range(6):
    _sample(db, f"{day}T10:3{k}:00", 50000.0 + 75 * k, 50000.0 + 75 * k, 75.0 * k, spot=25500.0 + k)
db.add_event("ok", "[10:30:01] ENTER BUY CE 25500 (ITM) x1 lot @ 150.00", source="program", algo_id="check")
with open(os.path.join(data, "trade_id"), "w", encoding="utf-8") as fh:
    fh.write(str(trade_id))

# A made-up option chain and an hour of its minute snapshots, so the option-flow and liquidity
# panels draw (and are checked at phone width) instead of showing "no chain".
from datetime import timedelta  # noqa: E402

from app import chain_flow  # noqa: E402
from engine.market_feed import K_CHAIN  # noqa: E402


def _chain(ts, frac):
    spot, rows = 25327.4, []
    for k in range(24950, 25701, 50):
        w = 2.718 ** (-((k - spot) / 220) ** 2)
        side = lambda tok, p, v, o: {"tsym": tok, "token": tok, "ltp": round(p, 2), "volume": int(v), "oi": int(o),  # noqa: E731
                                     "bid": round(p * 0.995, 2), "ask": round(p * 1.005, 2), "iv": 12.0, "delta": 0.5}
        ce = max(2.0, spot - k + 90 * w) if k < spot else max(2.0, 90 * w)
        pe = max(2.0, k - spot + 90 * w) if k > spot else max(2.0, 90 * w)
        rows.append({"strike": k, "ce": side(f"C{k}", ce * (1 + 0.04 * frac), (2e7 * w + 1e6) * frac, 3e7 * (0.4 + w)),
                     "pe": side(f"P{k}", pe * (1 - 0.03 * frac), (1.7e7 * w + 1e6) * frac, 3e7 * (0.4 + w))})
    return {"ts": ts.isoformat(timespec="seconds"), "spot": spot, "expiry": "2026-11-24", "dte": 3, "atm": 25350,
            "lot": 65, "highlight": None, "rows": rows, "model": "made up for the site check"}


_now = now_ist().replace(tzinfo=None, microsecond=0)
for _m in range(60, 0, -1):
    chain_flow.record(db, _chain(_now - timedelta(minutes=_m), (61 - _m) / 60))
db.kv_set(K_CHAIN, _chain(_now, 1.0))
chain_flow.record(db, _chain(_now, 1.0))

import uvicorn  # noqa: E402

uvicorn.run("app.main:app", host="127.0.0.1", port=int(os.environ.get("SITE_CHECK_PORT", "8090")), log_level="warning")
