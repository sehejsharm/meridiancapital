# Research lab (backtest of the uploaded program's exits)

Research only. Nothing here is imported by the backend, the dashboard or the trading program. It restates the
program's entry and exit rules so changes can be tested on real market data before they go anywhere near real money.
No market data, trade files or results are kept in the repository.

## Rebuild
1. Data: the public dataset `thetrademarkk/india-index-options-1m` on Hugging Face. Download
   `index/NIFTY.parquet` as `<data>/index_NIFTY.parquet` and every `options/NIFTY/<expiry>.parquet` into
   `<data>/options/`. Set `MERIDIAN_LAB_DATA=<data>` (default: `../hf` next to this folder).
2. Python with `pandas numpy pyarrow`. Build the trades (about 15 minutes):
   `python -I prep_lean.py <data> trades_all.pkl . 2021-05-01 2026-05-27`  (737 trades, 2021-05-24 .. 2026-05-27)
3. Check the rebuild: `lab.V19()` and `v20.rule()` must reproduce the v19 and v20 totals and exit-reason counts in
   the owner's private research report to the rupee before any new result is trusted.

## Files
- `prep_lean.py`: the entries (90-minute channel breakout 10:15-14:00, 2 strikes ITM, nearest expiry 2-6 days) and
  each trade's minute path for the held contract and the index, with Greeks.
- `lab.py`: the simulator (resting stops see only the previous minute; signal exits fill at the next open) and the
  v16-v19 exit rules.
- `v20.py`: v20's previous-session level exit. `w7_metrics.py`: scoring and the pass test.
- `v22.py`: the v22 profit-side study (Dec 2026): `V21` (= v20's exits; v21 changed sizing only), `PeakLock` (a resting
  floor at most 10% below the peak once a trade is up +11.1%, with ratchet, stall, thrust, time, ATR, exhaustion,
  take-profit, afternoon and tick-model options), and the MFE / giveback / captured-share audit.
- `v22_study.py`: the grid runner (stages A-F, T), choosing on P1 only and scoring against v21 with `w7_metrics`.
  `MERIDIAN_LAB_DATA=<data> python -I v22_study.py <lab dir> <out dir> <stage>`; results go outside the repository.
- `v22g.py`, `v22g_study.py`: round 2 of the v22 study (green exits that read NIFTY rather than the option, late-stage
  and regime trails, scale-outs, blow-off exits). `Green()` with no settings is v21 trade for trade; `V22` is the
  candidate. Stages: `U`, `L`, `R`, `S`, `D`, `B`, `C` (combinations from a JSON file named by `COMBOS`).
- `v22_dive.py`: the deeper check of the v22 candidate (event study over every climax minute, placebo timing and
  selection, parameter surface, execution stress, jackknife). It rejected the candidate.
- `v22h.py`, `v22h_study.py`: round 3 (trail triggers, context widths, measured moves, OI, put/call widths,
  break-even offset, IV-driven gain); `Trigger()` is v21 trade for trade, `IVGain` is the candidate.
- `v22_predict.py`: what is known when a trade first reaches +X, against whether it runs and whether selling wins.
- `v22r.py`: round 4, a rupee profit floor (`ProfitFloor`: once the open profit per lot reaches T rupees, keep a
  rupee amount; optional time-of-day, holding-time, first-touch-time and close-confirmed variants), `pain()` (trades
  that reached an open profit and ended below a level) and `scale()` (book part of the lots at +T rupees per lot).
  `v22r_study.py`: the two-lot runs (Rs 5,000 on the position = Rs 2,500 per lot): floor grid, thresholds and
  staircases, splitting the lots, and the arm x keep x grace plateau.
  `v22r.py` also holds the close-confirmed tier (`close_keep`, `confirm`), `RupeeArm` (break-even armed by rupees),
  the noise guards (`atr_q`, `iv_max`) and `Package` (v21 + IV_GAIN + the IV-filtered floor).
- `account.py`: per-lot results turned into an account (v21's lot ladder, rupee risk cap and drawdown halt, or a
  fixed number of lots), so drawdowns read as a percentage of the account; `size=` takes a drawdown-control overlay.
  `v22r.PackageRisk` varies the hard stop and adds a time stop (research only).
- `v22r_expect.py`: the trades whose exits the v22 package changes (63 FLOOR, 7 IV_GAIN of 737) with v21's and the
  package's exit reason, minute and price: the backtest-equivalence target for the program change.
- `program_harness.py` / `program_compare.py`: the money harness. Drives an uploaded program's own exit functions
  (a copy with its credentials blanked, never committed) through the 737 trades under the lab's fill conventions and
  compares each exit with a lab rule (`v21` = `v22g.Green()`, `pkg` = `v22r.Package()`). `LOTS=2` replays a two-lot
  position; mode `v22off` runs v22 with both new exits switched off.
- `v23.py` / `v23_cross.py`: the v23 study (Dec 2026, asked for by the owner): improvements over "v22 prospect final"
  (= `v22r.Package`, the version in the v22 program). `v23.Base` is that version; `v23.gate` is the all-at-once gate
  (net, profit factor, Sharpe, Sortino higher, both halves, with Rs 1 slippage, drawdown per lot, on the account and
  in a month-block bootstrap no deeper, 4 of 6 years); `v23.p1` gives the 2021-24 numbers candidates are chosen on;
  `v23_cross.py` runs a candidate on BANKNIFTY and SENSEX. Each agent's rules are in `v23_<family>.py`.
- `v24_*.py`: the v24 search (Dec 2026, asked for by the owner: "a billion permutations"). `v24_engine.py` is a
  compiled (numba) copy of the exit logic with every setting a parameter; `v24_check.py` shows it gives the lab's
  exit minute, reason and price on all 737 trades for v22 prospect final, its live (tick) late take-profit, v21 and
  five variants. `v24_fact.py` tabulates each exit family's first firing per setting (families do not interact, so a
  combination exits at the earliest firing) and scores ~740,000 combinations a second out of ~2 x 10^19.
  `v24_search.py` (random + coordinate/pairwise descent, chosen on training trades only; P1/P2 and a yearly
  walk-forward), `v24_robust.py` (exhaustive 1-3 family changes; bootstrap-bagged selection) and `v24_stats.py`
  (holdout bootstrap, walk-forward, CSCV probability of backtest overfitting, White's reality check and Hansen's
  SPA, deflated Sharpe). Results go to the scratchpad, not the repository.
- `v25_*.py`: the v25 study (Dec 2026): `v25_aux.py` aligns BANKNIFTY / SENSEX index closes and option-chain
  series (at-the-money call and put, their IVs, the synthetic futures basis, open interest at the five strikes
  either side, the opposite right at the trade's strike) to each trade's minutes; `v25_study.py` tests add-on
  exits from them, a two-lot split under two exits, fill-at-close and later square-off; `v25_spread.py` tests turning
  winners into vertical spreads. `v24_engine.py` gained TP, EOD and FILL (defaults leave every exit unchanged).
- `v26_select.py`: the v26 trade-selection study (Dec 2026): entry-time features (intraday, option chain, BANKNIFTY,
  daily regime, the system's own recent results), one-feature skip rules and walk-forward models against v22
  prospect final's exits, with a random-skip placebo.
- `v26_sizing.py`: the v26 sizing options (Dec 2026, information only): ten lot rules on v22 prospect final's trades
  from a Rs 2,00,000 account, drawdowns with and without Rs 1 slippage and month-block bootstrap.
- `v27_pool.py`: the v27 pooled exit tuning (Dec 2026): v24's exit families tuned on every real option path before
  the cut-off (NIFTY entry variants, BANKNIFTY, SENSEX), tested on the system's actual NIFTY trades and yearly
  walk-forward. `v24_engine.pack` takes a trade's own previous-session levels (`_pdl`) for other markets.
- `v28_limit_entry.py`: the v28 limit-entry study (Dec 2026): what a zero-slippage BUY LIMIT at the signal price would
  miss on the real 1-minute data.
