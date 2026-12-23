"""Section 5.2: kill switches and circuit breakers under injected faults. Nothing here talks to a broker.

    python -I faults.py <program template with simulation()> <backend dir> <out.json>

Two controls are tested: the order loop of the program template (the live program itself is not in this repository) and
the control plane's risk gate, backend/oms/risk.py, which the uploaded program's orders do not pass through."""
import importlib.util
import inspect
import json
import sys
import tempfile
from datetime import datetime


def load(path: str):
    spec = importlib.util.spec_from_file_location("program_under_test", path)
    m = importlib.util.module_from_spec(spec)
    sys.modules["program_under_test"] = m
    spec.loader.exec_module(m)
    return m


def buys(sim) -> int:
    return len(sim.angel.fills("BUY"))


def program(P) -> dict:
    out = {}

    def case(name: str, before, *, want: str, at: str = "2026-12-18T13:00:00", run: float = 600, after=None, patch=None):
        with tempfile.TemporaryDirectory() as d, P.simulation(d, at=at) as sim:
            old = {k: getattr(P, k) for k in patch or {}}
            for k, v in (patch or {}).items():
                setattr(P, k, v)
            try:
                if before:
                    before(sim)
                sim.run(run)
                res = after(sim) if after else {}
            finally:
                for k, v in old.items():
                    setattr(P, k, v)
            out[name] = dict(want=want, bought=buys(sim), orders=len(sim.angel.asked), **res)

    # 1. loss limits: does the next entry stay blocked?
    def state(**kw):
        def put(sim):
            P.new_day(sim.t.s, sim.clock.now())       # or its first pass would take these for yesterday's figures
            for k, v in kw.items():
                setattr(sim.t.s, k, v)
        return put

    day = "2026-12-18"
    case("control: nothing wrong", None, want="buys once")
    case("daily loss limit reached", state(realised_today=-P.DAILY_LOSS_LIMIT), want="no entry")
    case("weekly loss limit reached", state(realised_week=-P.WEEKLY_LOSS_LIMIT), want="no entry")
    case("losing-streak pause", state(sit_out_day=day), want="no entry")
    case("drawdown from the peak past the limit", state(peak_equity=200_000 / (1 - P.MAX_DRAWDOWN_STOP) + 1000), want="no entry")

    def halt(sim):
        P.CONTROL_FILE.write_text(json.dumps({"entries": "halt"}), encoding="utf-8")
    case("desk halt", halt, want="no entry")

    # 2. an open trade falls past the daily limit in one jump, below the resting stop's limit
    def gap(sim):
        sim.angel.move(80.0)
        sim.run(60)
        return dict(held=sim.angel.held, sold=bool(sim.trades()), reason=(sim.trades() or [{}])[0].get("reason"))
    case("open trade gaps 60% down", None, want="sold within a minute", after=gap, run=60)

    # 3. runaway orders: a signal that never goes away and a broker that refuses everything
    def refuse(sim):
        sim.angel.faults = ["refused"] * 100_000

    def rate(sim):
        a = sim.angel.asked
        return dict(most_in_a_minute=max((sum(1 for y in a if x <= y < x + 60) for x in a), default=0))
    case("every buy refused for an hour", refuse, want="stops trying", run=3600, after=rate)

    def refuse_sales(sim):
        refuse(sim)
        sim.angel.move(120.0)
        sim.run(1800)
        return dict(held=sim.angel.held, **rate(sim))
    case("every sale refused for half an hour", None, want="keeps trying, slowly", run=60, after=refuse_sales)

    # 4. bad market data
    case("no option price at all", lambda s: s.angel.down.update({"ltpData", "getMarketData"}), want="no entry")
    case("no index candles", lambda s: s.angel.down.add("getCandleData"), want="no entry",
         patch=dict(signal_view=lambda closes, now: "CE" if closes else ""))
    case("index candles stop 30 minutes ago", lambda s: setattr(s.angel, "getCandleData", lambda _: {
        "status": True, "data": [[f"2026-12-18T12:{m:02d}:00+05:30", 1, 1, 1, 24_500.0 + m, 1] for m in range(31)]}),
        want="no entry", patch=dict(signal_view=lambda closes, now: "CE" if closes and closes[-1] >= max(closes) else ""))

    def frozen(sim):
        real = sim.angel.ltpData
        sim.angel.ltpData = lambda e, s, t: real(e, s, t) if e == "NSE" else {"status": True, "data": {"ltp": 200.0}}
        sim.angel.move(138.0)       # the market is through the stop; the program still reads 200
        sim.run(60)
        a = dict(held_after_fall_through_stop=sim.angel.held)
        return a
    case("option price frozen, market falls to the stop", None, want="the stop at the exchange sells", run=60, after=frozen)

    def frozen_gap(sim):
        real = sim.angel.ltpData
        sim.angel.ltpData = lambda e, s, t: real(e, s, t) if e == "NSE" else {"status": True, "data": {"ltp": 200.0}}
        sim.angel.move(120.0)       # past the resting stop's limit as well
        sim.run(600)
        held = sim.angel.held
        sim.run((datetime(2026, 12, 18, 15, 11) - sim.clock.now()).total_seconds())
        return dict(held_ten_minutes_later=held, held_at_1511=sim.angel.held)
    case("option price frozen, market jumps past the stop's limit", None, want="halts or sells", run=60, after=frozen_gap)

    def dear(sim):
        real = sim.angel.ltpData
        sim.angel.ltpData = lambda e, s, t: real(e, s, t) if e == "NSE" else {"status": True, "data": {"ltp": 200.0}}
        sim.angel.move(230.0)       # the ask is 15% above the last trade
    case("spread of 15%: the ask far above the last price", dear, want="no fill")

    def slightly(sim):
        real = sim.angel.ltpData
        sim.angel.ltpData = lambda e, s, t: real(e, s, t) if e == "NSE" else {"status": True, "data": {"ltp": 200.0}}
        sim.angel.move(205.0)       # 2.5% above: twenty times the usual half-spread
    case("spread of 2.5%: the ask a little above the last price", slightly, want="no entry on an abnormal spread")
    return out


def gate(backend: str) -> dict:
    sys.path.insert(0, backend)
    from oms.model import OrderRequest
    from oms.risk import RiskConfig, RiskContext, RiskEngine
    cfg = RiskConfig(lot_size=65, max_lots_per_order=10, max_position_lots=10, max_orders_per_minute=10, price_band_pct=5.0,
                     max_reference_age_sec=5.0, daily_loss_limit=12_000.0)
    E = RiskEngine(cfg)
    base = {n: {"side": "BUY", "quantity": 65, "order_type": "LIMIT", "limit_price": 100.0}.get(n, "x") for n, v in inspect.signature(OrderRequest).parameters.items()
            if v.default is v.empty or n == "limit_price" or n == "order_type"}
    ok = dict(reference_price=100.0, reference_age_sec=1.0)
    cases = {
        "control: nothing wrong": ({}, ok),
        "daily loss limit reached": ({}, dict(ok, day_pnl=-12_000.0)),
        "loss lock already set": ({}, dict(ok, loss_locked=True)),
        "kill switch": ({}, dict(ok, killed=True)),
        "halt": ({}, dict(ok, halted=True)),
        "order-rate spike": ({}, dict(ok, sent_last_minute=10)),
        "stale price": ({}, dict(ok, reference_age_sec=5.1)),
        "no price": ({}, {}),
        "limit 10% away from the price": (dict(limit_price=110.0), ok),
        "too many lots": (dict(quantity=65 * 11), ok),
    }
    return {k: [str(c) for c in E.check(OrderRequest(**{**base, **o}), RiskContext(**c)).codes] for k, (o, c) in cases.items()}


def main(template: str, backend: str, dst: str) -> None:
    P = load(template)
    res = dict(program=program(P), gate=gate(backend))
    with open(dst, "w") as f:
        json.dump(res, f, indent=1)
    for k, v in res["program"].items():
        print(k, v)
    print(json.dumps(res["gate"], indent=1))


if __name__ == "__main__":
    main(*sys.argv[1:4])
