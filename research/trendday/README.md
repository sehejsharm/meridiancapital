# The trend-day entry of v25 (24 December 2026)

Results are shares of the premium paid, profit factors and counts; every price is a real one-minute price. [PLAN.md](PLAN.md) was written
before each look and holds every result, the failed ideas included.

**The question.** v24's entry, a break of the 90-minute channel, was not shown to make money on the days it was not built on: 85% where 95% was
asked for. Is there an entry that passes?

**The rule.** At the first closed minute from 11:45 to 13:58 at which NIFTY stands at least 1.75 times its usual distance from the previous session's
15:29 close, buy that side. Usual is the average distance at that same minute over the last 14 sessions. Contract, size, stops and exits are v24's.

## What was tested, in this order

1. **Choosing**, on days that v24 or this study had already used: NIFTY and BANKNIFTY prices of 2015 to 2026, and real option prices of NIFTY, BANKNIFTY and SENSEX.
2. **Is the signal real?** NIFTY and BANKNIFTY before 2015, never opened before. Mark 95%.
3. **The main test**, on real option prices of days the rule was not chosen on. One look, marks written first.
4. **Stress**, with the rule frozen.
5. **The program itself**: v25's own trading loop on the same days, order by order, against a simulated Angel.

| Test | Trades | Average | Profit factor | Chance it makes money | Mark | |
|---|---|---|---|---|---|---|
| Signal, NIFTY 2008 to 2014 | 510 | +0.096% of the index | | 99.9% | 95% | **Passed** |
| Signal, with BANKNIFTY 2010 to 2014 | 873 | +0.119% of the index | | 100% | 95% | **Passed** |
| **Main test**: NIFTY, BANKNIFTY and SENSEX | 213 | +4.9% of the premium | 1.69 | **99.4%** | 95% | **Passed** |
| NIFTY alone | 128 | +3.5% | 1.42 | 94.4% | 80% | **Passed** |
| Days nobody had opened | 106 | +6.0% | 1.95 | 98.7% | shown only | |
| The old main test's days | 91 | +2.5% | 1.16 | 83.6% | shown only | |
| v24 on the days of the main test | 644 | +1.2% | 1.06 | 85.4% | shown only | |

**The program's own trades** (its loop, its fills) on the NIFTY days of the main test: 128, +4.2% each, profit factor 1.51. With them in place of the rule's, the main test
gives **99.7%**, and 99.2% if every stop fills at the worst price of its minute. From 2021 to 2026 it made all 239 trades of the rule, +2.7% each against +2.8%.
On the 1,860 days without a signal it bought once, because the option files lack one session of July 2017.

**Stress** ([stress.txt](stress.txt)), unseen days: three times the slippage 98.3%; every stop at the worst price of its minute 97.5%; bought 1 to 5 minutes late
96.1% to 99.7%; without the best three trades still +3.6%; the other side at the same minute loses 2.7%; nine other sizes from 1.4 to 2.1 give 92.3% to 99.8%.

**The tests v24 failed** (`eight.py`, NIFTY only, same code and marks): cross-validation 9 of 9 paths in profit; a minute late keeps 94% of the profit; White 0.025 and Hansen 0.015 among 180
neighbouring settings, all of which make money; with every setting moved up to 20% at once, 91% of 2,000 draws keep half the profit (mark 90%), and 69% on the unseen trades alone.
Deflated Sharpe on the main test's trades, counting the three rules ever looked at on those days: 0.98 (mark 0.95). NIFTY alone reaches 0.77, so it does not pass this one by itself.

## Slippage, eight more ideas and today's calendar (26 December 2026)

- **Correction: the main test does not show an edge on the days v25 can trade now.** NIFTY has expired on Tuesdays since September 2025, so v25 trades from Wednesday to Friday only. Monday and Tuesday made the
  99.4%: 124 trades, +7.3% each. Wednesday to Friday made +1.5% on 87 trades, 68.9%. With the open days added, NIFTY from Wednesday to Friday has 169 trades, +1.3%, **78.1%**: not the 95% asked for.
- **No reason was found for the gap.** The index moves as far after the signal on those days, and next week's contract pays the same as this week's on the same signals. So it may be luck, but that is not shown.
- **Slippage is not the danger.** Real quotes put it at 0.11% of the price each way; the main test still passes at 1.0%.
- **Eight ideas for a stronger edge failed their marks**: more days, a move that must last, the bank index agreeing, 172 other exits for winning trades (104 single changes and 68 pairs), the expiry day, no trades in quiet markets, exits
  made for longer contracts, and Mondays and Tuesdays in next week's contract. One of them, the quiet markets, passed on the open days and was judged once on the closed ones ([look6.txt](calendar/look6.txt)): it failed there. v25 was not changed.

The numbers are at the end of [PLAN.md](PLAN.md), the scripts in `calendar/`.

## What to be careful about

- **NIFTY since 28 May 2026 lost**: 28 trades, -2.2% a trade, profit factor 0.75. SENSEX and BANKNIFTY made money on the same days; v25 trades only NIFTY.
- **2023 and 2025 made nothing** (-0.2% and -0.5% over all markets). NIFTY from 2024 to 2026: +1.35% on 150 trades, 75.6% on its own.
- **The old main test's days alone are not enough**: 91 trades, 83.6%. The 95% is passed with the new days and markets.
- **Few trades**: about 48 a year on NIFTY, against 147 with v24. A losing half-year is normal and says little.
- **Third look**: two other rules had been measured on part of these days before (the old main test's days and the summer of 2026), none on the rest.
- **One correction after the look**: the first run mixed rupees and paise where two price files join, which hid the signal on 42 sessions. The rule was not touched. Six trades were added, none
  removed or changed: 99.4% before and after ([first run](main_test_first_run.txt), [corrected run](main_test.txt)).
- The option prices of 2020 to 2024 come from one set on Kaggle. Checked against others, minute by minute: 2021 is identical to the NIFTY prices used before (443,000 prices, so probably the
  same origin); 2020 is within 1% of a separate archive on 94% of 457,000 prices; BANKNIFTY 2024 is within 1% of a broker's own history on 96% of 454,000. On the 7 days of 2020 that two sources share, the rule makes the same 7 trades.

## Files

| File | What it does |
|---|---|
| `idx.py`, `idx2.py` | One-minute index prices, 2008 to 2026, with the judged days locked |
| `store_kg.py`, `units.py` | The new option prices in the form the engine reads, and the check of their units |
| `legs.py`, `b1.py`, `b2.py`, `c1.py`, `o1.py` | Ideas that failed: spreads, selling options, holding to the close, overnight |
| `a1.py` to `a4.py`, `h1.py`, `h2.py`, `m1.py` | Index only: the trend since yesterday's close, other conditions, a model on 18 inputs |
| `trend.py`, `d1.py` to `d5.py`, `second.py` | The trend-day entry on real options, on the days that may be looked at: exits, strikes, times, sizes, combinations |
| `t1.py` | The signal before 2015 |
| `t2.py`, `t2_run.py`, `t2_check.py` | The main test |
| `t3.py`, `t3_late.py`, `eight.py` | Stress, and the other tests v24 failed |
| `sources.py`, `sources_bn.py`, `sources_trades.py` | The new option prices against other sources |
| `cal.py`, `close.py`, `gap.py` | Checks of the calendar, the closing auction and gaps in the prices |
| `engine3.py` | `research/validation/engine.py` (branch `risk-work`) with a forced entry and later exits added |
| `versions.py`, `versions.txt` | 26 December: every version's rules, v5 to v25, on the same seen and unseen days |
| `calendar/` | 26 December: slippage, the eight ideas, the weekdays. `opn.py` holds the shared parts, `look6.py` the one look; `spread.py` reads the quotes. The 5-second scripts are not here |
| `program/` | Runs the program itself, day after day, and compares it with the rule. The program is private and not here |

Paths are written as `/lab/...`. The scripts need the price files, which are not in this repository:
[NIFTY and BANKNIFTY options 2020 to 2024](https://www.kaggle.com/datasets/ayushsacri/indian-nifty-and-banknifty-options-data-2020-2024)
([copy](https://www.kaggle.com/datasets/mvignesh2k19/nifty-banknifty-options-1min-2020-2024-mirror)) and
[index minutes 2008 to 2020](https://www.kaggle.com/datasets/nishanthsalian/indian-stock-index-1minute-data-2008-2020).
