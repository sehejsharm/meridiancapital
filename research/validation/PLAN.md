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

---

# v23.2 on data nobody here has used: 2 years and 5 years, written before any result (23 December 2026)

The owner asked for v23.2 to be traded on completely new data for 2 years and for 5 years. No version was built on, and no study or
test here has used, the option prices below. Only v23.2 is run, so the data stays unused for any other version.

| Set | What it is | 2 years | 5 years |
|---|---|---|---|
| N | NIFTY's own options, January 2017 to December 2020 (Zenodo record 10899828, one-minute trades). Not downloaded yet: the site needs the owner's permission. NIFTY had weekly options from February 2019, monthly ones before | 2019-2020 | 2017-2020, which is 4 years. With the 144 NIFTY trades outside the tuned years, already tested in sections 7 and 8, it makes 5; those are shown apart |
| K | Monthly options on 55 NSE stocks, July 2021 to March 2026, 40 expiries (the source has none from April 2024 to August 2025) | The last 24 expiries | All 40 |

NIFTY's index path for 2015-2020 was used once before, with option prices from a formula (test 3.1). Its real option prices were not.

**Rules:** v23.2's own, at the program's real first candle (10:14): entries, exits, 2-6 days to expiry, one trade a day. N is run like
every NIFTY day before it: Rs 0.30 slippage a side, premium cap Rs 600, a lot of 65.

**What had to be set for stocks**, from NIFTY's trades and from which contracts traded, before any result was computed:
- Contract: in the money, delta nearest to 0.64 and between 0.50 and 0.80, traded in the signal's minute. On NIFTY v23.2 buys a delta
  of 0.56 to 0.74, middle 0.63. "Two strikes in the money" cannot be copied: the source has only some strikes. No such contract, no
  trade; that leaves 62% of the signals.
- Slippage: 0.5% of the premium a side. The same measure of the buy/sell gap reads three times NIFTY's on these contracts (2.8% of the
  price against 0.9%), and NIFTY's Rs 0.30 is 0.16%. Harsh case: 1.4% a side, the measured gap taken at face value.
- A sale when the contract is not trading fills at its next trade, or at the lower of its last price and its value if exercised when it
  does not trade again that day. The premium cap is off, as for SENSEX and BANKNIFTY. Fixed costs are those of one average NIFTY lot.

**Measure:** the net result as a share of the premium, averaged over trades. Chances and ranges: whole calendar weeks resampled for N;
whole expiry months, all stocks together, for K, because stocks move together.

**Marks**, the table used for the call before: the chance that the average trade makes money after costs is 95% or more, 80% to 95%,
50% to 80%, or under 50%. Given for each set and each window.

**The call "no real money" changes to "one lot" only if all three hold:**
- N, 2017-2020: that chance is 80% or more;
- N pooled with the 775 trades nearest to the live one: 80% or more;
- an account started from Rs 1,55,000, with the program's own size and halts, does not reach its -30% halt in 2019-2020.

K alone cannot change the call: it is another kind of contract, dearer to trade. If N cannot be had, the call stays.

**Reported, not used to decide:** results by year, month, exit, side, days to expiry, weekday, time of entry, volatility and stock; the
harsh costs, no slippage, buying one minute late; the side picked against the other side at the same minute; whole accounts.

**Correction, same day, after the first run of set K:** that run restarted the 90-minute channel each morning, so no trade could
start before 10:45. v23.2's channel runs across sessions and it can buy from 10:15, which is the rule set above. The store now carries
the 90 candles before each open. The first run's average trade was -0.57% over all 40 expiries and -0.28% over the last 24; the
corrected one is -0.17% and +0.14%. Nothing else was changed. Three stock-days whose candles stop before 15:10 were dropped.

**Set N, now downloaded; written before any result (23 December 2026).** The archive has monthly expiries only: 47 of them, January
2017 to December 2020, none for January 2018. Its clock and prices agree with the index through put-call parity in all 47 months.
Coverage, the only thing looked at so far:
- **N, v23.2's own window** (2-6 days to expiry): about three days a month. 130 signals, 125 with the contract trading in that minute:
  31, 28, 34 and 32 a year. 2 years = 2019-2020; 4 years = all; "5 years" adds the 144 NIFTY trades of sections 7 and 8, shown apart.
  In 2017 and 2018 this is everything v23.2 could have traded, because weekly options started in February 2019; in 2019-2020 it is
  about a quarter. The three conditions above are judged on this set.
- **M, every trading day:** the same rules on the nearest monthly option at least 2 days from expiry, 2 to 45 days left. 968 signals,
  799 with the contract trading in that minute. This is not v23.2's window, so it cannot change the call. It is reported because it is
  the only record of these rules on NIFTY itself that covers whole years nobody has used.

Costs for both: Rs 0.30 a side and today's charges; harsh case: half the measured buy/sell gap of the contract's own year on each side.
Chances: whole calendar weeks resampled.

**Changes after the first run of set N, same day.** The first run showed a trade that lost 100% of its premium, which a 30% stop does
not allow. It was a fault in the archive: on 25 February 2020 at 12:44 the opens of 37 options are stored divided by 100. They were
multiplied back. A search of all 16 million candles for prices the index cannot explain, in both directions, found one more: until 30
March 2017 the April 2017 files mix in the March contract; those rows were dropped (two days of set M, none of N). The last three days
of 2020 were also removed, because the store used before already holds them. The marks and rules did not change.

| Set N | Trades | Average trade | Chance |
|---|---|---|---|
| First run, 2017-2020 | 125 | +3.86% | 96% |
| Faults repaired | 125 | +4.52% | 99% |
| Overlapping day removed | 124 | +4.50% | 99% |

Pooled with the 775: 81%, 84%, 84%. All three conditions pass in each version.

**A correction to the account run, made after its first result.** After four losses in a row the program sits out the next session,
traded or not. `detail.py` skipped the next trade in the list instead. The archive has about three tradable days a month, so that was
often a trade weeks later. It now counts real sessions. The correction raised the result: over 2019-2020 the account's gain went from
+20% to +28% and its deepest fall from 6% to 8%. No trade changed, and the third condition passes either way. The first two do not use
the account.

**A check added after the results: the days the archive lacks.** Set N covers 65 of the 275 trades v23.2 could have made in 2019-2020.
`every_day.py` prices the other 210 (from 11 February 2019, NIFTY's first weekly options) with the formula of test 3.1. It was not
planned, and its prices are not real, so it cannot change the call; it shows how to read the result. The 210 average +0.85%, so the
+7.0% of the 65 flatters the rules. With them the conditions read 97%, 87% and no halt, the account falling 22.5%.

---

# The file that is to be armed (v24): what passes, and what counts as an edge (written 23 December 2026, before the runs it judges)

The owner sent the program file itself. Until now the rules were judged by a backtest; here the file's own loop makes every trade, on a
simulated Angel with recorded prices. **Known before this was written:** its self-test, the fault runs, and its 87 trades since 28 May
2026 with a stop filled at the worst price of its minute. Those 87 do worse than the backtest, which fills a stop exactly at its
trigger. The truth is in between, so a second fill is added: inside a minute the price moves in lines from open to one extreme to the
other to close, and a resting stop fills at the first second at or under its trigger. That one decides; the worst price is reported too.
Both lose a further Rs 0.30 a side and today's charges.

**The file passes if**
- its own self-test passes in full;
- over every recorded day with a backtest trade it trades on 95% of them and buys the same contract on 90%, never ends a day with a
  trade open and never sells more than it holds;
- it does not buy on candles more than 3 minutes old or at an offer 15% above the last price, says so when an open trade's price stands
  still, and sends fewer than 1,000 order requests in any hour when every sale is refused;
- run for months on its own saved state, it stops buying at -30% from the peak and sits out the session after four losses in a row.

**There is an edge only if** the chance that the average trade makes money after costs is 95% or more on the 268 NIFTY trades the rules
were not built on (2017-2020, December 2020 to May 2021, and since 28 May 2026), whole calendar weeks resampled. 80% to 95% is
promising, not proven; 50% to 80% is not established; under 50% is none.

**The call stays at one lot only if** section 9's three conditions also hold on the file's own fills: 80% on 2017-2020; 80% on those
pooled with the 775 trades nearest to the live one (the 631 on SENSEX and BANKNIFTY, which the file cannot trade, lose per kind of exit
what the file's NIFTY trades lose against the backtest); and no -30% halt in 2019-2020 from Rs 1,55,000. If one fails, the call goes
back to no real money.

---

# v25, the program with the trend-day entry: the whole checklist again (written 26 December 2026, before any run of mine)

The owner sent program v25 and asked for every test again, with a pre-mortem. Its order handling, size, stops and halts are v24's; its
entry is new: from 11:45 to 13:59 it buys the side NIFTY has moved to once that move is 1.75 times its usual size since the previous
close. **This is not a blind test.** The session that built v25 published its own results on branch `test` (99.4% on three markets
together, 94.4% on NIFTY alone, 83.6% on the days v24 was judged on, -2.2% a trade on NIFTY since 28 May 2026). I had read them when I
wrote this. So no mark here is new: each is the one v24 was judged by. The signal, the engine and the price files are my own, except
the 2020 option prices, which I download and check again.

**Days v25 was not built on.** Its entry was chosen on options of NIFTY, BANKNIFTY and SENSEX from 24 May 2021 to 27 May 2026 and on index
prices of 2015 to 2026 without the days below.

| Set | What it is |
|---|---|
| A | The days of the 268 trades v24 was judged on: NIFTY 2017-2020 (month-end options), 29 December 2020 to 23 May 2021, since 28 May 2026 |
| B | NIFTY's weekly options of 2020 on days that are not in A (Kaggle) |
| C | BANKNIFTY's weekly options, January 2020 to 23 May 2021 (Kaggle) |
| D | SENSEX and BANKNIFTY after 27 May 2026 |

**There is an edge only if** the chance that the average trade makes money after costs is 95% or more on A + B: every NIFTY day with real
option prices that the rule was not built on, the file's own trades, whole calendar weeks resampled. The same scale as before: 80% to 95%
promising, not proven; 50% to 80% not established; under 50% none. A alone, the test v24 failed, is shown next to it, and v24 on A + B.
SENSEX and BANKNIFTY do not decide it, because the program cannot trade them.

**One lot only if** the three conditions v24 was held to are met: 80% on NIFTY 2017-2020; 80% on all the days nobody built on together, A + B
+ C + D (v24's pool also had SENSEX and BANKNIFTY from before 28 May 2026; v25's entry was chosen on those days, so they do not count for
it); and an account started from Rs 1,55,000 does not reach its -30% halt in 2019-2020. If one fails, the call is no real money.

**Looks are counted.** A has now judged three rules (v24, v24 with a VIX rule, v25). So the deflated Sharpe is also taken on A + B with three
tries, mark 0.95.

**The checklist:** the table at the top of this file, same marks, NIFTY 2020-2026 as before. What the new entry changes: the settings drawn for
1.1 to 1.3 come from its own ranges (start 11:15 to 12:45, end 13:00 to 14:30, size 1.25 to 2.25, 10 to 20 sessions) with the exits' ranges as
before, 6,000 of them; the tries on record are the 777,845 of the exits, which v25 carries over, and about 700 for the entry; and 1.4 moves the
size, the sessions and the clock times of the entry with the exits.

**The file passes if** it does what was asked of v24's: its self-test in full; on days with a backtest trade it trades on 95% and buys the same
contract on 90%, never ends a day with a trade open, never sells more than it holds; no buy on candles over 3 minutes old or at an offer 15%
above the last price; a message when an open trade's price stands still; under 1,000 order requests in any hour when every sale is refused; it
stops buying at -30% and sits out after four losses. **New for v25**, because its entry hangs on 36 days of candles read before the buy: when they
are refused, late, or miss a session, or the previous close in them is wrong, it never buys on a wrong figure; and started again after a crash
at any point of the day it never buys twice.

**Pre-mortem.** It is a year from now and the account has hit its halt or worse. Every cause that can be named is listed with its guard, whether
the guard was tested here, and what is still open. No mark: it is a list, not a test.

## A correction after the first look (26 December 2026)

My first run of the main test replayed only the days on which the rule engine trades: 128 trades, 93.9%, under the mark. The mark above asks
for the file's own trades on every NIFTY day the rule was not built on. The builder's notes name three days on which only the file trades,
and their figure (96.5%) made me look. So the other days with a contract to buy were replayed as well, every one of them and not only
those three. No rule, mark, price or cost was changed. **This correction came after I had seen a result under the mark, and it moves the
result over it**, so both figures are reported.
