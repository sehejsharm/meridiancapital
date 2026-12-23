"""Sections 5.1 and 6: live results against the backtest. It reports; it changes nothing and talks to nobody.

    python -I track.py baseline <store dir> <baseline.json>          the backtest's trades, once
    python -I track.py calibrate <baseline.json> <out.json>          false alarms and power of the bands, and the unseen months
    python -I track.py live <trades.csv> <baseline.json> [store dir] a live trades file against them

The unit is one trade's net result in % of the premium paid, so size and account do not matter. `live` prints percentages
only. The trades file is private: do not commit it."""
import csv
import json
import sys

import numpy as np

FIRST = 20                 # trades before a band means anything
TUNED = ("2021-05-24", "2026-05-27")
BLOCK = 10


def baseline(store: str, dst: str) -> None:
    import engine as E
    S = E.Store(store)
    t = E.trades(S)
    prem = t["entry"] * 65
    day = [str(S.days[d]) for d in t["day"]]
    rows = [[d, round(float(100 * n / p), 2)] for d, n, p in zip(day, t["net"], prem)]
    with open(dst, "w") as f:
        f.write('{"unit": "net % of the premium paid, 1 lot, Rs 0.30 a side", "trades": [\n' + ",\n".join(json.dumps(r) for r in rows) + "\n]}\n")
    print(len(rows), "trades", rows[0], rows[-1])


def load(path: str) -> tuple[list[str], np.ndarray]:
    with open(path) as f:
        rows = json.load(f)["trades"]
    return [r[0] for r in rows], np.array([r[1] for r in rows], float)


def paths(x: np.ndarray, n: int, runs: int, seed: int = 7) -> np.ndarray:
    """Runs of n trades drawn from x in blocks of 10, so that streaks survive."""
    rng = np.random.default_rng(seed)
    at = rng.integers(0, len(x), (runs, n // BLOCK + 1))
    return x[(at[:, :, None] + np.arange(BLOCK)) % len(x)].reshape(runs, -1)[:, :n]


def z(x: np.ndarray, mean: float, sd: float) -> np.ndarray:
    """How many standard errors the average so far is from the backtest's, after each trade."""
    n = np.arange(1, x.shape[-1] + 1)
    return (np.cumsum(x, -1) / n - mean) / (sd / np.sqrt(n))


def calibrate(src: str, dst: str) -> None:
    day, x = load(src)
    d = np.array(day)
    tuned = (d >= TUNED[0]) & (d <= TUNED[1])
    ref, runs, n = x[tuned], 10_000, 250
    mean, sd = ref.mean(), ref.std(ddof=1)
    ok, flat, bad = z(paths(ref, n, runs), mean, sd), z(paths(ref - mean, n, runs, 8), mean, sd), z(paths(x[~tuned], n, runs, 9), mean, sd)
    out = dict(backtest=dict(trades=int(tuned.sum()), mean_pct=round(float(mean), 2), sd_pct=round(float(sd), 1)))
    # one look at the end, and a look after every trade
    look = lambda Z, cut, k: round(float((Z[:, k - 1] < cut).mean()), 3)  # noqa: E731
    ever = lambda Z, cut, k: round(float((Z[:, FIRST - 1:k] < cut).any(1).mean()), 3)  # noqa: E731
    five = float(np.quantile(ok[:, FIRST - 1:].min(1), 0.05))
    out["five_percent_line"] = round(five, 2)
    for name, cut in (("2 sigma", -2.0), ("3 sigma", -3.0), ("5% line", five)):
        out[name] = {str(k): dict(false_alarm_one_look=look(ok, cut, k), false_alarm_every_trade=ever(ok, cut, k),
                                  catches_no_edge_every_trade=ever(flat, cut, k), catches_unseen_months_every_trade=ever(bad, cut, k)) for k in (40, 60, 120, 250)}
    need = ((1.645 + 0.842) * sd / mean) ** 2
    out["trades to tell the backtest's edge from none (80% power, 5% risk)"] = int(np.ceil(need))
    out["the same, if half the edge is real"] = int(np.ceil(need * 4))
    for name, sel in (("before the tuned years", d < TUNED[0]), ("after the tuned years", d > TUNED[1])):
        zz = z(x[sel], mean, sd)
        first = {k: next((dict(trade=int(i + 1), day=str(d[sel][i])) for i in range(FIRST - 1, len(zz)) if zz[i] < c), None) for k, c in (("2 sigma", -2.0), ("3 sigma", -3.0), ("5% line", five))}
        out[name] = dict(trades=int(sel.sum()), mean_pct=round(float(x[sel].mean()), 2), z_at_end=round(float(zz[-1]), 2), lowest_z=round(float(zz[FIRST - 1:].min()), 2), first_alarm=first)
    with open(dst, "w") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


def verdict(x: np.ndarray, src: str) -> dict:
    day, b = load(src)
    d = np.array(day)
    ref = b[(d >= TUNED[0]) & (d <= TUNED[1])]
    five = float(np.quantile(z(paths(ref, 250, 10_000), ref.mean(), ref.std(ddof=1))[:, FIRST - 1:].min(1), 0.05))
    zz = z(x, ref.mean(), ref.std(ddof=1))
    n, last = len(x), float(zz[-1])
    crossed = next((i + 1 for i in range(FIRST - 1, n) if zz[i] < five), None)
    word = f"too early: {n} of {FIRST} trades" if n < FIRST else f"REVIEW: fell below the 5% line (a real edge crosses it once in 20 stretches of 250 trades) at trade {crossed}" if crossed else "WATCH: more than 2 sigma below the backtest" if last < -2 else "inside the band"
    return dict(trades=n, mean_pct=round(float(x.mean()), 2), backtest_mean_pct=round(float(ref.mean()), 2), z=round(last, 2), line=round(five, 2), verdict=word)


def orders(S, t) -> dict:
    """The backtest's order each day: side, strike, the minute its signal bar closed, price."""
    b = S.blocks
    at = np.searchsorted(b[:, 5], t["c"], "right") - 1
    strike = b[at, 3] + S.step * ((t["c"] - b[at, 5]) // 2)
    return {str(S.days[q]): ("CE" if t["side"][g] > 0 else "PE", int(strike[g]), int(S.m[t["i"][g]]) + 1, float(t["entry"][g])) for g, q in enumerate(t["day"])}


def live(path: str, src: str, store: str = "") -> dict:
    with open(path, newline="", encoding="utf-8") as f:
        rows = [r for r in csv.DictReader(f) if r.get("entry_prem") and r.get("qty") and r.get("net")]
    x = np.array([100 * float(r["net"]) / (float(r["entry_prem"]) * float(r["qty"])) for r in rows])
    out = verdict(x, src) if len(x) else dict(trades=0, verdict="no trades in the file")
    if store and len(x):
        import engine as E
        S = E.Store(store)
        bt = orders(S, E.trades(S))
        got, both = {r["entry_ts"][:10]: r for r in rows}, []
        for k, r in got.items():
            if k in bt:
                right, strike, m, price = bt[k]
                minute = int(r["entry_ts"][11:13]) * 60 + int(r["entry_ts"][14:16])
                same = right == r["right"] and int(float(r["strike"])) == strike
                both.append((k, same, minute - m, 100 * (float(r["entry_prem"]) / price - 1) if same else np.nan))
        lo, hi = min(got), max(got)
        out["against_the_backtest"] = dict(
            days_in_both=len(both), traded_live_only=sorted(k for k in got if k not in bt), backtest_only=sorted(k for k in bt if lo <= k <= hi and k not in got),
            same_contract=sum(b[1] for b in both), median_minutes_late=float(np.median([b[2] for b in both])) if both else None,
            mean_entry_price_vs_backtest_pct=round(float(np.nanmean([b[3] for b in both])), 2) if any(b[1] for b in both) else None,
            other_contract_days=[b[0] for b in both if not b[1]])
    return out


if __name__ == "__main__":
    import os
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    cmd = sys.argv[1]
    if cmd == "baseline":
        baseline(sys.argv[2], sys.argv[3])
    elif cmd == "calibrate":
        calibrate(sys.argv[2], sys.argv[3])
    else:
        print(json.dumps(live(*sys.argv[2:5]), indent=1))
