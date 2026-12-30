# Can v24 sell near the top? No (30 December 2026)

Asked for by the owner: find what the good hand stops had in common and make an exit of it. `PLAN.md` was written first. 1,115 NIFTY trades, 2017 to December 2026, 378 of them on days v24 was never tuned on; 1,000,000 simulated years for each exit, the same weeks for all.

| Exit | Average trade, v24 = 1 | On never-tuned days, v24 = 1 | Better than v24 | Average simulated year, v24 = 1 |
|---|---|---|---|---|
| The pattern of the good hand stops: best gain 25%+, slipped 3 points, before 12:00 | 0.78 | 0.48 | 1% | 0.75 |
| Sell at +25% | 0.50 | -0.01 | 0% | 0.44 |
| Best of 296 simple rules on the tuned years | 1.00 | 0.83 | 60% | 1.01 |
| Sell on a slip, buy back on a new high (best of 180) | 0.96 | 0.79 | 14% | 0.96 |
| A model that learns sell now or hold | 0.77 | 0.71 | 2% | 0.71 |

- **Selling there is right more often than not, and still loses.** At the first minute that looks like a good hand stop (149 trades) selling is better 56% of the time, by 13 points of gain; holding is better by 29 points the rest of the time. Selling keeps +25% on average, holding +30%.
- **The profit is in a few long runs.** The best 5% of v24's trades make 137% of its profit. The pattern would have cut 26 of those 56 short.
- **No setting passed.** 296 simple rules: the best on the tuned years acts on 11 of 1,115 trades, reaches 14% after counting them all, and is wrong on all 3 it touches on never-tuned days. 180 ways of selling and buying back: none better than v24 on either set of days.
- **Nothing at that minute tells the two apart.** Trained on earlier years only, the model's guess has no link with what happened next (-0.06 and -0.10 with a gain of 10% or more; 0.00 and -0.01 on all minutes). `control.py`: with a planted reading that knows half the truth the same model finds the edge, so the method works; with a weak one (0.24) it does not.
- Only the deepest fall improves, by about a tenth for the pattern.
- Not tested: order-book depth or trades by size (no history), and prices finer than a minute.

## The 296 rules against adding lots and v25, since the weekly expiry moved to Tuesday (September 2025 to December 2026)

Asked for by the owner. The same 191 trades in 66 weeks, 1,000,000 simulated years for every rule and plan, the same weeks for all.

| | Simulated year, v24 = 1 | Simulated profit / deepest fall | Years at the 30% limit | Same contracts (4 to 6 days left) before September 2025, average trade, v24 = 1 |
|---|---|---|---|---|
| v24 | 1.00 | 0.91 | 24% | 1.00 |
| 1 then 3 | 1.64 | 1.50 | 24% | 1.10 |
| 1 then 4 | 2.39 | 1.75 | 36% | 1.38 |
| v24 + v25, every day | 1.15 | 0.98 | 29% | 1.16 |
| Best of the 296 here: best gain 25%+, slipped 10 points, before 11:30 | 1.57 | 1.41 | 19% | 0.88 |
| Middle of the 296 | 0.67 | 0.65 | 22% | 0.82 |

- None of the 296 earns as much as 1 then 3 or 1 then 4, or as much against its deepest fall. 35 earn more than v24; none of those 35 beat it on all earlier trades.
- The best one acts on 15 of the 191 trades. It has a 95% chance of being real after counting all 296, **but the idea came from trades inside this period**, and before it the same rule lost against v24 on every length of contract.
- Picked fairly, on earlier trades only, the chosen rule earns less than v24 here.
- With bad fills 1 then 4 still earns most in the simulated year; 4 of the 296 are ahead of it on profit against fall.

`era296.py` (the run), `why.py` and `before.py` (the same rules and plans on earlier trades).

`panel.py` builds every minute of every trade, `rules.py`, `back.py`, `model.py` search, `mc.py` simulates, `check.py` is second code for the pattern rule and the year simulator.
