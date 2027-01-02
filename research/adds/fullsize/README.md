# Full size from the first minute, and ways to lose less on it

Question: buy all 4 lots at the breakout and cut the loss, in place of 1 then 4. Same 1,120 real trades, v24's exits for the lots that are kept. 474 rules: a tighter stop, a sale after 10 to 90 minutes without progress, a break-even stop from +5% to +15%, each for 2, 3 or all 4 lots, with and without buying them back at +20%.

| | Profit a year on the starting balance | Simulated years at the 30% limit |
|---|---|---|
| 4 lots from the start | 83% | 51% |
| the same, stop at -20% | 72% | 48% |
| the same, stop at -15% | 51% | 47% |
| the same, stop at -10% | 49% | 34% |
| best of the 474: sell 2 after 20 minutes if under the buy price, buy back at +20% | 73% | 36% |
| 1 then 4 | 46% | 14% |
| 1 then 4, add at +18%, stop half way | 50% | 7% |

Nothing removes the risk of full size without giving up as much profit. At equal risk (`fine.py`, lots in steps of 10,000 of balance, 34% at the limit) 1 then 4 at +18% made 72% a year in the history and 3 lots from the start 62%. With bad fills that lead is gone.

`cut.py` the rules and the simulated years, `size.py` and `fine.py` other sizes and periods, `second.py` the early sales a second time in plain Python (0 of 1,120 trades differ), `dip.py` how many winners fall first.
