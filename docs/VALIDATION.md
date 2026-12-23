# Validation of v23.2, 23 December 2026

The full institutional checklist, run on the live strategy's rules with real NIFTY option prices: 881 trades, December 2020
to December 2026. Pass marks were committed before any test ran ([PLAN.md](../research/validation/PLAN.md)). Nothing in the
program, its stops, its size or its halts was changed.

**Result: 13 passed, 7 failed, 1 weak, 2 measured only, 1 could not be run. The edge is not proven.** The code, the data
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
| 2.5 Replay on 5-second bars | 41 trades, September to December 2026: same exit reason on all, average difference −₹0.25 a unit | **Passed**, for the rules |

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
| 5.1 Live against backtest | The live trades are on the VM. The tool is ready: `track.py` | **Not run** |
| 5.2 Kill switches | See below | **Failed** |
| 5.3 Repeat runs | Two separate runs identical to the last bit | **Passed** |

The backend's own suite passes (1,689 tests). Faults were then put into the newest program template, on its simulated
broker. **The live program is not in this repository, so these results are for the template, not for v23.2.**

- **Halted correctly:** daily and weekly loss limits, losing streak, drawdown, desk halt, no option price, no candles. After
  3 refused buys it stops for the day. A 60% gap is sold within a minute.
- **Index candles that stopped 30 minutes ago: it still bought.** Nothing checks the age of the last candle. (The retired
  engine did refuse candles older than 180 seconds.)
- **A frozen option price:** the resting stop still sells. If the price jumps past the stop's limit as well, the program
  sees nothing wrong and holds until 15:10.
- **A wide or crossed spread:** it reads only the last price, never bid and offer, so it cannot tell. With the offer 15% above
  a stale last price the limit order missed, then **the second try went as a market order and bought there**.
- The daily limit stops new entries; it does not close an open trade. With one trade a day only the stop does that.
- The control plane's order gate (`backend/oms/risk.py`) refuses loss, rate, stale-price and price-band breaches correctly,
  but an uploaded program's orders do not pass through it. It has no check for a crossed or wide spread.

## 6. Paper, pilot, full size

`track.py` compares live trades with the backtest, in % of premium. It reports and changes nothing.

- **What it says about 2026.** Had it been watching from June 2026, trades fell below the 2-sigma band at the first look (trade
  20, 22 July) and below 3 sigma on 3 September. By 18 December they were back to −1.8 sigma.
- **How much to trust it.** If the edge is real, a 2-sigma alarm checked after every trade goes off falsely in 10% of 250-trade
  stretches (about 20 months).
  If the edge is gone, it notices in 29% of cases by trade 60 and 72% by trade 250. **A quiet first 60 trades proves nothing.**
- Telling the backtest's edge from no edge takes about 360 trades, over two years; if only half of it is real, 1,440.

## For the owner to decide

Nothing below has been done.

1. **Size.** One lot is the smallest pilot there is, so "1–5% of capital" is not possible on a small account. On this evidence:
   stay at one lot until the live record supports more.
2. **A rule for the bands.** For example: 2 sigma below, no size increase; 3 sigma below, stop and review. It could message
   only, or halt.
3. **Data guards in the live program:** refuse an entry on candles older than about 2 minutes or a spread over a set limit, never
   follow an unfilled buy with a market order, and warn when an open trade's price has not moved for some minutes. First
   check which of these v23.2 already has.
4. **Do not pick new settings from the unseen days.** They would stop being unseen.

## What this cannot show

No public order-by-order feed exists for these options, so queue position is estimated from quotes. There are no NIFTY
minute or option prices for the 1970s or 2008. Barra and Axioma factors are licensed; simple Indian ones stand in. The live
program's own code was not run. The unseen sample is small: it neither proves nor rules out an edge.
