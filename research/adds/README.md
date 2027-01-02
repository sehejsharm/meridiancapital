# Adding lots to a proven trade (30 December 2026)

Asked by the owner: make the average trade larger and the average loss smaller, going through v24 framework by framework. Research only: no program, stop,
size or halt was changed. Results are shares of the premium paid, ratios and chances; every price is a real one-minute price. [PLAN.md](PLAN.md) holds the rule and the marks,
written before the new days were opened.

**The rule.** Buy fewer lots at the breakout. When v24 moves its stop to the buy price (best gain +20%), buy more at the next minute's open, no later than 13:59, once a trade.
The added lots leave with the first ones. v24's entries, stops and exits are unchanged. The +20% was not tuned: it is the level v24 already uses.

| Trades | First lots, average | Added lot, average | Chance the added lot makes money |
|---|---|---|---|
| NIFTY, the years v24 was built on (737 trades, 294 added) | +3.8% | +3.1% | 99.8% |
| NIFTY, Dec 2020 to May 2021 and since 28 May 2026 (141, 52) | -0.6% | +0.8% | 59.8% |
| BANKNIFTY and SENSEX (567, 212) | +1.3% | +2.2% | 95.9% |
| **New days, one look**: NIFTY 2017 to 2020, BANKNIFTY 2020 to May 2021 (386, 145) | +3.5% | **+4.3%** | **99.4%** (mark 80%) |
| All days v24 was not tuned on (1,094, 409) | +1.8% | +2.8% | 99.9% (mark 95%) |

**The packages**, against v24 buying two lots at once. "No quiet days" is the VIX rule of the risk register, section 11. All NIFTY trades 2017 to 2026:

| | Average trade | Average loss | Worst fall | Profit factor | Won | Longest losing run |
|---|---|---|---|---|---|---|
| v24, 2 lots | 1 | 1 | 1 | 1.39 | 46% | 10 |
| 1 lot, then 3, no quiet days | 1.49 times | 0.81 | 0.71 | 1.59 | 33% | 11 |
| 2 lots, then 2, no quiet days | 1.84 times | 1.11 | 0.98 | 1.56 | 38% | 10 |
| 2 lots, then 3, no quiet days | 2.15 times | 1.21 | 1.08 | 1.58 | 36% | 10 |

The first package earns more a trade than v24, with a smaller average loss, in each of the five groups (NIFTY tuned, NIFTY unseen, NIFTY new, BANKNIFTY new, BANKNIFTY with SENSEX).

## Four lot plans, 1,000,000 simulated years each (30 December 2026)

Asked for by the owner. A year is 50 real weeks from a pool of weeks that is itself redrawn each time, so the edge is uncertain too. All plans go through the same weeks, with v24's size
limits and brakes and the lots fixed. "1, then 3" means 3 lots in all. No quiet-day rule here, so the days are v24's own. Shown: years in profit / years that hit the 30% limit.

| Real trades drawn from | v24, 2 lots | 1, then 3 | 1, then 4 | 2, then 3 | 2, then 4 |
|---|---|---|---|---|---|
| NIFTY 2017 to 2026 | 85% / 12% | 87% / 8% | 83% / 15% | 83% / 16% | 79% / 23% |
| NIFTY, never tuned on | 62% / 26% | 68% / 18% | 66% / 27% | 63% / 31% | 61% / 38% |
| NIFTY, 4 to 6 days to expiry | 77% / 10% | 81% / 5% | 81% / 9% | 78% / 13% | 76% / 18% |
| BANKNIFTY and SENSEX | 70% / 21% | 78% / 10% | 76% / 18% | 70% / 25% | 68% / 30% |
| Bad fills: triple slippage, stops at the worst price of their minute | 67% / 27% | 66% / 25% | 60% / 38% | 63% / 35% | 57% / 46% |
| NIFTY since 28 May 2026 | 26% / 75% | 41% / 56% | 40% / 62% | 29% / 75% | 31% / 76% |

Average trade against v24's, and average loss against v24's, on the same trades in their real order:

| Real trades | 1, then 3 | 1, then 4 | 2, then 3 | 2, then 4 |
|---|---|---|---|---|
| NIFTY 2017 to 2026 | 0.98 / 0.67 | 1.22 / 0.79 | 1.24 / 1.00 | 1.49 / 1.08 |
| NIFTY, never tuned on | 1.38 / 0.70 | 1.79 / 0.82 | 1.51 / 1.03 | 2.04 / 1.13 |
| NIFTY, 4 to 6 days to expiry | 1.22 / 0.66 | 1.53 / 0.77 | 1.35 / 0.98 | 1.71 / 1.08 |
| BANKNIFTY and SENSEX | 1.25 / 0.64 | 1.65 / 0.74 | 1.38 / 1.00 | 1.77 / 1.06 |
| Bad fills: triple slippage, stops at the worst price of their minute | 0.82 / 0.72 | 1.03 / 0.86 | 1.17 / 1.03 | 1.36 / 1.14 |

- **1, then 4 has the better average trade**: a larger average trade than v24 in all six sets with a smaller average loss. With bad fills its lead is gone and it hits the 30% limit more often.
- **1, then 3 is the safest of the four** (against v24 held at 2 lots; see the correction below): about v24's profit on all NIFTY trades, two thirds of its average loss, the fewest years at the limit in every set.
- **2, then 4 earns most and hits the limit most.** 2, then 3 lies between, with v24's average loss.
- **Correction to the table of packages above:** it compares v24 on all days with packages that skip quiet days. Skipping quiet days alone lifts v24's average trade by about a quarter there; the rest is the added lots.
- **Per unit of risk, 1 then 3 and 1 then 4 are level** (yearly Sharpe 1.29 and 1.28 on all NIFTY trades, 0.60 and 0.62 never tuned on, 0.95 and 0.97 with 4 to 6 days to expiry). They differ in size: with 1.25
  times the capital, 1 then 4 hits the 30% limit as often as 1 then 3 (within 2 points in every set checked) and earns the same percentage. So the capital decides: 1 then 3 at v24's starting capital,
  1 then 4 from 1.25 times that. On all NIFTY trades neither beats v24's Sharpe (1.32); outside them both do, except with bad fills.
- A second simulator, written separately, gives the same figures within its error; other random numbers move them by under 0.1 points.

`plans.py` (each trade under each plan), `montecarlo.py`, `montecarlo_check.py`, `risk_adjusted.py`.

## Lots that follow the balance, and whether the edge is real (30 December 2026)

**Correction.** The table above keeps v24 at 2 lots all year. The real v24 holds one lot per lakh, so it drops to 1 lot after a first loss from its starting capital. Run that way it hits the 30% limit far less
often. Against the real v24, the plan below is not safer on that limit; it has a smaller average loss and fewer losing years.

The rule tested, in lakh of balance before each buy: under 2, 1 lot then 2 in all; from 2, 1 then 3; from 2.5, 1 then 4; from 4, 2 then 6; from 5, 2 then 8. One year, 1,000,000 runs, losing years / years at the 30% limit:

| Real trades drawn from | v24 as it runs | Balance rule | Beats v24 in the same year |
|---|---|---|---|
| NIFTY 2017 to 2026 | 20.3% / 3.3% | 14.5% / 4.5% | 57% |
| NIFTY, never tuned on | 48.4% / 7.5% | 36.6% / 10.9% | 64% |
| NIFTY, 4 to 6 days to expiry | 32.4% / 0.9% | 21.9% / 1.5% | 68% |
| BANKNIFTY and SENSEX | 40.9% / 5.1% | 26.5% / 6.1% | 68% |
| Bad fills | 41.2% / 8.8% | 36.7% / 15.8% | 48% |
| NIFTY since 28 May 2026 | 75.0% / 59.2% | 62.9% / 54.4% | 67% |

- Without the step down under 2 lakh the limit is hit in 8.2% of years, not 4.5%, on all NIFTY trades.
- Replayed once in the real order, each year from 2 lakh, it beats v24 in 5 of 7 years (2020 to 2026). Straight through from 2017 without withdrawals v24 ends well ahead, because its lots keep growing by one a lakh.
- **Edge of 1 then 3** (weeks redrawn): chance that the average trade is above zero is over 99.9% on all NIFTY trades, 99.3% on all 1,094 trades it was never tuned on, 86% on their NIFTY part alone, and about even on
  the never-tuned trades with bad fills.
- **Higher average trade than v24 is not shown**: 42% on all NIFTY trades, 87% on the never-tuned ones, 40% on those with 4 to 6 days to expiry.
- Triggers of +15%, +25% and +30% work about as well. Without its best 30 trades of 1,115 the profit is gone.

`autosize.py`, `autosize_check.py` (second simulator, real order), `edge_check.py`.

## 1 then 3 against 1 then 4, all metrics, 1,000,000,000 simulated years (1 January 2027)

Asked for by the owner. Every NIFTY day with option prices from 2 January 2017 to 29 December 2026: 2,442 days, 1,120 trades (the last two weeks of December are new). History on a balance held at 2 lakh, all costs off; the simulated years draw 50 real weeks, lots follow the balance, v24's brakes on. v24 is simulated on 50,000,000 years, the last three rows on 20,000,000.

| | 1 then 3 | 1 then 4 | v24 |
|---|---|---|---|
| Profit over ten years, v24 = 1 | 0.96 | 1.20 | 1.00 |
| Average loss, v24 = 1 | 0.68 | 0.80 | 1.00 |
| Deepest fall, v24 = 1 | 0.80 | 0.89 | 1.00 |
| Trades won | 33% | 33% | 46% |
| Profit factor | 1.44 | 1.45 | 1.37 |
| Sharpe / Sortino since 2020, daily | 1.20 / 3.31 | 1.20 / 3.34 | 1.25 / 2.41 |
| Simulated year, v24 = 1 | 1.08 | 1.44 | 1.00 |
| Simulated profit / deepest fall | 1.95 | 1.95 | 1.77 |
| Losing years / years at the 30% limit | 16% / 5% | 18% / 14% | 21% / 3% |
| Only weeks since September 2025: year, profit / fall, years at the limit | 1.37, 1.23, 27% | 1.90, 1.37, 43% | 1.00, 0.91, 23% |
| Only years never tuned on: year, profit / fall, years at the limit | 1.42, 0.76, 12% | 2.03, 0.87, 24% | 1.00, 0.56, 7% |
| Bad fills (0.90 a side, worst price of the minute): year, profit / fall, years at the limit | 0.95, 0.62, 17% | 1.18, 0.61, 36% | 1.00, 0.69, 9% |

- **1 then 4 earns more; 1 then 3 earns the same for each rupee of fall and reaches the 30% limit a third as often.** Neither has a better Sharpe than v24 on the history; both have a better Sortino, because their losses are smaller.
- **Two more weeks moved the figures for today's contracts a lot.** Of the 5 trades after 15 December, 4 reached +20%, got their added lots, and 3 then came back to the buy price. Counting them takes the simulated year since September 2025 down by 17% for 1 then 3 and 21% for 1 then 4, and by under 1% for v24. That reversal is exactly what adding lots pays for.
- **Started in September 2025 in the real order, all three reach the 30% limit in 2026**: v24 in July, 1 then 4 in August, 1 then 3 in September. Started in 2017 or 2020 none does.
- With bad fills none of the three is above zero on the 383 trades from years never tuned on.
- A billion years give the same figures as a million. What limits the answer is the 1,120 real trades, 737 of them from the years v24 was tuned on.

`billion/`: `core.py` (trades), `history.py`, `mc.py` (the simulator; its fast form and the exact sums agree to the rupee over 4,000,000 years), `check.py` (a second count of the history and a second simulator in plain Python), `december.py` (the last two weeks).

## 1 then 4 with the added lots bought earlier and the stop at break-even (1 January 2027)

Asked for by the owner. `earlier/PLAN.md` was written first. 8,624 combinations (6,093 different ones): the added lots at +10% to +20%, the first buy-price stop at +10% to +30%, and the stop for all four lots raised 0, 25, 50, 75 or 100% of the way from the first buy price to the average price, or to break-even after costs, at once or at a later gain. Every one on the same 1,120 trades and the same 100,000 simulated years in five views; the table on 10,000,000. Today's 1 then 4 = 1.

| | Simulated year | Deepest fall | Profit / fall | Years at the 30% limit | Never tuned on: profit / fall | Since September 2025: profit / fall | Bad fills: profit / fall |
|---|---|---|---|---|---|---|---|
| Today's 1 then 4: add at +20%, stop at the first buy price | 1.00 | 1.00 | 1.95 | 14% | 0.87 | 1.37 | 0.61 |
| **Add at +18%, stop half way to break-even at once, full break-even at +40%** | 1.09 | 0.89 | 2.39 | 7% | 1.65 | 1.97 | 0.75 |
| Add at +19%, stop half way at once | 1.10 | 0.89 | 2.40 | 7% | 1.49 | 1.46 | 0.82 |
| Add at +20%, full break-even at once | 0.48 | 0.64 | 1.46 | 4% | 0.62 | 1.13 | -0.04 |
| Add at +18%, full break-even at once | 0.42 | 0.67 | 1.22 | 6% | 0.47 | 1.31 | -0.20 |
| Add at +15%, full break-even at once | 0.39 | 0.67 | 1.15 | 5% | 0.66 | 0.63 | -0.33 |
| Add at +15%, stop at the first buy price | 0.86 | 1.10 | 1.52 | 22% | 0.93 | 1.38 | 0.26 |

- **Full break-even the moment four lots are held costs half the profit or more at every level.** The stop then sits about 4% under the price just paid. Three trades in four with added lots end there, and only half of the money of today's 37 biggest winners is kept.
- **Half way keeps 95% of that money** and cuts the average loss on a trade with added lots by a third. Full break-even can follow at +40% at no cost (it changes 4 trades); at +30% it costs a fifth of the year.
- **Buying at +10% to +16% does not lower the risk.** The best of those on profit against fall gets 1.98 against today's 1.95, with twice the years at the limit: more trades reach the trigger and come back.
- 46 of the 6,093 beat today's on profit against fall and on years at the limit in all four views. 42 of them add at +18% or +19%, the other 4 at +20%; 44 raise the stop a quarter or half way.
- **Two stops, the first lot at its own buy price and the added lots at the higher level, are no better** (`split.py`, 1,000,000 years): at +18% half way 2.29 on profit against fall, with one stop for all four 2.37. With the added lots at the full average they help (1.79 against 1.46 at +20%) but still earn 0.59 of today's year.
- In real stretches of 50 trading weeks, in order and not redrawn: same profit as today's, a fifth less fall.

- **When the added lots are bought** (`when.py`), add at +18%, stop half way, a year on the starting balance: 50% at the next minute's open, as tested; 49% at the touch; 47% one minute later; 45% two minutes later.
- **Lots with the balance** (`ladder.py`), 300,000 simulated years. Two lots for every 1,00,000 in total, a quarter of them first: 64% a year, 8% of years at the 30% limit. One and three from 2,00,000 to 4,00,000: 54%, 7%. One and three also under 2,00,000: 56%, 11%. The first is the one all figures here stand for.

**Not proven.** With weeks redrawn it has the better profit against fall in 85% of histories (99% on the never-tuned years), but 6,093 were tried: counting them all, the chance that a best one this good is luck is 21% to 26% on the never-tuned years and 43% to 75% on all trades. The single best pick of one half does not hold up in the other half. +17% is clearly weaker than +18%, so the exact level matters more than it should. In the one real order from January 2020 the new rule reaches the 30% limit in 2024, where today's does not; from September 2025 both reach it in 2026.

Full size from the start with the loss cut: `fullsize/README.md`.

### Ulcer index and Sharpe

The ulcer index is the root mean square of the percentage below the last high, session by session: lower is calmer. Each cell is ulcer index / Sharpe. History since 2020 with lots for a fixed balance; simulated years 1,000,000, lots following the balance, brakes on.

| | History since 2020 | Simulated year, all trades | Simulated year, since September 2025 |
|---|---|---|---|
| v24 | 6.5% / 1.25 | 8.2% / 1.00 | 12.4% / 0.29 |
| v24 + v25 | 5.7% / 1.36 | 8.5% / 1.13 | 13.1% / 0.34 |
| 1 then 3 | 5.5% / 1.20 | 8.0% / 1.00 | 12.5% / 0.34 |
| 1 then 4, as first planned | 6.0% / 1.20 | 10.3% / 0.89 | 15.3% / 0.25 |
| 1 then 4, add +20%, stop half way | 5.0% / 1.23 | 9.1% / 0.97 | 14.2% / 0.26 |
| 1 then 4, add +18%, stop half way | 5.2% / 1.30 | 8.8% / 1.05 | 12.6% / 0.57 |
| 1 then 4, add +20%, stop at the average | 8.4% / 0.83 | 7.7% / 0.65 | 10.8% / 0.30 |
| 1 then 4, add +20%, two stops | 6.9% / 1.00 | 7.4% / 0.86 | 11.1% / 0.41 |

`ulcer.py`; `ucheck.py` counts it again in plain Python, `same.py` compares the two on identical weeks. The first check left out trades on four weekend sessions and read 1 then 3 and 1 then 4 too low; the simulator was right.

`earlier/`: `ex.py` and `ex2.py` (the trade with the new settings; with today's settings it gives today's 1,120 exits exactly), `scan.py`, `many.py` and `sim.py` (simulators, equal to the one in `billion/`), `near.py`, `near2.py` (settings around the best, the later step to full break-even), `luck.py`, `roll.py`, `finals.py`, `second.py` and `second2.py` (the exits written again in plain Python: seven settings, every trade equal).

## What to be careful about
- **It depends on a few large winners.** Without its best 5 trades the added lot makes +1.8% on the days v24 was not tuned on, and -0.2% on their NIFTY part alone.
- **Stops filled at the worst price of their minute** cut the added lot to +1.0% on the first 1,445 trades and to +0.3% outside the tuned years.
- **It does not beat a purchase at a random later minute by a clear margin** (29% of random draws do as well; 10% outside the tuned years). The gain comes from putting less at risk while a trade can still
  fail and more once it cannot cost the first lots anything, not from a new signal.
- **It wins less often**: one trade in three instead of nearly one in two.
- **The quiet-day rule did nothing on the new days** (it left out 19 of 386). Its support is the older days.
- With 4 to 6 days to expiry, all that NIFTY offers since September 2025, the added lot has 84% outside the tuned years.
- More lots are open once a trade is up 20%. A sudden jump then costs more than the plan.

## The other frameworks
| Framework | Tested | Result |
|---|---|---|
| Losing trades | How far losers had ever been up | 44% never reached +5%. No exit can save those; only a smaller first purchase does |
| Failed breakout | Each of the three exits removed | Each is worth 0.1 to 0.3 points a trade. Kept |
| Failed breakout | A second try after a losing exit, on a new high or low (230 trades) | -0.4% each. No |
| Rising stop, late take-profit, 30% stop | 12 other settings with the added lots | None better in all five groups |
| Clock | Time of entry | Later entries look better in all groups together, but not in each. Not taken |
| Orders | Charges and slippage | 0.8% of the premium a trade, about a quarter of the gross result |

## Files
`base.py` loads the trades, `anatomy.py` the first table of where the money goes, `levels.py` and `stress.py` the added lot, `legs.py`, `frameworks.py`, `exits_after.py`, `other_entries.py` the packages and
the other ideas, `judge.py`, `look.py`, `near.py` the new days, `final.py`, `pair.py` the totals. They need the engine of the lab, `research/validation` (branch `risk-work`) and the price files:
Zenodo record 10899828 and Kaggle mvignesh2k19/nifty-banknifty-options-1min-2020-2024-mirror. Paths are written as `/lab/...`.
