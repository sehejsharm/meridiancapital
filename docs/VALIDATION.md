# Validation of the live strategy, 23 to 26 December 2026

The full institutional checklist, run on the live strategy's rules with real NIFTY option prices: 881 trades, December 2020
to December 2026. Pass marks were committed before any test ran ([PLAN.md](../research/validation/PLAN.md)). Nothing in the
program, its stops, its size or its halts was changed. Sections 1 to 9 are about v23.2's rules, which v24 shares. Three real program files
were run as well: v23.1, v24 (section 10) and v25, which has another entry (section 11, with a pre-mortem).

**The call, 26 December 2026: v25 at one lot at most, and only with a check by hand every trading day.** It buys on a wrong previous
close, and the owner keeps the file as it is; the check is under "For the owner to decide". On days it was not built on it just passes the
edge test, 95.7% where 95% was needed, and fails once the three rules tried on those days are counted. It meets the three conditions for one
lot (section 11). v24 stays at no real money: 79%, and one of the three conditions missed (section 10).

**Result for v23.2: 13 passed, 7 failed, 1 weak, 2 measured only, 1 could not be run. The edge is not proven.** (v25: 13 passed, 8 failed,
2 measured only, 1 could not be run.) The code, the data
and the fills hold up. The statistics do not: the good result sits on the years the settings were chosen on.

| | Trades | Profit factor | Average trade, % of premium | 95% range |
|---|---|---|---|---|
| Years the settings were chosen on | 737 | 1.48 | +3.4 | +1.7 to +5.2 |
| Days no setting was ever chosen on | 144 | **0.93** | **−0.6** | −5.2 to +4.2 |
| All | 881 | 1.38 | +2.8 | +1.1 to +4.5 |

Base case: 1 lot, ₹0.30 slippage a side, STT at 0.15%. "Unseen" below means the 144 trades in the second row.

## 1. Is the edge real?

| Test | Result | |
|---|---|---|
| 1.1a Deflated Sharpe | Sharpe 1.73 on the tuned years. The lab has 777,845 settings on record as tried, and luck alone would find about 2.56 among that many independent ones. Deflated Sharpe 0.02; the mark is 0.95. It holds only up to 24 independent tries. The settings are much alike: counted as about 9 independent tries it is 0.99, so the answer hangs on that count | **Failed** |
| 1.1b Backtest overfitting (PBO) | 15% on the tuned years, 23% on all. The setting that looked best kept a Sharpe of 0.48 out of 1.81 on data it was not picked on | **Weak** |
| 1.2 Purged cross-validation (CPCV) | Picking settings on past data made a profit on 8 of 9 paths, 89%; the mark is 90%. Path Sharpe −0.15 to 0.87, far under 1.73 | **Failed** |
| 1.3 White, Hansen SPA | p = 0.11 and 0.053 on the tuned years, 0.06 and 0.26 on all; the mark is 0.05 | **Failed** |
| 1.4 Settings moved 10–20% | 96% of single moves cost under 30% of the profit, but starting 12 minutes earlier costs 47%. All settings moved at once: 55% keep half the profit (mark 90%), 99.9% still make one, and **none of 2,000 beats the live setting**. That is what a fitted peak looks like. The start time and the 90-minute lookback are the sharp ones | **Failed** |
| 1.5a Noise | On made-up prices the rules lose money (−1.0% to −3.5% a trade). None of 1,200 runs beat the real result, so the code does not invent a profit | **Passed** |
| 1.5b Bootstrap | Average trade +1.1% to +4.5%. Unseen alone: −5.2% to +4.2%, no evidence either way. Without the best 32 of 881 trades there is no profit | **Passed** on all trades |
| 1.6 Parts removed, random entries | The real direction beats 99.6% or more of random ones on all trades, but only 67% on the unseen (30% with the index exits on). The break-even and trail carry half the profit. The 30% stop, the late take-profit, the runner lock and the index exits add little. The premium cap never bites | **Passed** on all trades |

Settings carry nothing over: the rank of 6,000 settings on the tuned years says almost nothing about their rank on the
unseen days (correlation 0.06). The best 1% did worse there than the average.

## 2. Can it be traded at these prices?

| Test | Result | |
|---|---|---|
| 2.1 Fill probability | 9,106 recorded quotes, 21 sessions. Half the spread is ₹0.23 (95th percentile ₹0.32), so ₹0.30 is fair for one lot. A resting buy fills 84% of the time, 74% at a breakout, and misses the best moves: filled ones gain ₹1.82 in 5 minutes, missed ones ₹8.74. **Keep crossing the spread** | Measured |
| 2.2 Market impact | Square-root law. At 10 lots profit factor 1.37, or 1.31 with the impact doubled | **Passed** |
| 2.3 Delay | Buying one minute late keeps 65% of the profit; the mark is 70%. Buying at the very next price keeps 96%, 5 minutes late 41%. Selling 1–3 minutes late costs almost nothing, but a stop filled at the worst price of its minute takes 30% of the profit | **Failed** |
| 2.4 Capacity | Still profitable at 2, 5 and 10 lots. Total profit stops growing near 200 lots (100 to 1,000 depending on the impact assumed). The best offer alone covers 10 lots only 22% of the time, so larger orders need splitting. The unseen days lose at any size | **Passed** |
| 2.5 Replay | On 5-second bars, 41 trades: same exit reason on all, average difference −₹0.25 a unit. Then v23.1's own trading loop on the 140 days since 28 May 2026: it traded on all 87 of the backtest's days and none of the other 53. Same contract on 83, and the same kind of exit on 82 of those | **Passed** |

Break-even slippage is ₹3.13 a side: ten times what is assumed.

## 3. Regimes and stress

| Test | Result | |
|---|---|---|
| 3.1 Regimes | No regime under 0.8. The weakest is a quiet market (VIX 12 or lower): 0.83 on 164 trades. By year 1.09 to 2.20. Of the 15 worst falls, 11 had a trade: 9 won, the worst lost 31% of the premium. Prices from a formula, not real ones, 2015–2020: 1.04, and 1.28 in the 2020 crash | **Passed** |
| 3.2 Reverse stress | The profit is gone if winners shrink 27%, or losers grow 37%, or the win rate falls from 46% to 38%, or quiet days rise from 19% to 76%. It takes about 17 average losers in a row to reach −30% on ₹1 lakh with one lot; the longest run seen is 9. A 5% jump against the trade with volatility halved: up to −34% | Measured |
| 3.3 Factors | After market, size of move, volatility, momentum and banks: +22 basis points of premium a day, t = 3.7. It does load heavily on big moves and first-hour momentum. Unseen days: negative, t = −0.7 | **Passed** on all days |
| 3.4 Other markets, same settings | BANKNIFTY 1.31 (171 trades), SENSEX 1.02 (396). Neither is distinguishable from zero, and SENSEX is 0.99 one strike deeper | **Passed**, narrowly |

## 4. Data

| Test | Result | |
|---|---|---|
| 4.1 Look-ahead | Every price after each decision was changed: 0 of 881 entries and 0 exits moved | **Passed** |
| 4.2 Missing days | All explained. Six days have no option prices, ten have no index minutes. Expired contracts are included, so no survivorship gap | **Passed** |
| 4.3 Other sources | 94% to 98% of minutes agree within 0.5%; the mark is 99%. 99.4% or more agree within 2%. Trading on the other sources' prices gives the same picture: 1.42 against 1.42, 1.32 against 1.36, 1.44 against 1.45. It does not change any verdict | **Failed**, harmless |

## 5. Operation

| Test | Result | |
|---|---|---|
| 5.1 Live against backtest | The live trades are on the VM. The tool is ready: `track.py`. The program's code against the backtest is done (2.5) | **Not run** |
| 5.2 Kill switches | See below | **Failed** |
| 5.3 Repeat runs | Two separate runs identical to the last bit | **Passed** |

The backend's own suite passes (1,689 tests). The faults were then put into **v23.1's own trading loop**, on a simulated Angel
with recorded prices, 6 trade days for each fault. The change log on the `claude/great-shannon-l6z5m7` branch calls v23.1 a
draft that v23.2 replaces. v23.2 has not been tested here.

| Fault | What v23.1 does | |
|---|---|---|
| Candles stop | Refuses to buy once the last candle is over 180 seconds old, or NIFTY is over 25 points from it | Good |
| One wrong price | Reads it again before acting | Good |
| No price at all for an open trade | Says so after 30 seconds | Good, by its self-test |
| Price frozen, option slides 60% in 10 minutes | Angel's resting stop sells | Good |
| **Price frozen, option jumps past the stop's limit** | Sees nothing wrong and gives no warning. Still held 25 minutes later on 5 of 6 days; sold at 15:10 | **Gap** |
| **Offer 15% above the last price** | Buys at market and pays it. It never looks at bid and offer before buying | **Gap** |
| **Angel refuses every sale** | Sends about **3,600 requests an hour**. The change log records Angel's limit as 1,000, after which every order is refused. It says v23.2 fixes this, and that v23 has the same fault | **Gap** |
| Angel refuses every buy | Keeps trying all day, up to 225 requests an hour. Never bought twice | Acceptable |

Loss limits, the losing-streak pause, the drawdown halt and the desk halt were tested on the newest program template and all block
new entries; v23.1 has the same limits in its code. The daily limit does not close an open trade: only the stop does. The control
plane's order gate (`backend/oms/risk.py`) works, but an uploaded program's orders do not pass through it. The newest template
has no candle-age check, so a new algorithm made from it would lack a guard v23.1 has.

**The program starts one candle earlier than the backtest.** At 10:15 it acts on the candle that closed at 10:15 (the 10:14 one). The
backtest and the lab begin with the next. It moves 71 of 881 entries to a minute earlier. Overall it makes no difference: profit
factor 1.38 either way, 0.85 instead of 0.93 on the unseen days. Nothing needs changing; the live record will differ on those days.

## 6. Paper, pilot, full size

`track.py` compares live trades with the backtest, in % of premium. It reports and changes nothing.

- **What it says about 2026.** Had it been watching from June 2026, trades fell below the 2-sigma band at the first look (trade
  20, 22 July) and below 3 sigma on 3 September. By 18 December they were back to −1.8 sigma.
- **How much to trust it.** If the edge is real, a 2-sigma alarm checked after every trade goes off falsely in 10% of 250-trade
  stretches (about 20 months).
  If the edge is gone, it notices in 29% of cases by trade 60 and 72% by trade 250. **A quiet first 60 trades proves nothing.**
- Telling the backtest's edge from no edge takes about 360 trades, over two years; if only half of it is real, 1,440.

## 7. Which version is best

`research/validation/versions.py` rebuilds every set of trading rules from the change log and runs them on the same days, one lot each.
Profit factor, ₹0.30 slippage unless stated. v8, v13–v16, v19.1 and v21–v23.2 (except v22) changed sizing, order handling or the
display, not the trades. v9 and v10 are within 0.03 of v7 on both halves. Nothing separate is recorded for v1–v6: "before v7" is the
old exits, kept in the retired built-in engine.

| | before v7 | v7-v8 | v11 | v12-v16 | v17 | v18 | v19 | v20-v23.2 | v22 |
|---|---|---|---|---|---|---|---|---|---|
| May 2021 – May 2026, the years they were built on | 1.01 | 1.02 | 1.15 | 1.22 | 1.21 | 1.31 | 1.40 | 1.48 | 1.53 |
| **Unseen days** (144 trades; 181 before v11) | 0.88 | 0.95 | 0.99 | 1.01 | 1.13 | 1.11 | 1.01 | 0.93 | 0.86 |
| Unseen: January – May 2021 | 1.33 | 1.24 | 1.24 | 1.32 | 1.26 | 1.16 | 1.22 | 1.03 | 1.04 |
| Unseen: June – December 2026 | 0.74 | 0.86 | 0.88 | 0.88 | 1.06 | 1.09 | 0.91 | 0.87 | 0.77 |
| Quiet market | 0.88 | 0.84 | 0.74 | 0.87 | 0.93 | 0.96 | 0.99 | 1.08 | 1.06 |
| Wild market | 0.89 | 0.88 | 1.07 | 1.09 | 1.05 | 1.14 | 1.21 | 1.21 | 1.24 |
| NIFTY falling | 0.87 | 0.96 | 1.06 | 1.06 | 1.11 | 1.22 | 1.25 | 1.29 | 1.27 |
| Buy one minute late | 0.98 | 1.00 | 1.12 | 1.16 | 1.18 | 1.26 | 1.31 | 1.36 | 1.39 |
| Stops fill at the worst price of the minute | 0.96 | 0.91 | 1.00 | 1.08 | 1.06 | 1.14 | 1.20 | 1.25 | 1.28 |
| ₹1 slippage each way | 0.92 | 0.93 | 1.03 | 1.10 | 1.12 | 1.19 | 1.23 | 1.27 | 1.29 |
| BANKNIFTY | 0.86 | 1.15 | 1.06 | 1.18 | 1.22 | 1.24 | 1.31 | 1.40 | 1.35 |
| SENSEX | 0.84 | 0.94 | 0.84 | 0.92 | 0.90 | 0.89 | 0.94 | 0.99 | 1.01 |

- **No version is best in every scenario.**
- On the years they were built on, each version from v18 to v22 beats the one before. On the unseen days the order reverses after
  v17: 1.13, 1.11, 1.01, 0.93, 0.86. That is what over-fitting looks like.
- The reversal is not proven either. v18 and v23.2 end differently on 49 unseen trades; v18 was better on 22 of them, and its lead
  comes from a few large winners. v23.2 minus v18 lies between −3.1% and +0.3% of premium a day (95% range).
- v22 has the best figures on the old years and the worst of all on the unseen ones. It stays rejected.
- For handling Angel's failures v23.2 is the best on record, by the change log's own tests. It has not been tested here.
- Going back to v17's or v18's exits because of these unseen days would be choosing settings on them. Section 8 tests all of them on
  other trades.
- Check on the rebuild: the profit change at each step from v16 to v22 is within 7 points of what the change log recorded
  (−3%, +47%, +15%, +10%, +7% against −2%, +40%, +14%, +9%, +6%).

## 8. The call

The owner ruled out paper trading and asked for a decision. The rule for it was committed before any result
([PLAN.md](../research/validation/PLAN.md), "the rule for the decision"); `research/validation/decide.py` runs it.

**Version: v23.2. Real money: none.** Section 9 later changed the second part to one lot, on conditions.

### Which version

Average trade after costs, % of the premium paid:

| | Trades | v12-v16 | v17 | v18 | v19 | v20-v23.2 | v22 |
|---|---|---|---|---|---|---|---|
| Old years: every exit was built on these | 737 | 1.65 | 1.65 | 2.55 | 3.07 | 3.44 | 3.65 |
| A: NIFTY, contracts 7-8 days from expiry, which the program skips | 513 | -0.76 | -0.59 | 0.02 | 0.38 | 0.97 | 1.11 |
| B: SENSEX and BANKNIFTY after 27 May 2026, and their 7-8 day contracts | 428 | 1.45 | 1.60 | 1.71 | 1.42 | 1.11 | 1.30 |
| F: NIFTY days outside the old years | 144 | 0.44 | 1.72 | 1.54 | 0.44 | -0.58 | -1.22 |
| **All fresh trades (A + B + F)** | 1,085 | 0.27 | 0.58 | 0.89 | 0.80 | 0.82 | 0.88 |
| C: SENSEX and BANKNIFTY to 27 May 2026, which the studies had used as a check | 567 | 0.15 | -0.09 | -0.08 | 0.41 | 1.00 | 1.20 |

- **No other version passed all four checks against v23.2, so v23.2 stays.** v18 was behind it on the trades counted as untouched
  (A + B). v22's small lead is gone without its three best trades.
- **It is close to a tie, and the plan had a mistake in it.** 476 of the A trades were not fully unseen: v11's study had seen that
  they lost money with the old exits, which is why the program skips them. Corrected for that, v18 trails v23.2 by 0.08% a trade on
  A + B instead of 0.25%. With those trades left out, the same rule picks v17, and v18 passes too.
- **Tuning the exits does not carry over.** Over 3,000 random exit settings, 18% of an advantage on the old years shows up on the
  fresh trades (95% range -21% to 41%).
- Choosing a version by its latest results is worse than guessing: on the fresh trades, the best version of one half of the time is
  below the middle on the other half 78% of the time.

### Whether to trade it

- **The nearest thing to the live trade makes nothing.** On contracts 2-6 days from expiry outside the old years (775 trades) the
  average is +0.1% of premium (95% range -1.7% to +1.9%), with a 55% chance that it is above zero. For that the rule allows one lot at
  most, with a fixed loss at which it stops for good.
- **That fixed loss was already passed.** It is 3.57 average premiums below the best point for one lot; a year as good as the
  backtest falls that far 1 time in 20. One lot started on 28 May 2026 passed it on 3 September and was 4.79 down on 23 September.
  The deepest fall in the five old years was 3.42. If the backtest were true, 87 trades would fall that far 3 times in 1,000.
- **No version escaped it.** v12 to v22 all passed the line between 7 August and 3 September.
- **From one lot to none is judgement.** The committed rule allows one lot at most, and did not say what to do if its stop line had
  already been passed. A strategy past the line at which it would be shut for good is not started again without new evidence.
- The 55% does not survive a harder look: 46% buying one minute late, 24% at triple slippage, 18% if stops fill at the worst price of
  the minute, and 9% without the SENSEX and BANKNIFTY trades the studies had used (208 trades left).

| A year at one lot, in average premiums | Expected | Luck, either way | Sharpe |
|---|---|---|---|
| If the old years were true | +5.1 | 3.2 | 1.59 |
| All fresh trades | +1.2 | 2.8 | 0.44 |
| Nearest to the live trade | +0.2 | 3.1 | 0.05 |
| Fresh NIFTY days | -0.9 | 3.0 | -0.29 |

### If it is kept on anyway

- v23.2's order handling, not v23's, and one lot.
- Neither needs a change to the program. It buys one lot per Rs 1,00,000 of balance, so a balance under Rs 2,00,000 holds it at one
  lot. Its own -30% halt sits on the line above when the balance is about 12 average premiums.
- After that halt a deposit starts it again: the peak moves up with the money, so the fall shrinks (checked on v23.1's own functions:
  -30.3% became -26.9%).
- Expect to reach the line within a year 39% of the time if the future is like the 775 trades, 50% if it is like the fresh NIFTY days.

### v18's exits with v23.2's safety

Asked on 23 December 2026. v18 and v23.2 buy the same option at the same minute, so the mix is v23.2 with two early exits switched
off: v19's failed-breakout exits and v20's previous-day level exit. The marks were committed first; `research/validation/account.py`
runs a whole account under the program's own size, limits and halts, at its real first candle (10:14).

**No. It failed all four marks.** One lot, from a balance of Rs 1,55,000:

| | v18's exits | v23.2's exits |
|---|---|---|
| Started on 28 May 2026 | -30% halt on 4 September | -30% halt on 3 September |
| A year drawn from the 775 trades nearest to the live one: in profit | 47% | 51% |
| The same: reaches the -30% halt | 41% | 28% |
| Average trade on those 775, % of premium | +0.2 | +0.2 |
| Of those, trades that lose 28% or more of the premium | 29% | 13% |
| Average trade on the 144 fresh NIFTY days, % of premium | +0.8 | -1.4 |

- From Rs 2,00,000: halted on 17 and 18 September; 36% and 38% of years in profit; 44% and 27% halted.
- The average is the same and the ride is rougher: without the early exits, losing trades run on to the stop.
- v18's exits did better on the fresh NIFTY days, ahead in 83% of drawn years. On the 775 trades they are ahead in 46%, on the old
  years in 20%.
- **It gives up a little safety.** The two early exits read NIFTY's candles, not the option's price. While that price is frozen, only
  they, the stop resting at Angel and the 15:10 close can still sell. With the price frozen and the option down 60% at once, the trade
  was still open after 30 minutes on 6 of 6 days without them, 5 of 6 with them.
- **It can be built.** v23.1 with the two switches off traded on all 87 of the backtest's days since 28 May 2026 and on none of the
  other 53: same contract on 83, the same kind of exit on all 83. The other fault runs came out as v23.1's did, its request flood
  included. 12 self-test checks of the two exits would have to change. v23.2's own file has not been available here.
- **The entry is not worthless** (`direction.py`, written after the results). At the same minute, with v18's exits, coin flips between
  call and put beat the program's side in 1 to 2 runs of 100 on the fresh trades. On the 775 nearest to the live one they beat it in
  21 to 26 of 100, and after costs nothing is left there.

### What would change the call

Rules that pass this checklist on trades they were not built on. More tuning of these exits is unlikely to get there. Section 9
ran v23.2 unchanged on option prices no test had used, and the call changed to one lot. Section 10 ran the program file itself, and it
changed back.

## 9. Two years and five years on option prices no test had used

The owner asked for v23.2 on completely new data. The costs, the marks and the three conditions that would change the call were
committed before any result ([PLAN.md](../research/validation/PLAN.md)). Only v23.2 was run, so these prices stay unused for any
other version.

**All three conditions were met. The call moves from no real money to one lot, no more, once v23.2's own file has been tested.** (It was,
as v24: section 10. One condition was then missed.)

| Condition, committed before the run | Needed | Result | With the days the archive lacks |
|---|---|---|---|
| Chance that the average trade makes money, NIFTY 2017-2020 | 80% | 99% | 97% |
| The same, pooled with the 775 trades nearest to the live one | 80% | 83.5% | 87% |
| An account from Rs 1,55,000 in 2019-2020, the program's own size and halts | no -30% halt | no halt, fell 8% | no halt, fell 22.5% |

### Results

NIFTY's own options (Zenodo record 10899828), one lot, Rs 0.30 slippage a side, today's charges:

| | Trades | Won | Average trade, % of premium | 95% range | Profit factor | Chance it makes money |
|---|---|---|---|---|---|---|
| 2 years, 2019-2020 | 65 | 48% | +7.0 | +0.9 to +14.1 | 2.51 | 99% |
| 4 years, 2017-2020 | 124 | 47% | +4.5 | +0.6 to +8.8 | 2.06 | 99% |
| 5 years: those and the 144 trades of sections 7 and 8 | 268 | 40% | +1.4 | -1.5 to +4.3 | 1.17 | 82% |

- **Only four new years exist.** The fifth is the 144 trades already tested.
- By year: 2017 +0.1% (31 trades), 2018 +3.6% (28), 2019 +13.3% (34), 2020 +0.1% (31). Without 2019 the average is +1.2%.
- The ten best trades made 98% of the four-year profit.
- Losing half of each year's measured buy/sell gap a side: +6.3, +3.9 and +0.8. Buying one minute late: +8.2, +5.1 and +1.5. The other
  side at the same minute: -1.3, -1.4 and -1.2.
- On options more than 6 days from expiry, which v23.2 does not buy: -0.2% over 672 trades.
- **Options on 55 NSE stocks**, also never used, 0.5% slippage a side: +0.1% over the last 24 expiries (2,097 trades, chance 57%) and
  -0.2% over all 40 (2,892 trades, 40%). Bought at the option's next trade instead: -1.2% and -1.5%.

### The two-year figure flatters the rules

Checked after the results, with `every_day.py`. The archive holds options near a month-end expiry only, about three days a month.
In 2019-2020 that is 65 of the 275 trades v23.2 could have made. The other 210 were priced by test 3.1's formula on NIFTY's real minutes.

- On the 122 days with both prices the formula is close: +3.5% a trade against the real +4.2%, correlation 0.87.
- **The 210 missing trades average +0.85%**, profit factor 1.04, with a 71% chance that they make money.
- **Counting every day, two years are 275 trades at +2.3%**, profit factor 1.30, not 65 at +7.0%. The account falls 22.5% from its best
  point on the way, not 8%. The three conditions still hold (last column of the first table).
- Where real prices exist for both kinds of week, month-end weeks also did a little better: +4.8% against +3.2% on the old years, and
  -0.8% against -1.5% on the 144.
- The path of the index was not new: test 3.1 had used it once, with formula prices. The real option prices were new.

### Why one lot and no more

Ten trades made nearly all of the four-year profit and 2019 alone made three-fifths of it. Stock options made nothing worth having. The
87 trades since 28 May 2026 average -2.3%. If the -30% halt ever comes, the call is to stop for good.

### Repairs and mistakes

- Two faults in the archive were repaired: 37 opens stored divided by 100, and one month's files with another contract mixed in. Without
  the repairs the conditions read 96%, 81% and no halt.
- The first account run sat out the wrong day after four losses. The corrected run gains 28% instead of 20% and falls 8% instead of 6%.
- The first stock run started an hour late each day: -0.6% over the 40 expiries became -0.2%.

## 10. The file that is to be armed

On 23 December 2026 the owner sent the program file itself: v24. The marks for the file, for the edge and for the call were committed
before the runs they judge ([PLAN.md](../research/validation/PLAN.md), last part). Here the file's own loop makes every trade, on a
simulated Angel with recorded prices. The file is private and not in this repository.

**The file does what it should. The edge is not established: 79% where 95% was needed. One of the three conditions for one lot
failed, 79.2% where 80% was needed. By the rule committed before the run, the call goes back to no real money.**

### Is there an edge?

One lot, Rs 0.30 slippage a side and today's charges. A resting stop fills at the first moment the price touches it.

| The file's own trades | Trades | Won | Average trade, % of premium | 95% range | Profit factor | Chance it makes money |
|---|---|---|---|---|---|---|
| 2017-2020 | 124 | 44% | +3.8 | -0.2 to +8.2 | 1.86 | 97% |
| December 2020 to May 2021 | 57 | 37% | +0.6 | -4.9 to +6.1 | 0.99 | 58% |
| Since 28 May 2026 | 87 | 33% | -2.1 | -8.0 to +4.2 | 0.81 | 24% |
| **All 268 it was not built on** | 268 | 39% | **+1.2** | -1.7 to +4.3 | 1.14 | **79%** |
| The years it was built on | 737 | 47% | +3.5 | +1.7 to +5.4 | 1.49 | over 99% |

- **The mark was 95%. 79% is "not established"** on the scale committed before the run.
- Without the best 3 of the 268 trades no profit is left; without the best 10 it is a clear loss.
- With every stop filled at the worst price of its minute: +0.6%, profit factor 1.07, chance 67%.
- Resampled by month, or trade by trade, the chance is 76% to 79%.
- If the edge really is +1.2% a trade, showing it at 95% takes about 2,600 trades, some 17 years. If the years it was built on were
  true, about 300 trades would do, some two years.

### The three conditions for one lot

| On the file's own fills | Needed | Result |
|---|---|---|
| Chance that the average trade makes money, 2017-2020 | 80% | 97% |
| The same, pooled with the 775 trades nearest to the live one | 80% | **79.2%, failed** |
| An account from Rs 1,55,000 in 2019-2020, on the file's own saved state | no -30% halt | no halt, fell 8% |

- **It missed by less than a point.** Ten other random draws gave 78.9% to 79.8%. The line was fixed before the run, so it holds.
- It hangs on one assumption, also fixed before: that SENSEX and BANKNIFTY trades would lose to real fills what the file's NIFTY trades
  lose. Without it the figure is 82%. The backtest alone gave 83.5% (section 9).
- **What would change the call:** the same three conditions, met on more trades. New days can be tested without paper trading: the file is
  replayed on each month's recorded prices, about 12 trades a month.

### What failed, what it means, and what would have to change

A fix counts only if it is chosen on the years the rules were built on, every test that passes now still passes, and it is then tried
once on days it has not seen, with the mark written first. The ideas below were tried on the old years only (`fixes.py`).

| Test | Result | Mark | What failing means | What would have to change |
|---|---|---|---|---|
| **Edge on the days it was not built on** | 79% | 95% | The profit there can still be luck: without its best 3 trades nothing is left | The average new trade has to make about +2.5% of premium, twice the +1.2% it makes. The work is in the entry |
| **Pooled with the nearest SENSEX and BANKNIFTY trades** | 79.2% | 80% | The average is too thin to risk even one lot | The same |
| 1.1a Deflated Sharpe | 0.02 | 0.95 | After 777,845 tried settings, luck alone finds a better one | Nothing in the program: these judge the search, not the rules. Freeze the rules and judge them on new days |
| 1.3 White, Hansen | 0.11, 0.053 | 0.05 | The best rule may only be the luckiest | The same |
| 1.2 Cross-validation | 89% | 90% | On 1 of 9 paths, settings picked on the rest lost money | The same, with fewer settings to pick |
| 1.4 Settings moved | 55% keep half, none of 2,000 is better | 90% | They sit on a peak. The first minute alone, moved by 5, costs 18% to 23% | An entry that does not hang on one minute |
| 2.3 A minute late | 65% | 70% | A third of the profit is made in the first minute after the breakout | Leave out quiet days: 74% becomes 79% on the old years |
| 4.3 Other price sources | 94-98% | 99% | The sources differ slightly. The trades come out the same: harmless | Nothing in the program. The exchange's own minute prices would settle it |

- **Now passed:** 5.2, the kill switches. v23.1 and the template failed it. v24 passes every mark set for it, with one gap left (below).
- **Weak:** 1.1b, 15% to 23% where 10% is good. **Not run:** 5.1, live against backtest, which needs the live trades file.
- **The entry carries over at half strength.** On the old years the side it picks makes +3.6% and the other side -1.2%; no coin flip
  of 20,000 beats it. On the new days it is +1.4% against -1.2%, and 5% of coin flips beat it. Exits are not the place to look: 18% of
  an exit's gain carries over (section 8).
- **Leaving out quiet days** (India VIX at 12 or lower the evening before) is the one idea that helped: 146 fewer trades, profit factor
  1.51 to 1.65, the same total profit. It cannot carry the edge test alone: it touches 34 of the 268 new trades, which would have to
  average -9%. Their results were not looked at here, but test 3.1 had already counted 18 of them, so only 2017-2020 and days still to
  come can judge it fairly.
- **The start minute was not cured.** The middle of the flat part is the live setting itself, and buying only breakouts that are new at
  that minute barely helps.
- **One gap is left in the order handling:** a frozen price with a jump past the stop (last row of the table below). Selling when
  NIFTY's move puts the option under its stop would close it. That is a new exit rule: the owner's decision, and a backtest first.

### Does the file do what it should?

**It passes every mark set for it.**

| Test | Result |
|---|---|
| Its own self-test, with Angel's library | 382 of 382 |
| Against v23.1 | Every entry, exit, size and halt function and setting is the same. The changes are in the handling of orders and lists |
| All 1,005 recorded days with a backtest trade | It traded on every one: the same contract on 992, and the same kind of exit too on 971. No trade left open, no errors, no false guard message, at most 34 order requests in a day |
| The other 53 days since 28 May 2026 | No trade |
| Its own state over months | From Rs 1,55,000 on 28 May 2026 it stopped buying at -30% after the trade of 2 September; from Rs 2,00,000 after that of 18 September. It sat out the session after every four losses in a row |
| Size | 1 lot under Rs 2,00,000, 2 from there, 3 at Rs 3,10,000, never more than 10 |
| Halts | No buy 31% under the peak, at the weekly limit, or with Halt new entries pressed. Buys 29% under the peak |
| Stopped or killed with a trade open | Stop sells within 5 seconds. Killed and started again, it takes the trade up, with its stop still resting, and does not buy twice |
| Candles more than 3 minutes old | No buy on 6 of 6 days |
| Offer 15% above the last price | No buy on 6 of 6 days; at 2% above it buys |
| Every sale refused for an hour | 317 order requests in the busiest hour. v23.1 sent about 3,600; Angel's limit is 1,000 |
| Price frozen, option slides 60% | The stop at Angel sells; a message comes after 3 minutes |
| Price frozen, option jumps 60% past the stop at once | **Still held after 30 minutes on 5 of 6 days, closed at 15:10.** New: a message after 3 minutes |

### What this corrects

- **The backtest was right about the size of things.** Over the 1,005 trades the file makes 0.12% of premium less a trade than the
  backtest, most of it on trailing stops and on the early failed-breakout exit.
- `account.py` moved the peak on closed trades only. The program's own peak also counts an open trade's gain, up to 9.5% above the
  highest closed balance in 2019-2020. The halts above are the program's own.
- A deposit after the -30% halt starts it buying again. Run on the file: halted after 2 September, buying again on 16 September once
  money had come in.

### What is still not known

v24 has never traded on the real Angel. How Angel's own lists and answers behave when it is under strain is only simulated here.

## 11. v25, the trend-day entry

On 26 December 2026 the owner sent program v25 and asked for every test again, with a pre-mortem. It keeps v24's contract, size, stops,
exits, halts and order handling. Its entry is new: from 11:45 to 13:59 it buys the side NIFTY has moved to, once that move is 1.75
times its usual size since the previous close. That is about 48 trades a year instead of 147. The marks were committed before these
runs ([PLAN.md](../research/validation/PLAN.md), last part). It was not a blind test: the session that built v25 had published its own.

**The edge test just passes: 95.7% where 95% was needed. It is a thin pass, and it fails once the three rules tried on these days are
counted. The three conditions for one lot are met. The file fails one safety mark: it buys on a wrong previous close. So: one lot at most,
and only with that fault fixed or checked by hand.**

### Is there an edge?

One lot, Rs 0.30 slippage a side, today's charges, the file's own trades on a simulated Angel. "New" means days the entry was not
chosen on.

| | Trades | Won | Average trade, % of premium | 95% range | Profit factor | Chance it makes money |
|---|---|---|---|---|---|---|
| 2017-2020 | 82 | 50% | +6.9 | +1.3 to +13.1 | 2.60 | 99.3% |
| December 2020 to May 2021 | 20 | 40% | +2.0 | -7.7 to +9.1 | 1.15 | 67% |
| Since 28 May 2026 | 28 | 25% | -3.5 | -13.7 to +8.7 | 0.69 | 26% |
| **All new NIFTY days** | 130 | 43% | **+3.9** | -0.5 to +8.7 | 1.48 | **95.7%** |
| The days v24 was judged on | 93 | 40% | +2.6 | -2.3 to +7.7 | 1.20 | 85% |
| New days of NIFTY, SENSEX and BANKNIFTY | 215 | 47% | +5.2 | +1.3 to +9.2 | 1.73 | 99.5% |
| The years it was built on | 239 | 44% | +2.6 | -0.2 to +5.4 | 1.47 | 96.6% |

- **It is a thin pass.** Other random draws give 95.4% to 95.8%, and whole quarters instead of weeks 92%. Two more average losses would put
  it back under 95%.
- **Two trades decide it.** My first run replayed only the days on which the rule engine trades: 128 trades, 93.9%. The mark asks for every
  trade the file itself makes. On 24 April 2017 and 27 August 2018 only the file trades, because the engine finds no price for its contract
  in the signal minute. Both buys were checked against the recorded prices; both won.
- **It fails when the tries are counted.** v25 is the third rule judged on these days. Deflated for three tries: 0.82, where 0.95 was needed.
- **Five trades carry it.** They made 92% of the new-day profit. Without the best 10 of 130 it is a loss.
- **Nothing since March 2026.** The last new high was on 19 March. The 28 trades since 28 May lost 3.5% each, with ten losses in a row
  from 17 July to 17 September. 2023 and 2025 made nothing either.
- **The entry does pick the right side.** On the 128 new trades the other side at the same minute loses, and 3.7% of 20,000 coin flips
  do as well. Since 28 May 2026 it does not: the other side would have made a small profit.
- **It hangs on the fills.** With every stop filled at the worst price of its minute: +2.8% a trade, chance 91%.
- **It did better than v24.** On the same new days v24's rules make +1.2% a trade in 380 trades, chance 81%, and their deepest
  fall is nearly three times as large.
- **The signal itself is visible on older index prices.** On NIFTY's index minutes of 2008 to 2014, on which nothing was chosen, the index went
  on in the signal's direction by 0.07% on average until 15:09 (540 signals, range -0.01% to 0.14%), and by 0.10% (0.05% to 0.16%) when it was
  sold as soon as the move fell back. BANKNIFTY 2010 to 2014: 0.12% and 0.14% (376 signals). Random entries: nothing. This is my own code and
  it agrees with the builder's test. It says nothing about option costs.
- **Why the builder's figures differ:** 99.4% counts SENSEX and BANKNIFTY too, which v25 cannot trade. On NIFTY alone it has 94.4% with its
  engine and 96.5% on the file's own trades: its replay misses two days after holidays, and trades on one day because a session is
  missing from its price history.
- Starting the program at five different minutes, 11:36 to 11:40, changes no trade.

### The three conditions for one lot

| On the file's own fills | Needed | v24 | v25 |
|---|---|---|---|
| Chance that the average trade makes money, NIFTY 2017-2020 | 80% | 97% | 99.3% |
| The same on all the new days, with SENSEX and BANKNIFTY | 80% | 79.2%, failed | 99.5% |
| An account from Rs 1,55,000 in 2019-2020, on the file's own saved state | no -30% halt | no halt, fell 8% | no halt, fell 7% |

### What failed, what it means, and what would have to change

Two columns for v25: the days v24 was tested on, December 2020 to December 2026 (287 trades), then every NIFTY day since 2017 (367).

| Test | Mark | v24 | v25 | v25, 2017-2026 | What failing means | What would have to change |
|---|---|---|---|---|---|---|
| **New days, three tries counted** | 0.95 | 0.53 | 0.82 | | The pass above can still be luck: three rules had a try | More new trades at this average. Nothing in the program |
| 1.1a Deflated Sharpe, all tries | 0.95 | 0.02 | 0.00 | 0.00 | After 778,545 tried settings, luck alone finds a better one | Freeze the rules and judge them on days still to come |
| 1.1b Overfitting (PBO) | 10% good, over 50% fails | 15% | 61% | 44% | The setting that looks best on half the days is often below average on the other half: tuning adds nothing | The same. Do not tune it further |
| 1.2 Cross-validation | 90% | 89% | 78% | **100%** | On 2 of 9 paths, settings picked on the rest lost money | The same |
| 1.3 White, Hansen | 0.05 | 0.11, 0.053 | 0.056, 0.073 | **0.013**, 0.083 | The best rule may only be the luckiest | The same |
| 1.4 Settings moved | 90% keep half | 55% | 88% | **92%** | Starting at 12:00 instead of 11:45 costs 44% of the profit | An entry that hangs less on its first minutes |
| 1.5b Bootstrap | above zero | +1.1% to +4.5% | -0.4% to +4.7% | **+0.6% to +5.6%** | Too few trades to rule out zero | More trades |
| 3.3 Factors | t of 2 | 3.7 | 1.7 | | Big market days explain much of the profit; the rest may be luck. Against factors one could trade it is 2.0 | More trades |
| 4.3 Other price sources | 99% | 94-98% | 93-98.5% | | Harmless: traded on the other prices, the results are nearly the same | Nothing in the program |
| **New: wrong previous close** | never buys on it | not used | buys | | See below | A small guard |

- **More failures than v24, from a third of the trades.** Most of these tests ask whether luck can be ruled out, and 287 trades in
  six years answer that less well than 881. With 2017 to 2020 added, cross-validation, White's test, the moved settings and the bootstrap
  pass. Hansen's test and the deflated Sharpe still fail, and overfitting lands between its two marks.
- **The builder reports 1.2 to 1.4 as passed.** It counts those years and compares v25 with 180 neighbours of its own entry. That way I get
  White 0.019, Hansen 0.007 and 9 of 9 paths too. The table compares it with 6,000 settings of entry, contract and exits, as for v24.
- **Now passed, and failed by v24:** a minute late (82% of the profit left, against 65%) and the pooled condition above.
- **Passed again:** noise, random entries (in 5 of 6 variants, 96% to 98%; the sixth, 79%, buys at a random minute of days already known
  to have a signal), 10 lots, the 5-second replay (only 7 trades), regimes, BANKNIFTY and SENSEX, look-ahead,
  missing days, repeat runs. **Not run:** 5.1, live against backtest.

### Does the file do what it should?

| Test | Result |
|---|---|
| Its own self-test, with Angel's library | 415 of 415 |
| Against v24 | Only the entry and what it needs is new. Its signal is the same as mine on all 2,479 sessions |
| All 367 recorded NIFTY days with a signal | It traded on every one: the same contract on 363, and the same kind of exit too on 353. No trade left open, no errors, no false guard message, at most 29 order requests in a day |
| All 258 new NIFTY days with a contract to buy and no trade by the engine | No trade on 256; the 2 others are the days above |
| Size and halts | 1 lot under Rs 2,00,000, 2 from there, 3 at Rs 3,10,000, never more than 10. No buy 31% under the peak, at the weekly limit, or with Halt new entries pressed. Stop sells within 5 seconds |
| Candles more than 3 minutes old, or an offer 15% above the last price | No buy on 6 of 6 days each; at 2% above it buys |
| Every sale refused for an hour | 317 order requests in the busiest hour; Angel's limit is 1,000 |
| No buy goes through | At most 36 requests in an hour, where v24 sent 90 to 225 |
| Price frozen, option slides 60% | The stop at Angel sells; a message comes after 3 minutes |
| Price frozen, option jumps 60% past the stop at once | Still held after 30 minutes on 6 of 6 days, closed at 15:10, with a message after 3 minutes, as in v24 |
| Ended without warning at any call to Angel around the buy and the sale, and started again a minute later (336 crashes on 8 trade days) | Never bought twice, never sold too much, left no trade and no order open. Once it did not buy at all: the order had not reached Angel |
| The same 336 crashes with the disk full as well | Never bought twice, never sold too much. But it does not manage the open trade any more, and says so: 145 of 214 crashes with a trade open, 32 of them without a stop at Angel |
| Angel's 36 days of candles refused, empty or not answered | No buy all day, 3 requests a minute at most. Refused until 12:30, it buys at 12:31 |
| The last session missing from them | No buy without Angel's own previous close. With it, it buys if the two are within 0.3% |
| **The last price in them 1% wrong, Angel's own previous close right** | **It buys on 11 of 12 days without a signal.** It writes "1% apart" in the log and trusts the candles |

**How far this reaches.** With the last price 1% wrong the program's own functions would buy on 412 to 460 of 590 quiet days, and take the
wrong side on about one trade day in ten. With 0.5% it is 188 to 245. It has not been seen in the data: on 1,482 real sessions the
last candle and the official close were never more than 0.68% apart. How often Angel's own candles are wrong is not known.
**A guard was proposed and declined** (see the decisions below): no buy that day when the two differ by more than 0.5%. It would have blocked 3 of the 1,482
sessions, none of them with a trade. On a trial copy it stopped every wrong buy of the row above and left the 6
normal trades as they were. It does not catch smaller errors: at 0.4% there would still be a wrong buy on 146 to 189 of 590 quiet days.
Asking for the signal from both closes would catch nearly all of them, but it moves or drops 45 of 285 normal trades.

### Pre-mortem

It is December 2027 and v25 has reached its -30% halt. What happened? Most likely causes first; the order is judgement, the evidence is above.

| | Cause | What guards against it now | Tested here | Still open |
|---|---|---|---|---|
| 1 | **The edge was luck** | The -30% halt and a small size | Yes, above: a thin pass | **Yes. No code can fix it** |
| 2 | **A long losing run, and the plan was changed halfway** | Only the -30% halt. In 367 trades the pause after four losses came 20 times and skipped three trades, two of them winners, because v25 trades about once a week. The weekly limit is out of reach at one lot: its worst week used 30% of it | Yes: ten losses in a row in 2026, no halt | **Owner:** decide beforehand what happens at -20% and at -30% |
| 3 | **It bought on a wrong previous close** | A line in the log. It buys all the same | Yes | **Owner:** the guard was declined; the check by hand below |
| 4 | **It crashed with a trade open and stayed down** | Angel's stop, and Angel's own square-off near the close. The server's restart is fixed on `test` and not yet on `main` | Yes: started again a minute later it took the trade up again in every one of 336 crashes on 8 trade days | **Yes: bring `main` and the VM up to `test`** |
| 5 | **The real Angel behaved differently** | None. New for v25: three requests for 36 days of candles before the open, and Angel's own previous close | No: every run here is on a simulated Angel | **Yes, until the first real trades** |
| 6 | **NIFTY jumped 5% against the trade at once** | None: a stop cannot help. It costs about 12% of Rs 1,00,000 a lot, 25.5% in the worst case, never more than the option cost | Modelled (3.2) | Only the size helps |
| 7 | **The price froze and the option jumped past the stop** | A message after 3 minutes | Yes: still held after 30 minutes on 6 of 6 days, closed at 15:10 | **Yes: a new exit rule, the owner's decision** |
| 8 | **It traded two lots, or a deposit started it again after the halt** | None: two lots from Rs 2,00,000, and money added after the halt counts as recovered | Yes | **Owner:** stay under Rs 2,00,000; no deposit after a halt |
| 9 | **The rules changed**: weekly expiries, the expiry day, market orders from algorithms | It buys only with an expiry 2 to 6 days away. A refused market sale goes again as a limit order | In part | Test again before trading under new rules |
| 10 | **It was tuned again on the same days** | None | PBO 61%: more tuning adds nothing | Judge changes only on days still to come |
| 11 | Bought twice, or left short, after a crash | A note of each buy on disk before it is sent | Yes: 336 crashes, before and after each call to Angel around the buy and the sale. It never bought twice, never sold too much and left nothing open. The same 336 crashes with a full disk: again never twice, but it no longer knows its own trade. It says so once and leaves it alone: 145 of the 214 crashes with a trade open, 32 of them without a stop at Angel | A full disk and a crash together: sell the trade by hand. Angel squares it off near the close |
| 12 | Angel refused every sale and the program flooded it | Tries are spaced out | Yes: at most 317 requests in an hour, the limit is 1,000. 27 to 36 when no buy goes through (v24: 90 to 225) | |

## For the owner to decide

1. **Decided on 26 December 2026: no guard against a wrong previous close. v25 stays as it is.** The same check can be made by hand. At
   09:16, long before the first possible buy at 11:45, v25 writes a line that starts with "PREVIOUS CLOSE" in the Journal. When it says that
   the two figures are more than 0.50% apart, Halt new entries keeps it from buying for the rest of that day; an open trade is still
   managed, and the halt is gone the next day. No message is sent, so it has to be looked at. Tested on 6 days without a signal, with a
   close that was 1% wrong: left alone it bought on all 6, with the halt pressed at 09:30 on none.
2. **Whether to follow the call at the top.** Nothing was halted or started from here.
3. **If v25 is armed:** one lot, which means a balance under Rs 2,00,000; stop for good at the -30% halt; no deposit after it.
   Bring `main` and the VM up to `test` first, outside market hours, so that a crashed program is started again.
4. **Do not pick new settings from the new days,** and do not tune the entry again on the old ones.

## What this cannot show

No public order-by-order feed exists for these options, so queue position is estimated from quotes. There are no NIFTY
minute or option prices for the 1970s or 2008, and those for 2017-2020 cover month-end expiries only. Barra and Axioma factors are licensed; simple Indian ones stand in. The program was
run against a simulated Angel, never the real one, and minute prices do not show what happened inside the minute. The unseen sample is small: it neither proves nor rules out an edge.
