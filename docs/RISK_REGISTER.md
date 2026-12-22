# Risk register: trading program v21 and v22

Every problem found in the risk review of 22 December 2026, and what was done about each the same day.

- **Fixed in v23**: the program file has the fix. It counts once the owner uploads it.
- **Fixed on the server**: in this repository. It counts once the VM is updated.
- **Watched**: nothing was changed, but the dashboard now looks for it and says so.
- **Server: alert**: the dashboard notices it from what the program writes, whichever version runs, and sends a message
  ([RUNBOOK.md](RUNBOOK.md), section 18).
- **Owner decides**: the fix would change a size, a limit or a rule. Section 9 has the measured options.
- **No fix**: a property of the strategy or the market.

v23 is v21 with its order handling rewritten: the same entries, exits, sizes and halts
(see [PROGRAM_CHANGELOG.md](PROGRAM_CHANGELOG.md)). Its faults were tested against a simulated broker,
not the real one. It was first built as v21.1 and renumbered the same day; it is not the "v23 study"
on the branch `v22-profit-exit`, which changed no program.

This repository is public. Rupee results, the live record, account details and security items stay
with the owner. Results below are in percent, profit factor or counts. "Account" means a model
account sized for two lots.

v22 is v21 plus two exits for winning trades: a profit floor (`FLOOR`) and a volatility exit
(`IV_GAIN`). Its change-log entry is on the branch `v22-profit-exit`.

**Conclusion: do not upload v22.** It made money in the backtest and lost money on data it had
never seen. v21 did the same. A second, independent data source confirmed both.

How each item is known:

- **Reproduced**: the program's own trading loop did it against a simulated broker.
- **Measured**: calculated from real NIFTY option prices.
- **Modelled**: option prices calculated by formula, not real quotes.
- **Read**: seen in the code, not run.

## 1. Order handling and program faults

| ID | Problem | What happens | Seen in | Known by | Status |
|---|---|---|---|---|---|
| F1 | The reply to a buy is lost and the broker's position list is 8 or more seconds late | Buys twice | v21, v22 | Reproduced | Fixed in v23: a lost answer is looked up in the order list, never sent again blind |
| F2 | The same on a sell | Sells twice and is left short; only a warning is logged | v21, v22 | Reproduced | Fixed in v23, the same way. If the order list itself lags more than about 10 seconds, a second sale is still possible; it is then reported. Server: a stop that booked no sale says so, instead of "sold on its way out" |
| F3 | The balance request times out | The program stops checking its own stop until the request ends | v21, v22 | Reproduced; also seen in the live log | Fixed in v23: the open trade's price is checked first on every pass |
| F4 | The state file is cut off by a crash or a full disk | Forgets the open trade, can buy again, and resets the drawdown halt and the losing streak. The old stop order stays at the broker | v21, v22 | Reproduced | Fixed in v23: written in one step with a copy kept; if neither can be read, no new trades that day. Server: alert when a program comes back without the trade it held |
| F5 | Stop is pressed twice, or Emergency Stop after Stop | The program can die with the trade open and no stop at the broker | v21, v22 | Reproduced | Fixed in v23, and on the server: a second stop waits for the first, and a program that runs out of time is reported as cut off, not as stopped |
| F6 | The broker ends the login | Cannot sell, even at 15:10. Only the broker's resting stop and its own square-off remain | v21, v22 | Reproduced | Fixed in v23: logs in again by itself. Server: alert if it cannot |
| F7 | The server dies just after a buy | Buys again on restart | v22 (v21 not tested) | Reproduced | Fixed in v23: every buy is written down before it is sent and looked for on restart. Server: alert, as for F4 |
| F8 | The order list cannot be read | Does not sell until the list is back | v22 (v21 not tested) | Reproduced | Fixed in v23: sells by moving the broker's own stop up to just under the price |
| F9 | A market sell does not fill | Keeps retrying, with no resting stop meanwhile | v22 (v21 not tested) | Reproduced | Fixed in v23: after a refused or unfilled market sale it tries a limit order 5–10% under the price |
| F10 | One wrong price reading | Sells at once, with no second check | v22 (v21 not tested) | Reproduced | Fixed in v23: a jump of more than 10% is read again before it is acted on |
| F11 | Repeated price refusals | Each pause doubles, up to 60 seconds, and does not reset that day | v22 (v21 not tested) | Reproduced; not seen live | Fixed in v23 |
| F12 | Just after a buy | No stop at the broker for about 2 seconds. If the broker refuses the stop 5 times, there is none | v22 | Read | Fixed in v23: the stop goes in right after the fill, and a missing stop is reported. Server: alert |
| F13 | A fast fall jumps past the resting stop | The stop will not sell more than 5% below its trigger, so it can stay unfilled. In 17 recorded sessions, prices passed that limit in 0.7% of stop crossings | v22 | Read, measured | No change needed while the program runs: it sells by itself, 1.5 seconds after such a jump in the test. It matters only if the program is down at that moment |
| F14 | The option price cannot be read | The program's own exits go quiet, with no alert | v22 | Read | Fixed in v23: reported after 30 seconds. Server: alert |
| F15 | The server reboots | The program is killed without selling | v22 | Read | Fixed in v23: leaves the trade under the broker's stop and takes it up again when the server is back |
| F16 | The server's IP address changes | The program refuses to start | v22 | Read | Fixed in v23: also accepts the address in the server's settings, so no new file is needed. Server: the address is checked from 08:30, before the program starts |
| F17 | Manual trades in the same account | Distort the program's profit, limits and lot size | v22 | Read | Watched: an option the program did not buy is reported, and so is a balance that moves while it holds nothing. Owner decides whether to stop manual trades in this account |
| F18 | Two starts at once: the Start button and the scheduler, or two algorithms | Two copies, or two algorithms on real money, on one account | The server | Reproduced | Fixed on the server: starts are taken one at a time |
| F19 | The API restarts after "off for today" (Halt, Flatten) | The program is started again the same day | The server | Reproduced | Fixed on the server: the day's stop is written down |
| F20 | A stop or an alert about a paper trade | Said to square it off at the broker. A paper copy holds the live program's own contract, so that sells the real trade | The server | Reproduced | Fixed on the server: a paper trade is named as one, and nothing is to be sold for it |
| F21 | A paper run whose trade file does not have "paper" in its name | Its trades are booked as real money: Blotter, NAV and tax | The server | Reproduced | Fixed on the server: the run decides, not the file's name |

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

| ID | Problem | Evidence | Status |
|---|---|---|---|
| S1 | v22 loses on unseen data | 141 unseen trades, profit factor 0.85. If the backtest were true, seven months as bad as June–December 2026 would come up about once in 200 tries or less | Confirmed. No fix: more exits fitted to the same data would make it worse |
| S2 | v22 hits its own −30% halt | Replaying June–December 2026 with the program's own sizing, it halts on 23 September 2026. v21 falls 28.4% and just misses | Confirmed, and worse: with STT at 0.15% v21 halts on the same day |
| S3 | v22's profit floor looks over-fitted | Added about 3% to the backtest profit; made the unseen result worse | v23 does not have it |
| S4 | v22's volatility exit is untested | Fired on about 7 backtest trades and on no unseen trade | v23 does not have it |
| S5 | v21's previous-day exit (`PDAY_LOST`) looks over-fitted | Added about 8% to the backtest profit; made the unseen result worse | Confirmed. Left in: choosing a version from the unseen data would repeat the mistake |
| S6 | Good backtest settings do not carry over | Of 30,000 random settings, the best 1% in the backtest did worse on unseen data than the average setting | No fix |
| S7 | Re-tuning does not help | Re-choosing settings every six months gave 40% of the promised profit | No fix |
| S8 | Bad for the whole type of strategy, not only these versions | Only 5% of the 30,000 settings made money in June–December 2026 | No fix |
| S9 | Profit depends on a few trades | The best 20 of 737 trades made 56% of the backtest profit. Without the best 40, about 7% of it is left | No fix. At today's costs on all 873 trades, the best 20 made 72% |
| S10 | The sample is small | 141 unseen trades show the backtest is too optimistic, not that the edge is zero. Being sure would take about 360 trades, or 2.5 years | Watched: average of the last 60 real trades |
| S11 | Costs were understated | The lab and v22's code use STT 0.10%; the broker charges 0.15%. The profit floor keeps slightly less than stated | Fixed in v23, on the dashboard, in the program template and in the research lab |
| S12 | Live results are a mix | Some live trades were closed by hand. Judge the program only on trades it closed itself | Fixed on the server: Analytics counts the two apart, and "Live against the backtest" and the quarterly study leave out trades closed by hand |

October–December 2026 was profitable for both versions; the losses came from June to September.

Checked again with other price sources (136 unseen trades, one lot, ₹0.30 slippage, STT 0.15%): profit factor
0.97 with v19's rules, 0.87 with v21's and 0.79 with v22's. Each set of exits added since v19 helped the
backtest and hurt the unseen result.

## 3. Drawdown and account limits

100,000 simulated years each, built from real weeks kept in blocks:

| If the future looks like | Losing year | Middle result | Worst 5% | Typical drawdown | 1-in-20 drawdown | Hits the −30% halt |
|---|---|---|---|---|---|---|
| The backtest | 6% | +67% | −5% | −15.8% | −24.4% | 0.7% |
| All 878 trades | 16% | +46% | −16% | −17.2% | −30.5% | 10% |
| Only the unseen trades | 77% | −18% | −31% | −30.1% | −31.4% | 59% |

| ID | Problem | Evidence | Status |
|---|---|---|---|
| D1 | The halt is likely over a longer run | 38% within three years on all 878 trades | Accepted by the owner, 22 December 2026: size stays at one lot per ₹1,00,000 |
| D2 | v21 carries nearly the same risk | 17% losing year and 9% halt on all 878 trades | Accepted by the owner, 22 December 2026: size stays at one lot per ₹1,00,000 |
| D3 | The halt can lock in a loss | In the 2026 replay it stopped v22 just before the October–December recovery | Owner decides. Tested: a lower halt makes this worse |
| D4 | The halts do not cap a trade | The daily, weekly and −30% limits only block new entries; they never sell an open position | No fix: the stop on each trade is what limits it |
| D5 | The halt counts from the highest unrealised balance | Once hit, it stays until someone resets it | Watched: a message at −20%. Owner decides |
| D6 | Size drops at each ₹1,00,000 step | Just below a step the program trades one lot fewer, so losses are taken at the larger size and recovered at the smaller | Accepted by the owner, 22 December 2026: size stays at one lot per ₹1,00,000 |
| D7 | Long waits and losing streaks | 297 days without a new high and 20 of 61 losing months in the backtest. Expect 8–9 losses in a row in a 1-in-20 year | No fix. At today's costs: 315 days, and 29 of 72 months |
| D8 | Faults make it worse | With assumed rates of order faults, missed trades and heavy slippage, a losing year rises from 17% to 33% | Fixed in v23 as far as the order faults go |

## 4. Stress

NIFTY jumps against an open trade before the stop can act (modelled, sold 5% below the new price):

| Jump | Typical loss, % of account | 1-in-20 | Worst |
|---|---|---|---|
| 1% | 6.5% | 8.9% | 11.3% |
| 2% | 9.4% | 12.6% | 15.7% |
| 3% | 10.6% | 14.8% | 19.2% |
| 5% | 11.2% | 16.8% | 25.3% |
| 10% | 11.3% | 17.6% | 32.0% |

| ID | Problem | Evidence | Status |
|---|---|---|---|
| T1 | Slippage removes the profit | Break-even is ₹3.53 a side on all trades. Against the assumed ₹0.30, ₹1 a side takes away 22% of the profit and ₹2 takes 53% | Watched: a message when real fills cost more than ₹1. At today's costs break-even is ₹3.07 |
| T2 | Stops slip more than assumed | Real quotes were 0.8% below the stop level on average, and 2.6% in a 1-in-20 case. That takes away about 11% of the profit | No fix |
| T3 | Late exits | 5 minutes late on every trade costs 10% of the profit; 15 minutes costs 35% | Alerts are quicker (F6, F12, F14) |
| T4 | The program dies with a trade open | With the broker's stop resting, it costs 69–84% of an average trade's profit, worst 6% of the account. With no stop at the broker, worst 14% | Fixed in v23 (F12, F15) |
| T5 | Size can outgrow the market | The best buyer covered 130 units 89% of the time, but 650 units (10 lots) only 21%. Quotes are from Oct–Nov 2026, not a panic | Not yet a problem at two lots. Owner decides on a lower cap before the account grows |

Real crash days were not the problem: v22 won on 6 of the 8 trades it took on the ten biggest NIFTY falls.

## 5. Market scenarios

| ID | Problem | Evidence | Status |
|---|---|---|---|
| M1 | Quiet markets lose money | 164 trades with India VIX at 12 or lower the evening before lost money overall | Watched, and measured: see section 9. Owner decides |
| M2 | Profit needs wild days | The wildest 5% of days made about 60% of all profit. The calmest quarter lost heavily. Both are known only afterwards | No fix |
| M3 | A long flat market | 2015–2018 (modelled option prices): 575 trades, profit factor 1.03, so close to nothing for four years | No fix |
| M4 | Volatility falls while NIFTY stands still | A 30% fall typically costs 2% of the account, and 4% in a 1-in-20 case (modelled) | No fix |
| M5 | Weekly options could end | 670 of the 878 trades used weekly contracts | No fix: test again if it happens |

## 6. Rules and compliance

From search summaries, not the full rules. Not legal advice; the questions for counsel are in
[COMPLIANCE.md](COMPLIANCE.md).

| ID | Problem | Why it matters | Status |
|---|---|---|---|
| C1 | Market orders from algorithms | The broker's pages conflict: one says prohibited, another says converted to limit orders. A refused exit is the danger. Get the answer in writing | Owner: ask the broker in writing. v23 falls back to a limit order if a market order is refused |
| C2 | API access rules | A fixed IP address is required and there is an order-rate limit. The program is far below the limit; a breach could block API access | Owner. The address can now be changed without a new file |
| C3 | Trading other people's money | A self-built algorithm is for its owner and close family. Managing outside money needs registration | Owner and counsel, before more outside money |
| C4 | Showing returns to investors | Backtests and reports may count as advertising | Owner and counsel |
| C5 | Tax | F&O is business income. Filing late loses the right to carry losses forward | Owner and accountant |

## 7. Pre-mortem: v22 has blown up. Why?

Ranked by likelihood times cost. The ranking is judgement; the evidence is above. Analytics → "Early signs" reads
the signs of every rank but 6 and 8 after each close, and sends one that turns on ([RUNBOOK.md](RUNBOOK.md), section 20).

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

## 8. How far to trust this

- The new price data matched the lab's old data on every overlapping trade, and v22's own code gave
  nearly the same June–December 2026 result as the replay.
- Sudden jumps, volatility falls and everything before December 2020 use modelled option prices.
- Fault rates in D8 are assumptions.
- **Do not pick a new version from the unseen data.** A few variants did better on it, but choosing
  one now would repeat the over-fitting.

## 9. The options, measured

One year of a ₹2,00,000 model account, 4,000 futures drawn from real four-week blocks of all 873 trades with
v21's rules and STT at 0.15%. "Weaker" is the same with half the profit per trade, which is closer to what
a strategy keeps once it leaves its backtest.

| Choice | Losing year | Halted at −30% | Middle result | 1-in-20 drawdown | Weaker: losing year | Weaker: middle result |
|---|---|---|---|---|---|---|
| As now: one lot per ₹1,00,000 | 19% | 5% | +38% | 30% | 44% | +7% |
| One lot per ₹2,00,000 | 10% | 1% | +24% | 22% | 28% | +11% |
| As now, but one lot once 20% down | 18% | 4% | +38% | 29% | 42% | +8% |
| As now, but halt at −20% | 23% | 34% | +34% | 21% | 47% | +3% |
| As now, but no trade after a quiet day (India VIX closed at 12 or lower) | 13% | 2% | +44% | 26% | 32% | +21% |

- **Size** is the strongest lever. If the profit is weaker than the backtest, one lot per ₹2,00,000 ends the
  middle year ahead of today's size with fewer losing years.
  **The owner chose to keep one lot per ₹1,00,000 (22 December 2026)**, knowing these figures.
- **A halt at −20%** is worse in every column but the drawdown.
- **The quiet-day rule**: chosen on trades up to 21 March 2024 only, it then raised the later profit by 7%
  and cut the drawdown. Against it: a search on shuffled volatility finds a gain this large 5% of the time,
  the option's own implied volatility does not show the same effect, and the idea came from looking at all the data.
