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

---

# Which version: the rule for the decision, written before the results (23 December 2026)

The owner asked for a decision between the versions without paper trading: test on data nobody has used, then decide.
From v12 on the versions buy the same contract at the same minute. Only the exits differ, so this is a test of exits.

**Versions compared:** v12-v16, v17, v18, v19, v20 (the same trades as v21, v23, v23.1 and v23.2) and v22. Older ones broke even or
lost on the years they were built on and are not candidates.

**Trades.** One lot. Slippage Rs 0.30 a side on NIFTY and Rs 1 on BANKNIFTY and SENSEX. The Rs 600 premium cap is for the size of a
NIFTY account and is switched off on the other two.

| Set | What it is | Trades, about | Seen before? |
|---|---|---|---|
| Old | NIFTY, 24 May 2021 to 27 May 2026, contract 2-6 days from expiry | 737 | Every exit was built on it |
| A | NIFTY on the days the program skips because the nearest contract is 7-8 days from expiry, using that contract | 524 | No. The exit studies used only the 737 trades |
| B | SENSEX and BANKNIFTY after 27 May 2026, and their 7-8 day days before it | 430 | No |
| F | NIFTY outside the old years, 2-6 days | 144 | Yes: section 7 of docs/VALIDATION.md. It favours v17 and v18 |
| C | SENSEX and BANKNIFTY to 27 May 2026, 2-6 days | 567 | Partly: the studies used it as a check. Reported, not counted |

"Fresh" is A + B + F, each trade counted once. The measure is the net result as a share of the premium paid, averaged over trades.
Chances and ranges come from resampling whole calendar weeks, all markets together.

**1. The pick.**
- How far a backtest can be believed is measured, not assumed. For 3,000 random exit settings: how much of an advantage on the old
  years shows up on the fresh trades (a straight line through the 3,000 points; a slope below 0 counts as 0, above 1 as 1).
- A version's estimate is its own fresh result, pulled towards what that line predicts from its old years. The pull is set by the two
  uncertainties: the scatter about the line, and the sampling error of the version's fresh result.
- The version with the highest estimate is the pick. Within 0.1% of premium a trade, the one with fewer rules.

**2. A pick other than v23.2's exits must also pass all of these, or v23.2's exits stay:**
- ahead of v23.2 on A + B alone, the trades nobody had looked at;
- ahead of v23.2 on the fresh trades in at least two of: buying one minute late, stops filled at the worst price of the minute, triple
  slippage;
- still ahead when the three trades that helped it most are taken out;
- its worst fall over all NIFTY 2-6 day trades is at most a quarter deeper than v23.2's.

**3. Whether to trade it, and how big.** On the trades most like the live ones but outside the old years (F, C and the 2-6 day part of
B, about 775), the chance that the pick's average trade makes money after costs:

| Chance | Call |
|---|---|
| 95% or more | Trade; size may follow the program's ladder |
| 80% to 95% | Trade one lot |
| 50% to 80% | One lot at most, with a fixed loss at which it stops for good |
| under 50% | No real money |

**Reported, but not used to decide:** each rule's own effect on the old and the fresh trades; other channel lengths and strikes on the
fresh NIFTY days; the program's real first candle (10:14); the probability that the best version of one half of the data is below the
middle of the pack on the other half.

## Added after the results above were known, 23 December 2026

**A mistake in the table.** Set A was not fully unseen. v11's study had looked at NIFTY's 7-8 day trades up to 27 May 2026 (476 of
the 513) as one group under v10's exits, saw that they lost money, and dropped them. Nobody had looked at them with the later exits.
But a group set aside because the old exits lost on it favours exits unlike the old ones, and v23.2's are among the least like them.
The rule and its answer stand as written. Beside them two other readings are reported: corrected for the total that had been seen, and
with those 476 trades left out.

**The fixed loss was not defined.** Defined here, before it is computed: the fall from the best point so far (closed trades, one lot)
that a year of trades drawn from the old years reaches 1 time in 20. A year is 147 trades, the old years' average, drawn in whole
weeks. If the backtest is true, stopping there is a mistake in 1 year out of 20. How often the live-like trades and the fresh NIFTY
trades reach it is reported with it. The unit is one average premium.

---

# v18's exits inside v23.2: what would make it a yes, written before the run (23 December 2026)

The owner asked about v18's trading logic with v23.2's safety. That is v23.2 with two exits switched off: v19's failed-breakout exits
and v20's previous-day level exit. Its size, limits, halts and order handling stay.

**Known already, per lot (section 8 of docs/VALIDATION.md):** v18 failed one of the four checks against v23.2, made -0.02% of premium a
trade on the 775 trades nearest to the live one, and passed the one-lot stop line on 2 September 2026.
**Not known:** what the program's own size and halts do to it. That is the run here: a whole account, trade by trade, with the
program's lot ladder, rupee caps, weekly limit, pause after 4 losses in a row and -30% halt, at its real first candle (10:14).

**It is a yes, for one lot at most, only if both hold:**
- started on 28 May 2026 from Rs 2,00,000 and from Rs 1,55,000 (one lot), the account never reaches its -30% halt;
- a year of 147 trades drawn from the 775, in whole weeks, ends in profit more often than not, from both balances.

Otherwise the call stays as it is. v23.2's own exits are run beside it on the same draws. Reported, not used to decide: the same with
the backtest's first candle (10:15), years drawn from the fresh NIFTY days and from the old years, and the whole record.

**That it can be built:** the program file at hand (v23.1) with the two switches off must make v18's trades in its own loop on the 140
days since 28 May 2026, and behave as v23.1 did in the fault runs.
