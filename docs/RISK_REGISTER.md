# Risk register: trading program v21 and v22

Every problem found in the risk review of 22 December 2026, and where each one stands. **The
trading program has not been changed**: every fault below that is marked as the program's is still
in v21 and v22. The dashboard around it, the template for the next program and the cost figures
have been. No stop, size or limit was changed. Any fix to the program needs the owner's go-ahead
(see [PROGRAM_CHANGELOG.md](PROGRAM_CHANGELOG.md), "Before a version trades real money").

This repository is public. Rupee results, the live record, account details and security items stay
with the owner. Results below are in percent, profit factor or counts. "Account" means a model
account sized for two lots.

v22 is v21 plus two exits for winning trades: a profit floor (`FLOOR`) and a volatility exit
(`IV_GAIN`). Its change-log entry is on the branch `v22-profit-exit`.

**Conclusion: do not upload v22.** It made money in the backtest and lost money on data it had
never seen. v21 did the same.

How each item is known:

- **Reproduced**: the program's own trading loop did it against a simulated broker.
- **Measured**: calculated from real NIFTY option prices.
- **Modelled**: option prices calculated by formula, not real quotes.
- **Read**: seen in the code, not run.

## Where each item stands

As of 22 December 2026. What the desk (this repository's server and dashboard) does takes effect
once the server is updated. The alerts are explained in the [runbook](RUNBOOK.md), section 19.

F1 to F15 are handled in the [template](templates/meridian_program_template.py) the next program
starts from, and tested there against a simulated broker, not against Angel. A fixed v21 can take its
order handling over.

| Item | In v21 and v22 | What the desk does now |
|---|---|---|
| F1, F2 | Not fixed | Critical alert when the program reports a position that differs from Angel's; a warning when the balance moves with no trade |
| F3, F8 | Not fixed | Warning after three failed requests in five minutes with a trade open |
| F4, F7 | Not fixed | Critical alert when the program comes back without the trade it held, or has bought again. If it died before its status ever showed the buy, the desk cannot see it (decision 3) |
| F5 | The desk caused it | **Fixed.** One interrupt per stop, whoever asks and however often |
| F6 | Not fixed | Critical alert 15 seconds after the login is lost with a trade open |
| F9, F12 | Not fixed | Critical alert after 30 seconds with no stop order resting at the exchange |
| F10, F13 | Not fixed; each changes a live exit (decisions 6 and 7) | Nothing it could see in time |
| F11, F14 | Not fixed | Critical alert after 30 seconds without a price, or 3 minutes at the same one |
| F15 | Decision 4 | Says what was open once the server is back |
| F16 | Works as intended | Checks the server's address from 08:30 on trading days, before the program starts |
| F17 | Works as intended | Warning when the balance moves with no trade; the after-close check lists fills nobody recorded. The cure is a separate account for manual trades |
| S11 | v22's own estimate still uses 0.10% | **Fixed.** The lab, the replays and the desk's estimates use 0.15% from 1 April 2026, and the rate of the day before that. Real trades were always booked with Angel's own charges |
| S12 | The desk's figures | **Fixed.** Analytics and the quarterly study judge the program by the trades it closed itself |
| S1–S10, T1–T4, M2–M5, D7 | Facts about the strategy and the market. No code fixes them | Reads what early signs there are (section 7) |
| D1–D6, T5, M1 | Decisions 1 and 8 to 11 | The same |
| D8 | Falls as the F items are fixed | |
| C1–C5 | Questions for Angel and for counsel: [COMPLIANCE.md](COMPLIANCE.md) | |

## 1. Order handling and program faults

| ID | Problem | What happens | Seen in | Known by |
|---|---|---|---|---|
| F1 | The reply to a buy is lost and the broker's position list is 8 or more seconds late | Buys twice | v21, v22 | Reproduced |
| F2 | The same on a sell | Sells twice and is left short; only a warning is logged | v21, v22 | Reproduced |
| F3 | The balance request times out | The program stops checking its own stop until the request ends | v21, v22 | Reproduced; also seen in the live log |
| F4 | The state file is cut off by a crash or a full disk | Forgets the open trade, can buy again, and resets the drawdown halt and the losing streak. The old stop order stays at the broker | v21, v22 | Reproduced |
| F5 | Stop is pressed twice, or Emergency Stop after Stop | The program can die with the trade open and no stop at the broker | v21, v22 | Reproduced |
| F6 | The broker ends the login | Cannot sell, even at 15:10. Only the broker's resting stop and its own square-off remain | v21, v22 | Reproduced |
| F7 | The server dies just after a buy | Buys again on restart | v22 (v21 not tested) | Reproduced |
| F8 | The order list cannot be read | Does not sell until the list is back | v22 (v21 not tested) | Reproduced |
| F9 | A market sell does not fill | Keeps retrying, with no resting stop meanwhile | v22 (v21 not tested) | Reproduced |
| F10 | One wrong price reading | Sells at once, with no second check | v22 (v21 not tested) | Reproduced |
| F11 | Repeated price refusals | Each pause doubles, up to 60 seconds, and does not reset that day | v22 (v21 not tested) | Reproduced; not seen live |
| F12 | Just after a buy | No stop at the broker for about 2 seconds. If the broker refuses the stop 5 times, there is none | v22 | Read |
| F13 | A fast fall jumps past the resting stop | The stop will not sell more than 5% below its trigger, so it can stay unfilled. In 17 recorded sessions, prices passed that limit in 0.7% of stop crossings | v22 | Read, measured |
| F14 | The option price cannot be read | The program's own exits go quiet, with no alert | v22 | Read |
| F15 | The server reboots | The program is killed without selling | v22 | Read |
| F16 | The server's IP address changes | The program refuses to start | v22 | Read |
| F17 | Manual trades in the same account | Distort the program's profit, limits and lot size | v22 | Read |

What the worst cases cost, at two lots:

| Event | Share of the account |
|---|---|
| Normal full stop | 4–6% |
| Option goes to zero and nothing sells | 14–19% |
| The same after F1 (bought twice) | 29–38% |
| The same after buying three times (the code allows it; not reproduced) | 43–57% |
| Short after F2 | No limit |

## 2. The strategy's edge is not proven

Real option prices, two lots, ₹0.30 slippage a side, broker charges with STT at 0.15%.

| Period | Trades | v22 profit factor | v22 wins | v22 average per trade, % of premium | v21 result |
|---|---|---|---|---|---|
| Before the backtest (Dec 2020 – May 2021) | 57 | 1.07 | 39% | +1.9% | Small profit |
| Backtest (May 2021 – May 2026) | 737 | 1.58 | 52% | +4.8% | Profit, factor 1.54 |
| After the backtest (Jun – Dec 2026) | 84 | 0.74 | 43% | −2.2% | Loss, about half of v22's |

| ID | Problem | Evidence |
|---|---|---|
| S1 | v22 loses on unseen data | 141 unseen trades, profit factor 0.85. If the backtest were true, seven months as bad as June–December 2026 would come up about once in 200 tries or less |
| S2 | v22 hits its own −30% halt | Replaying June–December 2026 with the program's own sizing, it halts on 23 September 2026. v21 falls 28.4% and just misses |
| S3 | v22's profit floor looks over-fitted | Added about 3% to the backtest profit; made the unseen result worse |
| S4 | v22's volatility exit is untested | Fired on about 7 backtest trades and on no unseen trade |
| S5 | v21's previous-day exit (`PDAY_LOST`) looks over-fitted | Added about 8% to the backtest profit; made the unseen result worse |
| S6 | Good backtest settings do not carry over | Of 30,000 random settings, the best 1% in the backtest did worse on unseen data than the average setting |
| S7 | Re-tuning does not help | Re-choosing settings every six months gave 40% of the promised profit |
| S8 | Bad for the whole type of strategy, not only these versions | Only 5% of the 30,000 settings made money in June–December 2026 |
| S9 | Profit depends on a few trades | The best 20 of 737 trades made 56% of the backtest profit. Without the best 40, about 7% of it is left |
| S10 | The sample is small | 141 unseen trades show the backtest is too optimistic, not that the edge is zero. Being sure would take about 360 trades, or 2.5 years |
| S11 | Costs were understated | The lab and v22's code use STT 0.10%; the broker charges 0.15%. The profit floor keeps slightly less than stated |
| S12 | Live results are a mix | Some live trades were closed by hand. Judge the program only on trades it closed itself |

October–December 2026 was profitable for both versions; the losses came from June to September.

## 3. Drawdown and account limits

100,000 simulated years each, built from real weeks kept in blocks:

| If the future looks like | Losing year | Middle result | Worst 5% | Typical drawdown | 1-in-20 drawdown | Hits the −30% halt |
|---|---|---|---|---|---|---|
| The backtest | 6% | +67% | −5% | −15.8% | −24.4% | 0.7% |
| All 878 trades | 16% | +46% | −16% | −17.2% | −30.5% | 10% |
| Only the unseen trades | 77% | −18% | −31% | −30.1% | −31.4% | 59% |

| ID | Problem | Evidence |
|---|---|---|
| D1 | The halt is likely over a longer run | 38% within three years on all 878 trades |
| D2 | v21 carries nearly the same risk | 17% losing year and 9% halt on all 878 trades |
| D3 | The halt can lock in a loss | In the 2026 replay it stopped v22 just before the October–December recovery |
| D4 | The halts do not cap a trade | The daily, weekly and −30% limits only block new entries; they never sell an open position |
| D5 | The halt counts from the highest unrealised balance | Once hit, it stays until someone resets it |
| D6 | Size drops at each ₹1,00,000 step | Just below a step the program trades one lot fewer, so losses are taken at the larger size and recovered at the smaller |
| D7 | Long waits and losing streaks | 297 days without a new high and 20 of 61 losing months in the backtest. Expect 8–9 losses in a row in a 1-in-20 year |
| D8 | Faults make it worse | With assumed rates of order faults, missed trades and heavy slippage, a losing year rises from 17% to 33% |

## 4. Stress

NIFTY jumps against an open trade before the stop can act (modelled, sold 5% below the new price):

| Jump | Typical loss, % of account | 1-in-20 | Worst |
|---|---|---|---|
| 1% | 6.5% | 8.9% | 11.3% |
| 2% | 9.4% | 12.6% | 15.7% |
| 3% | 10.6% | 14.8% | 19.2% |
| 5% | 11.2% | 16.8% | 25.3% |
| 10% | 11.3% | 17.6% | 32.0% |

| ID | Problem | Evidence |
|---|---|---|
| T1 | Slippage removes the profit | Break-even is ₹3.53 a side on all trades. Against the assumed ₹0.30, ₹1 a side takes away 22% of the profit and ₹2 takes 53% |
| T2 | Stops slip more than assumed | Real quotes were 0.8% below the stop level on average, and 2.6% in a 1-in-20 case. That takes away about 11% of the profit |
| T3 | Late exits | 5 minutes late on every trade costs 10% of the profit; 15 minutes costs 35% |
| T4 | The program dies with a trade open | With the broker's stop resting, it costs 69–84% of an average trade's profit, worst 6% of the account. With no stop at the broker, worst 14% |
| T5 | Size can outgrow the market | The best buyer covered 130 units 89% of the time, but 650 units (10 lots) only 21%. Quotes are from Oct–Nov 2026, not a panic |

Real crash days were not the problem: v22 won on 6 of the 8 trades it took on the ten biggest NIFTY falls.

## 5. Market scenarios

| ID | Problem | Evidence |
|---|---|---|
| M1 | Quiet markets lose money | 164 trades with India VIX at 12 or lower the evening before lost money overall |
| M2 | Profit needs wild days | The wildest 5% of days made about 60% of all profit. The calmest quarter lost heavily. Both are known only afterwards |
| M3 | A long flat market | 2015–2018 (modelled option prices): 575 trades, profit factor 1.03, so close to nothing for four years |
| M4 | Volatility falls while NIFTY stands still | A 30% fall typically costs 2% of the account, and 4% in a 1-in-20 case (modelled) |
| M5 | Weekly options could end | 670 of the 878 trades used weekly contracts |

## 6. Rules and compliance

From search summaries, not the full rules. Not legal advice; the questions for counsel are in
[COMPLIANCE.md](COMPLIANCE.md).

| ID | Problem | Why it matters |
|---|---|---|
| C1 | Market orders from algorithms | The broker's pages conflict: one says prohibited, another says converted to limit orders. A refused exit is the danger. Get the answer in writing |
| C2 | API access rules | A fixed IP address is required and there is an order-rate limit. The program is far below the limit; a breach could block API access |
| C3 | Trading other people's money | A self-built algorithm is for its owner and close family. Managing outside money needs registration |
| C4 | Showing returns to investors | Backtests and reports may count as advertising |
| C5 | Tax | F&O is business income. Filing late loses the right to carry losses forward |

## 7. Pre-mortem: v22 has blown up. Why?

Ranked by likelihood times cost. The ranking is judgement; the evidence is above.

The desk reads the early signs of every rank but 6 and 8 by itself: Reliability, "Early signs of
trouble". One that turns on is said once, after the close, and the weekly message lists those that
are on. They inform; none of them stops the program or changes a limit.

| Rank | Cause | Items | Early sign | What prevents it |
|---|---|---|---|---|
| 1 | The profit was partly fitted to the past | S1–S7 | Average trade below zero after 60 new trades | Paper first; add no more exits to the same data |
| 2 | A long quiet market | M1–M3 | VIX under 12, small daily ranges | Smaller size, or a tested quiet-market rule |
| 3 | The program bought or sold twice | F1, F2, F4, F7 | Position differs from the Journal | Fix order handling before real money |
| 4 | The halt locked in the loss | D3, D5 | Drawdown past −20% | Decide in advance what happens at −20% and −30% |
| 5 | A position was left without a stop | F5, F6, F9, F12 | Balance or login errors in the log | Fix the faults; keep the broker's app open as a backup |
| 6 | A sudden jump during a trade | Section 4, F13 | None | Only smaller size helps |
| 7 | Size grew faster than liquidity | T5 | Slippage above ₹1 a side | Cap the lots; watch the slippage report |
| 8 | The rules changed | M5, C1–C3 | SEBI, exchange or broker circulars | Re-test before trading under new rules |
| 9 | Hand-closed trades hid the program's own result | S12 | Program-closed trades negative | Judge only trades the program closed |
| 10 | Luck was trusted | S9 | Missed trades, downtime | Keep the server up on every trading day |

## 8. Decisions for the owner

Each of these changes what is traded, how a trade ends or how it is sized, so none was made here.
"Suggested" is advice, not a decision. Anything marked *test* needs a replay on real prices first.

| No. | Decision | Options | For and against | Suggested |
|---|---|---|---|---|
| 1 | Which version trades real money (S1–S8, D2) | (a) v21 on paper until decision 2 is done and it has 60 new trades; (b) v21 live with one lot; (c) as now | v21 lost on unseen data too, about half of what v22 lost. F1–F4 and F6 were reproduced in it | (a). v22 stays out in any case |
| 2 | Fix v21's order handling (F1–F4, F6–F9, F11, F12, F14) | (a) yes; (b) no | Needs the program's file with the credentials blanked. No entry, exit, stop or size changes, and the backtest must give the same trades | (a), before real money |
| 3 | Ask Angel before a crashed program is started again (F4, F7) | (a) the desk signs in once, read-only, and holds the start if a position is open that the program's record lacks; (b) as now | Covers the case no alert can see. The start comes some seconds later | (a) |
| 4 | An open trade when the server goes down (F15, T4) | (a) hold: the stop at the exchange protects it, as now; (b) sell: the desk presses Stop before the network goes | With that stop resting, a dead program cost at worst 6% of the account. (b) sells at every restart, planned ones included | (a), and restart the server only outside market hours |
| 5 | A Stop that takes longer than 75 seconds (F5, F9) | (a) the desk ends the program, sold or not, as now; (b) it waits while the program is still selling, alerts at 75 seconds, and a person can force it | (a) can leave the trade open with its stop already cancelled | (b) |
| 6 | One wrong price sells (F10) | (a) as now; (b) a price more than 15% from the one before counts only when a second reading agrees | In a real crash (b) sells one reading later. The template does (b) | (b), *test* |
| 7 | How far below its trigger the resting stop may sell (F13) | (a) 5%, as now; (b) wider | Prices passed 5% in 0.7% of stop crossings. Wider fills more surely, at a worse price | *test* |
| 8 | The −30% halt (D1, D3, D5) | (a) keep it, and write down now what happens at −20% and at −30%; (b) cut the size at −20%; (c) halt earlier | 38% chance of hitting it within three years (all 878 trades), and it locked in the loss in the 2026 replay | (a) now; (b) *test* |
| 9 | No limit on the loss of an open trade (D4) | (a) as now; (b) sell when the open trade takes the day past its loss limit | The daily and weekly limits only block the next entry | *test* |
| 10 | Lots (D6, T5) | (a) as now; (b) a cap on the number of lots; (c) drop a lot only some way below the step | The best buyer covered 650 units (10 lots) 21% of the time | (b), before the balance grows |
| 11 | Quiet markets (M1) | (a) watch, as now; (b) smaller size or no trade after India VIX closes at 12 or lower | (b) was found in data that has been used before, so it needs new data | (a) |
| 12 | Market orders (C1) | (a) ask Angel in writing, then decide; (b) change to limit orders past the market price now | A refused sale is the danger | (a), this week |
| 13 | The retired built-in engine, which has F1 and F2 as well | (a) leave it switched off; (b) remove it; (c) fix it | Nothing uses it | (a) |

## 9. How far to trust this

- The new price data matched the lab's old data on every overlapping trade, and v22's own code gave
  nearly the same June–December 2026 result as the replay.
- Sudden jumps, volatility falls and everything before December 2020 use modelled option prices.
- Fault rates in D8 are assumptions.
- What the desk and the template now do was tested with simulated faults. None of it has met a real one.
- **Do not pick a new version from the unseen data.** A few variants did better on it, but choosing
  one now would repeat the over-fitting.
