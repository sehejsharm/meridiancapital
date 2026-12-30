# v24's breakout and v25's trend day side by side (30 December 2026)

Asked for by the owner: something better than v24 on NIFTY. Research only: nothing here trades. Real one-minute option prices, charges and slippage taken off. [PLAN.md](PLAN.md) was written before each look.
Figures are ratios to v24 with 2 lots, or percentages.

**The plan that passed (F1).** v24's 2 lots, only when India VIX closed above 12 the evening before, and 1 lot of v25's trend-day trade on any day. Strike, stops and exits are v24's for both. Up to 3 lots are open at once.

| NIFTY days | Profit, v24 = 1 | Yearly Sharpe, v24 / F1 | Deepest fall, v24 = 1 | Chance F1 makes more |
|---|---|---|---|---|
| Never tuned on (378 v24 trades): the one look | 2.00 | 0.31 / 0.57 | 0.82 | 98% |
| All, 2017 to 2026 (1,115) | 1.24 | 1.16 / 1.36 | 0.84 | 99% |
| Never tuned on, bad fills | a loss becomes a small profit | -0.19 / 0.05 | 0.73 | 95% |
| **4 to 6 days to expiry, never tuned on (181)** | 1.45 | 0.27 / 0.39 | 0.78 | **81%** |
| **4 to 6 days to expiry, all (501)** | 1.09 | 0.69 / 0.75 | 0.84 | **69%** |

It made more than v24 in each of the four never-tuned periods. Three lots of v24 on every trade have v24's own Sharpe (0.33), so the gain is not only the third lot.

One year with v24's brakes, lots following the balance, 1,000,000 runs, losing years / years at the 30% limit:

| Drawn from | v24 | F1 | F1 ahead in the same year |
|---|---|---|---|
| All NIFTY | 21.4% / 3.4% | 13.7% / 3.0% | 73% |
| Never tuned on | 48.3% / 7.5% | 32.9% / 7.6% | 79% |
| 4 to 6 days to expiry | 33.3% / 0.9% | 29.4% / 1.2% | 57% |
| 4 to 6 days, never tuned on | 46.4% / 3.1% | 39.3% / 4.0% | 62% |
| Since 28 May 2026 | 74.7% / 58.9% | 58.5% / 45.9% | 75% |
| Bad fills, all NIFTY | 43.1% / 9.2% | 32.3% / 8.6% | 69% |

## What to be careful about
- **Not proven on what NIFTY can trade now.** Expiry on Tuesdays leaves Wednesday to Friday, 4 to 6 days to expiry. The trend lot earned most of its profit with 2 or 3 days left. With 4 to 6 days, in the real order and
  each year from the same balance, F1 beats v24 only in 2024 and, slightly, 2025; it is level or behind in the other five years from 2020 to 2026.
- **The parts were seen before.** v25's rule was judged earlier on most of these days, and the VIX rule had been measured on them. Only the combination is new, so 98% flatters it somewhat.
- 45 settings were looked at on the choosing days, two were taken to the judging days.
- Replayed in the real order on all days, F1 beats v24 in 5 of 7 years from 2020; it is behind in 2023 and 2026, and both reach the 30% limit in 2026.
- It buys up to 3 lots at v24's starting capital, against the owner's rule of one lot a lakh. Inside that rule (1 and 1) it earns less than v24 and falls far less.

## Side by side with adding lots at +20% (30 December 2026)

Same days, fills, size limits and simulator; lots follow the balance in the same proportion in every plan. Average trading day with v24 = 1 / chance of a better total than v24 / losing years / years at the 30% limit.

| Plan | All NIFTY | Never tuned on | 4 to 6 days to expiry | 4 to 6 days, never tuned on |
|---|---|---|---|---|
| v24 | 1.00 / - / 21% / 3.4% | 1.00 / - / 48% / 7.5% | 1.00 / - / 33% / 0.9% | 1.00 / - / 46% / 3.1% |
| 1 then 3 | 0.99 / 47% / 15% / 4.6% | 1.38 / 75% / 36% / 10.7% | 1.25 / 87% / 22% / 1.6% | 1.68 / 80% / 34% / 4.6% |
| 1 then 4 | 1.24 / 93% / 17% / 12.9% | 1.79 / 84% / 36% / 21.2% | 1.58 / 97% / 21% / 5.0% | 2.09 / 85% / 32% / 10.6% |
| v24 + v25 | 1.40 / 99% / 14% / 3.0% | 1.96 / 98% / 33% / 7.6% | 1.27 / 70% / 29% / 1.2% | 1.60 / 82% / 39% / 4.0% |
| 1 then 3, quiet days skipped | 1.25 / 63% / 12% / 2.5% | 1.80 / 85% / 32% / 8.0% | 1.62 / 84% / 20% / 0.7% | 2.46 / 90% / 28% / 2.4% |
| 1 then 4, quiet days skipped | 1.57 / 96% / 13% / 7.9% | 2.33 / 92% / 32% / 16.7% | 2.06 / 97% / 18% / 2.5% | 3.07 / 93% / 26% / 6.1% |

- Over all years v24 + v25 has the best Sharpe. **With 4 to 6 days to expiry, all NIFTY offers now, adding lots does better than v24 + v25**, and more so without quiet days.
- v24 + v25 leaves quiet days out; the first two adding plans do not. The last two rows are the like-for-like ones.
- 1 then 4 earns most and reaches the 30% limit most often. None reaches 95% on days it was not tuned on with 4 to 6 days to expiry.

`four.py`, `check4.py` (second simulator).

## Only since the weekly expiry moved to Tuesday (September 2025 to December 2026)

Asked for by the owner: the four plans on this period alone, 191 trading days in 66 weeks, trading every Wednesday, Thursday and Friday. 1,000,000 simulated years each.

| Plan | Profit, v24 = 1 | Yearly Sharpe | Simulated profit / deepest fall | Years at the 30% limit | Wed to Fri sessions with a trade, before any brake |
|---|---|---|---|---|---|
| v24 | 1.00 | 0.54 | 0.91 | 24% | 100% |
| 1 then 3 | 1.63 | 0.86 | 1.50 | 24% | 100% |
| 1 then 4 | 2.05 | 0.89 | 1.75 | 36% | 100% |
| v24 + v25 | 1.21 | 0.63 | 0.98 | 29% | 100% |
| 1 then 3, quiet days skipped | 1.80 | 1.08 | 2.01 | 11% | 66% |
| 1 then 4, quiet days skipped | 2.19 | 1.10 | 2.24 | 18% | 66% |
| v24 + v25, quiet days skipped | 1.63 | 0.99 | 1.45 | 14% | 78% |

- Trading every day, 1 then 4 is first on profit and on profit against risk; on Sharpe it is level with 1 then 3. It is the best of the four on profit in 70% of redraws and on Sharpe in 48%: 66 weeks settle little.
- It is ahead of v24 on profit with 86%, not the 95% asked for elsewhere. It reaches the 30% limit most often, and then trades no more.
- Leaving quiet days out makes every plan safer and loses no profit here, but trades only two sessions in three.
- In the real order from v24's starting capital, all four that trade every day reach the 30% limit in 2026. With bad fills v24 and v24 + v25 lose money and the adding plans make little.
- Most of the period up to May 2026 belongs to the days v24 was tuned on. About six sessions have no prices, and nothing after 15 December 2026 is in.

`era2.py`, `era_check.py` (second simulator).

## What failed
| Idea | Result |
|---|---|
| Second lots 15 to 120 minutes after the breakout if it holds (F2 with the trend lot) | Good on the choosing days; on the judging days the added lot made nothing |
| The two lots on two channel lengths | Worse in every pair |
| Lots by agreement with the day's move since yesterday | Better in 2024 to 2026, worse before |
| Lots by whether the last 10, 20 or 40 breakouts worked | Worse |

`build.py` (one price store for 2020 to 2026: all 878 known v24 trades, 845 to the paisa, 33 with another late take-profit price), `ctx.py`, `round1.py`, `round2.py` (choosing), `judge1.py` (the look),
`stress.py`, `mcf.py` (simulated years), `check2.py` (second simulator, real order).
