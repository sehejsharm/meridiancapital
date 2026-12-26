# Is there a real edge? Plan written 24 December 2026, before any result on the new option prices

Asked by the owner: v25 (2 lots) is built only when the main test passes 95% and a clear edge is established.

## New real prices (Kaggle, ayushsacri/indian-nifty-and-banknifty-options-data-2020-2024, parquet copy by mvignesh2k19)
One-minute NIFTY and BANKNIFTY options of the nearest weekly expiry, January 2020 to October 2024. Nobody here has used them.

| Part | Use | Why |
|---|---|---|
| BANKNIFTY 24 May 2021 to 31 Oct 2024 | may be looked at (choosing) | v24 was tuned on NIFTY on these days and the two indices move together, so it is not a clean judge |
| BANKNIFTY 1 Jan 2020 to 23 May 2021 | SEALED | before the tuned years; never used in any form |
| NIFTY 1 Jan 2020 to 28 Dec 2020, except the month-end windows already judged | SEALED | real option prices never used. The index path was: v24's rules were once priced on it with a formula (+0.85% a trade over 2019-2020) |
| the 268 judged trades | closed until the end | already looked at for two rules (v24; v24 + VIX above 12) |

## What was tried today on the days that may be looked at (all of it, also what failed)
1. Structure, on v24's own signals: long 2, 4, 6 strikes in the money; debit spreads; credit spreads on the other side; a mix (11 structures, 2 exits).
   Selling and spreads lose or make nothing. Held to 15:09 v24's signals make nothing either (t 0.45): its edge sits in its exits.
2. Index only, 11 years: trend since yesterday's close (72 settings): +4 to +7 basis points a trade, t up to 5, positive in all four periods; volume and VIX do not sharpen it.
3. The same signal with real options held to the close: nothing (t below 0.6), bought or sold (5 settings x 7 structures).
4. Selling both sides with protection (45 settings): about +1% of the credit before costs, negative after.
5. A model on 18 inputs, each year predicted without seeing it: +4 to +8 basis points, no better than the simple rule.
6. Overnight: calls bought at 15:09 after a day up more than 1.5 usual moves: t 2.96 on real prices, not in 2026. Against the program's rule to be flat by 15:10. Noted only.

## Added before use (same day): older index minutes
Kaggle nishanthsalian/indian-stock-index-1minute-data-2008-2020: NIFTY from 2008, BANKNIFTY from 2010 (index only, no options).
**SEALED: every day before 2015**, for the test of the signal itself. BANKNIFTY 2015-2019 and from 24 May 2021 may be looked at; its days of the
judged NIFTY windows and 1 Jan 2020 to 23 May 2021 stay closed. From here on NIFTY's index path of 1 Jan 2020 to 23 May 2021 is left out of choosing too
(it was in this morning's tables of item 2 and 5; the choice below is made without it).

## First look at BANKNIFTY's weekly options (24 May 2021 to 31 Oct 2024), v24's exits, average trade as a share of the premium
v24 +1.4% (t 1.2, NIFTY +3.6%, SENSEX +0.4%); v24 + VIX above 12 +1.6% (t 1.2); noise area 1.5 +1.0%; **move since yesterday's close at least 1.5 x usual, from 11:45:
+4.2% (t 2.2), NIFTY +2.3% (t 1.6), SENSEX +1.7% (t 0.8)**; v24 only in the day's direction (3 settings): worse than v24 on NIFTY and BANKNIFTY.
So v24's edge shrinks where it was not tuned, and the "trend day" entry of item 2 is positive in all three markets. It is the candidate.

## The signal, fixed on the open index years (270 settings on NIFTY and BANKNIFTY, 2015 to 2026 without the closed days)
**Trend day:** first minute from 12:00 to 13:58 at which the index has moved at least **1.75 x** its usual size at that minute since yesterday's close (usual = mean of the last
14 sessions). Side: the way it has moved. The signal is over when the move falls below **0.7 x 1.75** of the usual size. Chosen as the middle of a broad good region
(11:30 to 12:45, 1.5 to 2.0, 0.7 to 0.8), where every setting is positive after 2.5 basis points of costs on both indices. On the open years: NIFTY +6.8 basis points on 688 days,
BANKNIFTY +7.7 on 703.

## The new entry on real options, open days only (share of the premium a trade; NIFTY 21-26, BANKNIFTY weekly 21-24, SENSEX 23-26, BANKNIFTY monthly 24-26 together)
- Exits: v24's exits, unchanged, are the best of 5 sets (+3.28%, t 2.96, 510 trades); own exits +1.5% to +2.4%. Two strikes in the money beat 4 and 6.
- 13 neighbouring settings (11:30 to 12:45, 1.5 to 2.0): all positive, t 0.9 to 4.2, eleven above 2.
- Days to expiry 0 to 8 looked at in 5 groups; 2 to 6 stays, as in v24.
- Combinations looked at: v24 +2.22% (t 3.50); + VIX above 12 +2.72% (3.81); first signal of the two 2.51% (3.72); breakout, else trend day 2.49% (3.70);
  **one lot each: breakout (VIX above 12) and trend day +2.88% (t 4.79), NIFTY 4.48 against v24's 3.73**; a second trade once the first is closed: the added trades
  make +1.55% (t 1.2; 13 settings, -0.8% to +2.9%), so it is not taken.

## Test 1, written before the look: is the signal itself real? Days before 2015, index only, never opened by anyone here
Trend day as fixed above (12:00 to 13:58, 1.75, over below 0.7 x 1.75, else 15:09), bought at the close of the next minute, in basis points of the index, no costs taken off.
NIFTY 2008-2014 and BANKNIFTY 2010-2014, whole weeks resampled, both indices of a week together.
**Pass: chance that the average is above zero at least 95% for NIFTY alone and for both together.** v24's breakout (same sale rule: none, 15:09) is shown next to it, not judged.
If it fails, the entry is dropped and the option days stay sealed.

**Result of test 1: PASS.** NIFTY 2008-2014 +9.6 basis points on 510 trades, chance 99.9%; with BANKNIFTY +11.9 on 873 trades, 100.0%; every year from 2008 to 2014 positive.
v24's breakout on the same days: NIFTY +0.2 (53.5%), BANKNIFTY -2.1 (25%). The trend-day signal is real; v24's entry signal is not visible outside its tuned years.

## The rule that goes to the sealed option days (fixed now; nothing is changed after the look)
Map of 9 start times x 5 sizes x (VIX rule or not) x (contracts to 6 or 8 days) on the open days: 1.75 is the best size in nearly every row, 11:15 to 12:15 the best start, all four
sets positive around it. The index map had its middle at 12:00, 1.75. **Taken: 11:45, 1.75** (the overlap; on options 11:30 is higher, t 4.19, and is not taken because it is a peak). The VIX rule
changes nothing here (t 3.03 without, 3.25 with, fewer trades): left out. Contracts of 7 to 8 days: same t, left out, as in v24.

**v25 candidate:** first minute from 11:45 to 13:58 at which NIFTY has moved at least 1.75 x its usual size at that minute since yesterday's 15:29 close (usual = mean of the last 14 sessions);
buy that side; everything else (contract 2 to 6 days, two strikes in the money, 30% stop, trail, all exits, one trade a day, closed by 15:09, charges, slippage) as v24.
Open days: NIFTY +2.7% (t 1.8, 238 trades), BANKNIFTY weekly +5.7%, SENSEX +1.8%, BANKNIFTY monthly +2.2%; together +3.4%, t 3.03, 525 trades.

## Test 2, written before the look: real option prices on days this entry was not chosen on
| Set | Days | Opened before? |
|---|---|---|
| A | the days of the 268 trades: NIFTY 2017-2020 month-end weeks, 29 Dec 2020 to 23 May 2021, 28 May to 22 Dec 2026 | for v24 and the VIX rule, never for this entry |
| B | NIFTY's weekly contracts of 2020 without A's days | never (option prices) |
| C | BANKNIFTY's weekly contracts, 1 Jan 2020 to 23 May 2021 | never |
| D | SENSEX and BANKNIFTY after 27 May 2026 | for v24 and the VIX rule |

Average trade as a share of the premium, whole calendar weeks resampled 20,000 times (all markets of a week together), slippage and charges as before.
**Main test: A + B + C + D, chance at least 95%.** Next to it, so that BANKNIFTY cannot carry it: NIFTY alone (A + B) at least 80%. Also reported whatever they say: A alone (the old main test's
days), each set, v24 on the same days, and one lot each on breakout and trend day (not judged). This entry is the third rule looked at on A and D, the first on B and C.
One look. If it fails, v25 is not built and no variant is tried on these days.

**Result of test 2: PASS (corrected run).** Main test A + B + C + D: 213 trades, +4.88% of the premium, range +1.1 to +8.8, PF 1.69, **chance 99.4%** (mark 95%).
NIFTY alone A + B: 128 trades, +3.48%, PF 1.42, **94.4%** (mark 80%). Days nobody had opened (B + C): 106 trades, +5.95%, 98.7%. A, the old main test's days: 91 trades, +2.47%, 83.6%.
v24 on the same days with the same engine: 85.4% / 81.2% / 91.4% / 82.5%.
Weak spot: NIFTY since 28 May 2026: 28 trades, -2.2%.
**One correction after the look:** the first run mixed rupees and paise where the index history joins the option files, which blanked the signal on the first 14 sessions of 2017 and 2020 and on
14 sessions in July 2017. The rule was not touched; six trades were added, none removed or changed. First run: 207 trades, +4.98%, 99.4%, NIFTY alone 94.6%.

## Stress tests of the frozen rule (after the look, nothing changed because of them): open days / unseen days
| Test | Open (528 trades) | Unseen (213 trades) |
|---|---|---|
| As judged | +3.5%, PF 1.52, 99.9% | +4.9%, PF 1.69, 99.4% |
| Slippage x3 | 98.7% | 98.3% |
| Every stop at the worst price of its minute | 97.3% | 97.5% |
| Bought 1, 2, 3, 5 minutes late | 99.7, 99.6, 98.4, 99.0% | 99.4, 99.3, 99.7, 96.1% |
| Sold 1, 2, 5 minutes late | over 99% | over 99% |
| The other side at the same minute | -1.9% | -2.7% |
| Coin flips on the side that do as well | 0.01% | 0.05% |
| Without the best 3 / 5 / 10 trades | +2.7 / +2.4 / +1.6% | +3.6 / +2.9 / +1.2% |
| Size 1.4 to 2.1 (9 settings) | 99.1 to 100% | 92.3 to 99.8% |
| Start 11:15 to 12:15 (9) | 98.8 to 100% | 98.0 to 99.9% |
| End 12:59 to 14:29 (4) | 99.7 to 99.9% | 95.5 to 99.4% |
Weak spots: 2023 and 2025 made nothing in any market together (-0.2%, -0.5%); NIFTY 2024 to 2026 +1.35% on 150 trades (75.6% alone; all markets 93.7%).

## The other tests v24 failed, on the frozen rule (NIFTY only, 367 trades, v24's own code and marks)
| Test | Mark | v24 | v25's rule |
|---|---|---|---|
| Cross-validation, paths in profit | 90% | 8 of 9 | 9 of 9 |
| Bought a minute late, profit kept | 70% | 68% | 94% |
| White, Hansen (180 neighbouring settings) | 0.05 | 0.110, 0.035 | 0.025, 0.015 |
| All settings moved up to 20% at once, share that keeps half the profit (2,000 draws) | 90% | 53% | 91%; 69% on the unseen trades alone |
| Deflated Sharpe (v24: its tuned years, all settings tried; v25: the main test's 213 trades, the three rules looked at there) | 0.95 | 0.03 | 0.98; NIFTY alone 0.77 |

## The program itself (v25's trading loop, real prices, a simulated Angel)
| Days | Sessions | The rule's trades | The program's | Average, rule and program |
|---|---|---|---|---|
| NIFTY days of the main test, with a signal | 431 | 128 | 128 (126 the same) | +3.8%, +4.0% |
| The same, every stop at the worst price of its minute | 431 | 128 | 128 (126 the same) | +3.8%, +2.8% |
| 24 May 2021 to 27 May 2026, with a signal | 369 | 239 | 239 (all the same) | +2.8%, +2.7% |
| Without a signal | 1,860 | 0 | 1 | |

Averages are over the trades both made. Main test with the program's trades in place of the rule's: 213 trades, +5.3%, PF 1.74, **99.7%** (NIFTY alone +4.2%, 96.5%); worst stops: +4.6%, PF 1.67, 99.2% (92.4%).
Only the rule: 23 Oct 2017 and 29 Oct 2019, the sessions after a holiday in mid-week, because the simulated Angel gives no previous close there and v25 then does not trade.
Only the program: 24 Apr 2017 and 27 Aug 2018 (the engine finds no price in the minute of the signal), and 24 Jul 2017 (the option files lack 10 July 2017, so the 14 sessions are not the same).

# 26 December 2026: slippage, eight more ideas and today's calendar

The plan and the marks of each idea were written before its results were looked at; the results follow each one.

The question: NIFTY alone only just missed 95% in the main test (94.4%), and slippage may eat the edge. Both were worked on. v25 itself was not changed.

### What is already known
- Slippage: the tests charge Rs 0.30 a unit each way on NIFTY, about 0.2% of the premium. v25 passes the main test up to 1.0% each way and has nothing left at 2.6% each way (NIFTY alone: 1.9%).
- A limit order first, then market: tried on 528 open signals (16 versions) and on 5-second prices: saves nothing, the runaway trades cost more than the limit saves.
- Round-hundred strikes are not cheaper than the fifties (half a 5-second bar: 0.41% and 0.37% of the premium).

### Days
- Open (may be looked at, choosing happens here): 24 May 2021 to 27 May 2026, as for v25. Index prices of 2008 to 2026 outside the judged days.
- Closed until one candidate is fixed: the judged days A, B, C, D of v25's main test.
- **E, never opened for any rule: the sessions of those same periods whose nearest contract is 7 or 8 days from expiry** (NIFTY 2017 to 2020 and since 28 May 2026, SENSEX and BANKNIFTY since 28 May 2026).

### Four ideas, fixed now. The loss exits, lots, halts and order type are not touched (the owner's decisions)
1. **More days.** When no contract of 2 to 6 days exists (NIFTY today: Monday and Tuesday), take the next one, 7 or 8 days. Same signal, strike, exits.
2. **Staying power.** The move must have been at least 1.75 x its usual size for 2, 3 or 5 closed minutes in a row.
3. **Breadth.** At that minute the bank index (for BANKNIFTY: NIFTY) must also have moved at least 0.5, 1.0 or 1.5 x its own usual size the same way.
4. **Exits of winning trades.** Trail width, break-even start, runner lock, late take-profit, closing time, previous-day exit: each setting moved one at a time around v24's, then the best pairs.

### Marks to leave the open days
- 1: the added trades make money with at least 90% (all sets together), and the average is above zero on NIFTY and on SENSEX.
- 2, 3: average at least 0.5% of the premium higher, total not more than 2% lower, better in both halves (split 22 March 2024) and in at least 3 of the 4 sets.
- 4: total higher, neighbours higher too, and a reality check over everything tried (whole weeks resampled) at 0.05 or better.

### The one look at the closed days (candidate = v25 plus whatever passes)
**Pass: main test at least 95%, NIFTY alone at least 95% (v25: 94.4%), E's average above zero, and the main test still at least 95% with 1% slippage each way.**
If it fails, v25 stays as it is and no variant is tried on these days.

### Result of ideas 1 to 4 on the open days: none leaves them
| Idea | Average (v25: +3.47%, t 3.12, 528 trades) | Mark |
|---|---|---|
| 1. Contracts of 7 or 8 days when there is none of 2 to 6 | added trades +1.05%, 82.5%, 207 trades; NIFTY +0.2% | 90%: **fails** |
| 2. Move held for 2, 3, 5 (10) minutes | +3.2, +2.7, +3.1 (+2.7)%, total lower | **fails** |
| 3. The other index agrees (4 levels, 2 ways) | +3.0 to +4.4%, total lower every time; the trades left out made +5.8% | **fails** |
| 4. 104 changes of the winning-trade exits | best +0.15% a trade steadily (t 1.6), 36 of 104 better at all | reality check 0.77: **fails** |

Seen on the way: of the added trades of idea 1 the expiry day made +2.9% (110 trades), the day before it -1.0% (97).

### Idea 5, added after that and before any look at it with v25's start time: the expiry day, with that day's contract
On the day its contract expires v25 does not trade. Take the expiring contract (0 days), everything else as v25. Already seen on 24 December in the table of days to expiry
(start 12:00): +5.9%, t 2.2, 172 trades on the open days; the day before expiry +0.1% (152 trades), so that day stays out.
**Marks on the open days:** at least 95% with twice the slippage (the contract is cheaper, the same rupees weigh more), above zero on NIFTY, BANKNIFTY and SENSEX, at least 90% bought one minute late.
**The one look:** the expiry days of the judged periods, never opened for any rule (NIFTY's month-end expiries 2017 to 2019,
NIFTY and BANKNIFTY January 2020 to 23 May 2021, NIFTY, SENSEX and BANKNIFTY since 28 May 2026): 244 expiry days, about 65 of them with a signal (counted without looking at an option price).
**Pass: the new trades alone above zero with at least 80%, NIFTY alone (A + B + its new trades) at least 95%, everything together at least 95% also with 1% slippage each way.**
If it fails, v25 stays as it is. The contract window is the owner's setting: a pass is a proposal, not a change.

**Result of idea 5 on the open days: fails.** +3.95%, t 1.5, 179 trades; with twice the slippage 90.0% (mark 95%) and BANKNIFTY below zero; with stops at the worst price of their minute nothing is left.
Its closed days were not opened. SENSEX on the days NIFTY has no contract of 2 to 6 days (already seen days only): +0.2% on 53 trades, nothing. So v25 stays out on those days for good reason.

### Idea 6, added after that: stay out of a market too quiet to pay the costs
Why: NIFTY made +3.2% a trade over 2017 to 2026, but nothing in 2023 and 2025, two very quiet years. A small usual move leaves little to win over the fixed costs.
Rule: no trade when India VIX closed the evening before at 12 or lower. **12 is not chosen here:** it is the limit fixed on 23 December for another entry (v24's). For this entry it was looked at on the
open days on 24 December at a 12:00 start (+4.3% on 394 trades against +3.3% on 510) and left out because the t hardly moved. It has never been looked at on the closed days with this entry.
A second form, measured from NIFTY itself (the usual move at the signal's minute), is looked at next to it on the open days; one of the two goes on, not both.
**Marks on the open days, as for ideas 2 and 3:** average at least 0.5% higher, total not more than 2% lower, better in both halves and in at least 3 of the 4 sets; the limits next to it (11 to 14) must agree;
and on the index alone (2008 to 2026, days already open) the move after the signal must be smaller in quiet markets.
**The one look, as fixed above:** main test at least 95%, NIFTY alone at least 95% (v25: 94.4%, same costs), main test at least 95% with 1% slippage each way. New here, because trades are dropped:
the average must also be higher than v25's on the same days.

**Result of idea 6 on the open days: passes every mark, in its VIX form.**
| | v25 | VIX above 12 | The trades left out |
|---|---|---|---|
| Average, trades | +3.47%, 528 | **+4.45%, 408** | +0.11%, 120 |
| Total | +1830% | +1817% (-0.7%) | |
| Before / after 22 March 2024 | +4.6 / +2.2% | +5.5 / +3.1% | +0.6 / -0.2% |
| NIFTY, BANKNIFTY weekly, SENSEX, BANKNIFTY monthly | +2.7, +6.0, +1.9, +2.2% | +3.3, +7.6, +3.3, -1.1% | +0.1, -1.2, -0.8, +12.2% (6) |
| Limits 11, 11.5, 12.5, 13, 13.5, 14 | | +3.8, +4.3, +4.5, +5.4, +5.3, +4.3% | |
| Index alone, basis points after the signal: NIFTY, BANKNIFTY (2015 to 2026) | | +6.4, +6.0 | +3.2, +4.4 |
The form measured from NIFTY's usual move does not hold for its neighbours (0.30%: +3.3%) and is dropped.
**Candidate for the one look: v25, and no trade when India VIX closed at 12 or lower the evening before.**

**Result of the one look at idea 6 (26 December): fails.** Main test 99.1% (passes), NIFTY alone 92.8% (mark 95%), with 1% slippage each way 93.5% (mark 95%), average +4.63% against v25's +4.88% on the same days.
The 18 trades it would have left out made +7.6%. The days A to D have now been looked at for v25's rule and for this one.
**Idea 4, pairs:** 68 pairs of the best exit changes; the best has t 2.0, luck alone does as well in 55% of the draws: fails.

### Seen while checking (no rule was being tested): today's calendar
NIFTY expires on Tuesdays since 1 September 2025, so v25 can only hold contracts of 6 (Wednesday), 5 (Thursday) or 4 days (Friday). Over all its trades, open and judged:
2 and 3 days +5.8% (390 trades, 100%), 4 to 6 days +1.7% (351 trades, 90.7%); NIFTY +4.4% (195, 99.3%) and +1.3% (172, 80.4%). Judged days alone, 4 to 6 days: +1.1% (89, 64%), NIFTY -1.1% (60, 35.5%).
The index moves as far after the signal in both groups; time value costs a buyer 0.2 to 0.5% from 11:45 to 15:09 whatever the weekday; other strikes do not help.

### Idea 7, before looking: exits made for contracts of 4 to 6 days
The same 104 single changes, and holding with only a stop, on the 262 open-day trades of 4 to 6 days. Marks: at least +1% a trade over v25's exits, better in both halves and in 3 of 4 sets, and the check against luck at most 5%.

**Result of idea 7: fails.** The steadiest change, a runner lock from +40%, 15% behind the peak, adds 0.6% a trade, and luck alone does as well in 6% of the draws. Holding to 15:09 with a 50% stop gave +3.7%
against +1.9%; on next week's contract on 122 other signal days, which played no part in choosing it, holding lost 2.7% a trade against v25's exits. v25's exits stay.

### Why Wednesday to Friday earns less: checks, no rule tested
| Trades of v25's rule, costs as judged | Number | Average | Chance it makes money |
|---|---|---|---|
| Main test, all | 213 | +4.9% | 99.4% |
| Main test, Monday and Tuesday | 124 | +7.3% | 99.8% |
| **Main test, Wednesday to Friday** | 87 | +1.5% | **68.9%** |
| Main test, NIFTY, Wednesday to Friday | 58 | -0.6% | 40.5% |
| Judged and open days, NIFTY, Monday and Tuesday | 196 | +3.9% | 99.0% |
| **Judged and open days, NIFTY, Wednesday to Friday** | 169 | +1.3% | **78.1%** |
| the same, before September 2025 | 110 | +2.8% | 94.3% |
| the same, since September 2025 | 59 | -1.6% | 29.9% |

| Question | Answer |
|---|---|
| Does a contract with more days left pay less? | No. Same signal, same day, NIFTY, 122 days: this week's contract (2 or 3 days) +3.2%, next week's (7 to 10) +2.7%, difference +0.5% (-1.3 to +2.5). At four other signal sizes -0.9 to +0.3% |
| Is the signal weaker from Wednesday to Friday? | No. The index alone since 2008, basis points after the signal: NIFTY +6.9 on Monday and Tuesday (503 signals), +6.3 from Wednesday to Friday (729); BANKNIFTY +6.2 (427) and +8.7 (672) |
| Does time value cost more? | No. From 11:45 to 15:09 a call and a put together lose 0.2 to 0.5% of the premium with 4 to 6 days left, on Fridays 0.2% |
| Would another strike help? | No. From two out of the money to four in the money: +1.6 to +2.0% with 4 to 6 days left |
| Is it luck? | Not shown either way. Shuffled trades differ that much (5.0% a trade) in 0.8% of the draws, but the split was found after looking at several |

### The size of the edge, with every signal of the index since 2008
The days with option prices had larger index moves after the signal than usual: on NIFTY +11.7 basis points against +8.2 over all 1,362 signals. Taking that part out (a control variate; correlation 0.59),
with the quoted spread and two lots in one order: **NIFTY, all days +2.5% a trade (+0.7 to +4.2), 99.0%; Wednesday to Friday alone +1.4% (-1.0 to +3.9), 83.4%**; BANKNIFTY, all days +3.9%, Wednesday to Friday -0.2%.
These include the days the rule was chosen on, so they lean to the good side. NIFTY's move after a signal by period: 2008-2011 +5.2, 2012-2016 +9.6, 2017-2020 +11.7, 2021-2023 +9.8, 2024-2026 +3.9.

### Slippage on real quotes
[NIFTY option chain with bid and ask](https://www.kaggle.com/datasets/pawanmali/nifty-intraday-option-chain-snapshots), 25 sessions from 11 September to 18 December 2026. v25's contract from 11:45 to 14:00 (165 quotes on 4 days):
the spread is Rs 0.40, so crossing it costs **0.11% of the price** each way, 99 times in 100 under 0.16%, and 130 units or more stand at the best offer in 85% of the quotes. Other strikes and hours: 0.11 to 0.15%.
On 5-second prices (September to December 2026) a stop 10 to 30% under the best price is passed by 0.6% on average at the worst price of its 5 seconds; more than 5%, where a stop-limit order would not fill, in 0 to 0.9%.

| Slippage each way | Main test | NIFTY alone |
|---|---|---|
| As judged: Rs 0.30 on NIFTY, Rs 1 on the others, one lot | 99.4% | 94.4% |
| The same, two lots in one order (the brokerage is per order) | 99.5% | 95.5% |
| The quoted spread, two lots | 99.7% | 96.2% |
| 0.5% of the premium | 98.6% | 90.4% |
| 1.0% | 95.3% | 79.3% |
| 1.5% | 87.4% | 63.7% |
| Nothing left at | 2.6% | 1.9% |

These are other costs on the same trades, not a new test.

### Idea 8, before looking: Mondays and Tuesdays with next week's contract
**Why:** v25 cannot trade these two days now, because this week's contract has 0 or 1 day left. The frozen rule did best there (main test, NIFTY: 69 trades, +7.2%, 99.3%), and next week's contract paid the same as this
week's on the same signals (122 days). If the weekday matters, these are the good days; if it does not, they are as good as the others and add two thirds more trades. It is not a free idea: it was written
after the weekdays had been split, and idea 1 (7 or 8 days on any weekday) had failed with 82.5%.
**Rule:** on Monday or Tuesday, v25's signal, bought in the contract of 7 to 11 days (on NIFTY today: 8 and 7). Strike, size, stops, exits as v25.
**Marks on the open days** (NIFTY May 2021 to May 2026, SENSEX August 2023 to May 2026; BANKNIFTY's next contract is in no source): at least 95% that it makes money, NIFTY and SENSEX each above zero, at least 80% with
1% slippage each way, and the trades with 7 or 8 days, as they would be now, above zero.
**The one look:** set E's NIFTY Mondays and Tuesdays since 28 May 2026 (37 sessions, never opened in any contract). Too few signals for a verdict of their own: they have to be above zero together.
**Then, for the owner's 95%:** NIFTY alone, every day v25 could trade in today's calendar (Wednesday to Friday as now, Monday and Tuesday in next week's contract), all years, at least 95%.
A pass is a proposal, not a change: the contract window is the owner's setting.

**Result of idea 8 on the open days: fails every mark.**
| | Trades | Average | Chance it makes money | Mark |
|---|---|---|---|---|
| All | 180 | +1.1% | 77.8% | 95%: fails |
| NIFTY, SENSEX | 137, 43 | +1.5%, -0.2% | 86.3%, 46.0% | both above zero: fails |
| With 1% slippage each way | 180 | -0.7% | 32.9% | 80%: fails |
| With 7 or 8 days, as they would be now | 42 | -0.4% | 42.8% | above zero: fails |

So set E was not opened: it is still unseen by any rule. v25 stays as it is, and stays out on Mondays and Tuesdays.
