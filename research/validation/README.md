# Validation of the live rules

Code behind [docs/VALIDATION.md](../../docs/VALIDATION.md). Research only: nothing here talks to a broker or changes a
program, a stop, a size or a halt. The marks in [PLAN.md](PLAN.md) were committed before the tests ran.

| File | What it does |
|---|---|
| `store.py` | Builds one store of real 1-minute prices from the public downloads |
| `engine.py` | v23.2's entries and exits, compiled; `check.py` compares it with the lab's own trades |
| `stats.py` | Section 1. Parts: `overfit`, `sens`, `noise`, `search`, `boot`, `ablate` |
| `quotes.py`, `execution.py` | Section 2 |
| `regimes.py` | Section 3 |
| `hygiene.py` | Section 4 and the repeat-run check (5.3) |
| `faults.py` | Section 5.2, on a program template that has `simulation()` (the one on `claude/great-shannon-l6z5m7`) |
| `versions.py` | Every version's trading rules on the same days and scenarios (7) |
| `decide.py` | The call between the versions, and whether to trade (8). Needs a store with the newer SENSEX and BANKNIFTY prices: `store.py <raw> <store> SENSEX fresh`, the same for BANKNIFTY, and NIFTY as usual |
| `account.py` | v18's exits inside v23.2: a whole account under the program's own size, limits and halts (8) |
| `direction.py` | Whether the entry picks the right side: against the other side at the same minute (8) |
| `nifty_old.py`, `stocks.py` | Build the stores of section 9: NIFTY options 2017-2020 from the Zenodo archive, with its two faults repaired, and options on 55 NSE stocks |
| `newdata.py` | v23.2 on those stores: the 2, 4 and 5 year results and the three conditions (9) |
| `detail.py` | Every breakdown of a trade list, and the account. Its rupee output stays out of the repository (9) |
| `every_day.py` | The days that archive lacks, priced by the formula of test 3.1, and whether the three conditions still hold (9) |
| `program.py` | Runs a private program file's own trading loop on recorded prices and simulated faults (2.5, 5.2). Keep the file outside the repository |
| `armed.py` | The program file itself as the judge: its own trades with stops filled inside the minute, a whole account on its own saved state, its brakes, and whether there is an edge on its fills (10) |
| `fixes.py` | What would help the failed tests, tried on the old years only (10) |
| `store_2020.py` | Builds the stores v25 is judged on besides those: weekly options of 2020 to May 2021, and the 2017-2020 store with the index days v25's signal needs in front (11) |
| `trendday.py` | v25's rule, and the program file's own trades, on the days it was not built on, next to v24's (11). Its folder needs both replays of `armed.py`, `trades` and `quiet`: the file trades on two days on which the engine does not |
| `restarts.py` | What v25's entry hangs on: damaged, late or missing candles, and the process killed at each call to Angel and started again (11) |
| `track.py`, `baseline.json` | Sections 5.1 and 6: live trades against the backtest |

Needs Python 3.12 with numpy, pandas, pyarrow, scipy, numba, duckdb and orjson. Each script's first lines give its arguments.
Run from outside the data folders with `python -I`. **For program v25 put `RULE=v25` in front:** `stats.py`, `execution.py`, `regimes.py`,
`hygiene.py`, `program.py` and `armed.py` then use its entry. `START_AT=11:37` starts a replayed session at another minute. The whole set takes about 2 minutes on 4 cores once the store is built.

**Checking the live trades** (the file stays private: never commit it):

    python -I research/validation/track.py live <trades.csv> research/validation/baseline.json [store folder]

It prints percentages only. With the store folder it also compares each day's contract, minute and price.

Price sources (Hugging Face): thetrademarkk/india-index-options-1m, artist-23/nifty-options-data, rissin/nse-options-intraday,
manishbaliii/nifty-options-data, deep776/FYERS_NSE_NIFTY50_INDEX, FYERS_BSE_SENSEX_INDEX and FYERS_NSE_NIFTYBANK_INDEX, nagarhimanshu37/nifty-session-logs,
BharathPESU/nifty50-1min-data, average-developer (VIX and NIFTY daily). Zenodo: record 10899828 (NIFTY options 2017-2020).
Kaggle: ayushsacri/indian-nifty-and-banknifty-options-data-2020-2024 (weekly options of 2020 to May 2021), read from its parquet copy
mvignesh2k19/nifty-banknifty-options-1min-2020-2024-mirror.
