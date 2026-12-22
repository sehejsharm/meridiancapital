"""Early signs that the strategy is going wrong, and the program's own results apart from hand-closed trades.

Figures are worked by hand in the comments.
"""

from __future__ import annotations

from datetime import datetime

import pytest

from app import desk_metrics, early_signs, upkeep
from shared.db import snapshot_key
from tests.test_desk import auth, client  # noqa: F401 - the API fixtures


def t(net, reason="TRAIL", lots=1, mode="live", day="2026-11-10"):
    return {"mode": mode, "net": net, "reason": reason, "lots": lots, "session_date": day,
            "entry_ts": f"{day}T11:02:00", "exit_ts": f"{day}T13:40:00"}


def state(signs, key):
    return next(s["state"] for s in signs if s["key"] == key)


def test_a_trade_a_person_closed_is_counted_apart():
    c = early_signs.closers([t(1000), t(-600, "SL@EXCH"), t(400, "EOD", lots=2), t(900, "STOPPED"), t(50, "MANUAL"),
                             t(-200, "OUTSIDE"), t(9999, mode="paper")])
    # Program: 1000 - 600 + 400 = 800 over three; per lot (1000 - 600 + 200) / 3 = 200; PF 1400 / 600.
    assert (c["program"]["trades"], c["program"]["net"], c["program"]["average_per_lot"]) == (3, 800.0, 200.0)
    assert c["program"]["profit_factor"] == pytest.approx(2.3333, abs=1e-4)
    # By hand: 900 + 50 - 200 = 750 over three, 250 each.
    assert (c["hand"]["trades"], c["hand"]["net"], c["hand"]["average_per_lot"]) == (3, 750.0, 250.0)


@pytest.mark.parametrize("trades, wanted", [
    ([t(-10)] * 59, "waiting"),                              # not enough to say anything
    ([t(-10)] * 60, "watch"),
    ([t(-100)] * 40 + [t(10)] * 60, "ok"),                   # only the last sixty count
    ([t(-10, lots=2)] * 30 + [t(6)] * 30, "ok"),             # a lot: 30 x -5 + 30 x 6 = +30, not 30 x -10 + 180
])
def test_the_average_of_the_last_sixty_trades(trades, wanted):
    assert state(early_signs.signs(trades, None, None, []), "average") == wanted


@pytest.mark.parametrize("dd, vix, per_unit, wanted", [
    (19.9, 12.1, -0.99, ("ok", "ok", "ok")),
    (20.0, 12.0, -1.0, ("watch", "watch", "watch")),
    (-25.0, 9.5, -3.0, ("watch", "watch", "watch")),         # a drawdown is one whatever its sign
    (None, None, None, ("waiting", "waiting", "waiting")),
])
def test_drawdown_quiet_market_and_slippage(dd, vix, per_unit, wanted):
    fills = [{"per_unit": per_unit}] * 6 if per_unit is not None else [{"per_unit": -9.0}] * 4
    signs = early_signs.signs([], dd, vix, fills)
    assert tuple(state(signs, k) for k in ("drawdown", "quiet", "slippage")) == wanted


@pytest.fixture
def quiet(monkeypatch):
    """India VIX as Yahoo would give it, without asking Yahoo."""
    vix = {"2026-11-10": 11.4}
    monkeypatch.setattr(desk_metrics, "daily_closes", lambda sym="", fetch=None, ttl=0: dict(vix))
    return vix


def test_a_sign_is_sent_when_it_appears_and_not_every_day(tmp_db, quiet):
    sent = []
    u = upkeep.Upkeep(tmp_db, sender=lambda *a: sent.append(a) or {})
    assert u.early_signs(datetime(2026, 11, 10, 15, 30)) is None, "before the close"
    assert u.early_signs(datetime(2026, 11, 10, 15, 40)) == ["quiet"]
    assert u.early_signs(datetime(2026, 11, 10, 15, 50)) is None, "once a day"
    assert u.early_signs(datetime(2026, 11, 11, 15, 40)) == [], "still there: not said again"
    quiet["2026-11-12"] = 13.0
    assert u.early_signs(datetime(2026, 11, 12, 15, 40)) == []
    quiet["2026-11-13"] = 11.9
    assert u.early_signs(datetime(2026, 11, 13, 15, 40)) == [], "it came and went within days"
    quiet["2026-11-16"] = 14.0
    assert u.early_signs(datetime(2026, 11, 16, 15, 40)) == []
    quiet["2026-11-26"] = 11.0
    assert u.early_signs(datetime(2026, 11, 26, 15, 40)) == ["quiet"], "back after a real absence"
    assert [a[2:] for a in sent] == [("early_sign", "warn")] * 2 and "Nothing was changed." in sent[0][1]
    assert u.early_signs(datetime(2026, 11, 28, 15, 40)) is None, "a Saturday"


def test_the_page_is_served_from_what_is_recorded(client, auth, quiet):  # noqa: F811
    from app.deps import ctx
    from tests.test_upkeep import trade

    db = ctx().db
    db.upsert_algo("og", "ganesh kavach")
    trade(db)                                                # 150 -> 180 on 65, 70 charges: +1,880
    db.kv_set(snapshot_key("og"), {"account": {"drawdown_pct": 21.5}})
    body = client.get("/api/desk/early-signs", headers=auth).json()
    assert state(body["signs"], "drawdown") == "watch" and state(body["signs"], "average") == "waiting"
    assert body["closers"]["program"]["trades"] == 1 and body["closers"]["program"]["net"] == 1880.0
    assert client.get("/api/desk/early-signs").status_code == 401
