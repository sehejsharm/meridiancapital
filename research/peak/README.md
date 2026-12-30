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

`panel.py` builds every minute of every trade, `rules.py`, `back.py`, `model.py` search, `mc.py` simulates, `check.py` is second code for the pattern rule and the year simulator.
