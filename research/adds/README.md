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
