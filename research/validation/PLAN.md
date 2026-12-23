# Validation plan: marks written before the tests ran (23 December 2026)

What is tested: the live program's rules, v23.2 (entries, exits and one trade a day; v20's exits, carried unchanged
through v21 and v23). Research only: nothing here changes a program, a stop, a size or a halt.

Base case for every test unless it says otherwise: one lot of 65, Rs 0.30 slippage a side, charges with STT at 0.15%.
"Unseen" = trades on days no setting was ever chosen on: before 24 May 2021 and after 27 May 2026.

| # | Test | Passes if |
|---|---|---|
| 1.1a | Deflated Sharpe ratio | 0.95 or more at the number of settings the lab has on record as tried |
| 1.1b | Probability of backtest overfitting (CSCV, 16 blocks) | 10% or less is good, over 50% fails; between is "weak" |
| 1.2 | Combinatorial purged cross-validation (10 groups, 2 held out, purge and 5-day embargo) | The setting chosen in training makes a profit on held-out data on 90% of paths or more |
| 1.3 | White's reality check and Hansen's SPA against doing nothing | p at most 0.05 |
| 1.4 | Every setting moved 10% and 20%, one at a time and all together | No single move costs more than 30% of the profit; 90% of joint moves keep half |
| 1.5a | Noise: the same rules on made-up index paths with no trend in them | The mean result is a loss (costs); the real result beats 95% of the noise runs |
| 1.5b | Block bootstrap of real trades | 95% interval of the mean trade is above zero |
| 1.6 | Take out one part at a time; swap the entry for a random one | The real entry beats 95% of random entries made on the same days |
| 2.1 | Fill probability and adverse selection of a resting buy, on recorded quotes | Measured; decides whether limit entries are worth it |
| 2.2 | Square-root market impact at 1 to 100 lots | Still a profit at 10 lots (the program's cap) |
| 2.3 | Delay of 5 seconds to 15 minutes | At least 70% of the profit left at 60 seconds |
| 2.4 | Capacity at 2, 5 and 10 times the size | Same mark as 2.2; the ceiling is reported |
| 2.5 | Replay on 5-second bars against the 1-minute backtest | Same exit reason on 90% of trades; mean difference under Rs 1 a unit |
| 3.1 | Regimes and crisis days | No regime with 60 or more trades has a profit factor under 0.8 |
| 3.2 | Reverse stress | Measured: what has to happen to break it |
| 3.3 | Factor exposure | The intercept is positive with t of 2 or more after market, size of move, volatility and momentum |
| 3.4 | BANKNIFTY and SENSEX, settings unchanged | Profit after costs on both |
| 4.1 | Look-ahead: change every price after a decision, the decision must not change | No change on any trade |
| 4.2 | Missing contracts | Every signal day without a trade is explained |
| 4.3 | Prices against independent sources and the exchange's daily file; sessions and time zone | 99% of minutes within 0.5% |
| 5.1 | Backtest against live | Needs the live trade file, which is on the VM |
| 5.2 | Kill switches under injected faults | Every fault in the list halts trading |
| 5.3 | Two separate runs | Identical to the last bit |
| 6 | Tracking of live results against the backtest | Tool built, and shown on the unseen months |

Test 1.5a uses made-up prices and test 3.1's March 2020 part uses option prices from a formula. Both are asked for by
the test itself; no setting may be chosen from them, and they are marked wherever they appear.
