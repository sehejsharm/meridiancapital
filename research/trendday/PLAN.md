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
