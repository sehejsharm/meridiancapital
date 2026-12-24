# Can a better entry pass the tests v24 failed? (24 December 2026)

Research only: nothing here trades. Results are shares of the premium paid, profit factors and counts; [PLAN.md](PLAN.md) was written before each run.
What came out is in [the risk register](../../docs/RISK_REGISTER.md), section 11.

| File | What it does |
|---|---|
| `entry.py` | One market with every entry condition tried, each known at the close of the minute it acts on |
| `base.py` | Reproduces the failed tests for v24 |
| `run1.py`, `run2.py` | 58 conditions on the tuned years: breadth of the 50 stocks, traded volume, India VIX, the day's range, noise area, smoothing, buffers |
| `early.py`, `run3.py`, `run4.py` | 2015-2020 with formula option prices, fitted to real trades (0.90 correlation on 651 trades that have both) |
| `run5.py` to `run7.py`, `noise.py` | 1,364 other kinds of entry over 11 years, and why their best one fails on real prices |
| `run8.py` | The five finalists on everything but the judged days |
| `judge.py`, `own_edge.py`, `last.py` | The chosen rule on the 268 judged days: backtest, and the program's own fills |
| `after.py`, `level.py` | The other failed tests with the rule added; how exact its level is |
| `robust.py`, `strike.py` | Whether other settings, or a deeper strike, are sturdier |
| `stk.py` | One-minute prices and volumes of the 50 stocks as one file |

They need the engine, the store builder and the price files of `research/validation` (branch `risk-work`) under `/lab/val`; `engine2.patch` is the
one change made to that engine: a forced entry reads the range before its own minute.
