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
3. Check the rebuild: with **`LAB_STT=0.001`**, `lab.V19()` and `v20.rule()` must reproduce the v19 and v20 totals
   and exit-reason counts in the owner's private research report to the rupee before any new result is trusted.

## Costs
Totals before 22 December 2026 charged STT at 0.10% of the sale. Angel has charged **0.15%** since 1 April 2026, so
the lab now uses 0.15% for every trade: about Rs 6 a lot more on a typical trade, so earlier totals are slightly too
good. `LAB_STT=0.001` gives the earlier figures back; never compare a total at one rate with a total at the other.

## Files
- `prep_lean.py`: the entries (90-minute channel breakout 10:15-14:00, 2 strikes ITM, nearest expiry 2-6 days) and
  each trade's minute path for the held contract and the index, with Greeks.
- `lab.py`: the simulator (resting stops see only the previous minute; signal exits fill at the next open) and the
  v16-v19 exit rules.
- `v20.py`: v20's previous-session level exit. `w7_metrics.py`: scoring and the pass test.
