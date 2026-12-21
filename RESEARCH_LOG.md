# Research and improvement log

Every round: research an idea, change the code, test on 10 TRAIN data sets, keep the change only
if it also holds on 10 unseen TEST data sets. All numbers below are on synthetic (generated) price
data, because the build machine could not reach any exchange. They show whether a change makes
the agent trade more sensibly; they do NOT show that it will make money on real markets.
Past results, real or simulated, do not predict future results.

## Round 1 (v1): first working agent
- Strategies: trend (EMA 20/50) and mean reversion (Bollinger 20/2 + RSI 14), regime filter,
  volatility brake, risk guard, mock news analyst.
- Result on TEST data sets (median of 10, one year of 1h candles, $1,000 start):
  return -6.32%, max drawdown 10.28%, 82 round trips, $39 fees. 0 of 10 profitable.
- Finding: fees (0.1% a side) ate most of the result. The trend rule re-entered too often.

## Round 2 (v2): trade less, trade better
Research: published crypto trend-following work uses a rate-of-change entry with an ATR trailing
stop and finds trading costs and over-frequent rebalancing are the main drag
(arXiv 2602.11708; Monash Centre for Financial Studies summary).

Tried on TRAIN data sets (median return / median max drawdown / round trips):
| Variant | Return | Max DD | Trips |
| --- | --- | --- | --- |
| v1 baseline | -9.43% | 12.05% | 87 |
| cooldown 12 bars after exit | -9.39% | 11.31% | 74.5 |
| trend: only enter within 6 bars of a fresh cross | -3.70% | 5.37% | 35.5 |
| trend EMA 50/200 | -6.36% | 9.68% | 63.5 |
| new momentum strategy (72h, 3%) instead of trend | -6.32% | 8.89% | 54.5 |
| momentum (168h, 5%) instead of trend | -3.04% | 8.12% | 42 |
| **fresh cross + EMA 50/200 (picked)** | **-0.98%** | **3.58%** | **26.5** |
| fresh cross + cooldown 24 | -4.36% | 5.28% | 32 |
| fresh cross + momentum 168h | -7.07% | 9.19% | 61 |
| fresh cross, stop 3.5 ATR | -4.62% | 6.01% | 35.5 |

Confirmed on unseen TEST data sets:
| | v1 | v2 |
| --- | --- | --- |
| Median return | -6.32% | -1.97% |
| Median max drawdown | 10.28% | 3.92% |
| Worst year | -14.31% | -5.77% |
| Profitable data sets | 0 of 10 | 2 of 10 |
| Round trips | 82 | 24 |
| Fees | $39.05 | $11.80 |
| Buy and hold (same data) | -23.27% | -23.27% |

Kept: EMA 50/200 with fresh-cross entry is the new default. The momentum strategy and the
cooldown stay in the code, switched off, for real-data testing.

Still true after round 2: the agent loses a little on most simulated years. It loses far less
than buying and holding in falling markets and misses much of the gain in rising ones.

## Version 3: every coin, every quote currency, any exchange
- Coin discovery on any of 76 exchanges in the ccxt library, filtered by volume and spread.
- Portfolio limits: 5 positions, 60% total in coins, 15% per altcoin, 25% BTC/ETH, correlation 0.85.
- Demo market of 12 coins (incl. a BTC-quoted and a EUR-quoted pair), 10 unseen test years:
  median return -13.3%, worst -14.9%, median max drawdown 15.1% (the 15% drawdown stop ended
  trading in most years), 0 of 10 profitable, 134 round trips, $41 fees. Equal-weight buy and
  hold of the same coins: -41.0%. Trading more coins lost more than trading BTC alone (-2.0%),
  because the altcoins fall harder together. Not tuned yet: tuning waits for real data.

## Round 3 (v4): fix the many-coin losses
Question: why did 12 coins lose 13% when BTC alone lost 2%? Altcoins fall together, and on 1h
candles the agent traded 130 to 220 times a year, so fees and false signals added up.

Tried on 10 TRAIN demo markets (12 coins each):
| Variant | Median return | Worst year | Median max drop | Profitable | Trips |
| --- | --- | --- | --- | --- | --- |
| v3 baseline (1h) | -11.75% | -14.43% | 14.99% | 1 of 10 | 218 |
| market filter (BTC above EMA 200) | -11.23% | -15.59% | 13.12% | 3 of 10 | 122 |
| market filter EMA 500 | -6.15% | -14.26% | 11.03% | 1 of 10 | 123 |
| trend only, no dip buying | -9.75% | -15.02% | 12.12% | 2 of 10 | 134 |
| max 3 coins | -13.46% | -15.17% | 15.06% | 1 of 10 | 191 |
| 4h candles | +1.24% | -12.84% | 7.38% | 6 of 10 | 52 |
| 4h + max 3 coins | +1.26% | -11.28% | 6.64% | 6 of 10 | 49 |
| 4h + trend only | -2.44% | -5.34% | 6.88% | 3 of 10 | 29 |
| **4h + market filter EMA 500 (picked)** | **+1.03%** | **-5.06%** | **5.99%** | **6 of 10** | **33** |

Picked for the best worst year at almost the same median. Confirmed on 10 unseen TEST markets:
| | v3 | v4 |
| --- | --- | --- |
| Median return | -13.30% | -2.08% |
| Worst year | -14.91% | -8.51% |
| Median max drop | 15.11% | 6.39% |
| Profitable years | 0 of 10 | 4 of 10 |
| Round trips | 134 | 26 |
| Fees | $40.58 | $7.94 |
| Holding the same coins | -41.02% | -40.66% |

Single coin (BTC) on the same test sets: 1h -1.97% vs 4h -1.23%, max drop 3.9% vs 2.2%, but only
about 6 round trips a year on 4h. New defaults: 4h candles, market filter on (EMA 500).
Caution: the demo data is made by my own generator, which may favour slower signals. The arXiv
study above also found slower bars (6h) beat 1h on real crypto data, which is some support.

Also in v4: a redesigned dashboard, and research/real_data_report.py, which runs a walk-forward
test on two years of real candles and prints one block to paste back.

## Round 4 (v5): steadier sizing and phone alerts
Tried on 10 TRAIN demo markets, all on top of v4:
| Variant | Median return | Worst year | Median max drop |
| --- | --- | --- | --- |
| v4 baseline | +1.03% | -5.06% | 5.99% |
| shrink size as drawdown grows | +1.75% | -5.65% | 5.21% |
| volatility target 60% a year | -0.07% | -4.09% | 5.16% |
| volatility target 90% a year | +1.12% | -4.92% | 5.98% |
| drawdown + volatility 90% | +1.67% | -5.56% | 5.20% |
| **risk 0.75% per trade (picked)** | **+1.85%** | **-4.22%** | **5.03%** |
| risk 1.5% per trade | +0.91% | -5.09% | 6.15% |

On 10 unseen TEST markets: v4 -2.08% / worst -8.51% / drop 6.39% / 4 of 10 profitable;
v5 -1.33% / -6.96% / 5.79% / 5 of 10. Drawdown scaling on test: -1.85% / -7.24% / 5.54% /
3 of 10, so it stays available but off. These gains are small, within what chance could produce;
the honest reading is that smaller bets lose less while the strategy itself has no proven edge.

Also new: Telegram alerts for trades, status changes and errors (agent/alerts.py).

## Round 5 (v6): self-tuning tested and rejected; server kit
Idea: every 3 months, re-pick strategy settings (18 combinations of averages, stop width and
dip buying) using only the last year, then trade the next 3 months unseen. Two years of demo
candles, BTC only, second year out of sample:
| | Fixed v5 settings | Re-tuned every 3 months |
| --- | --- | --- |
| TRAIN data sets, median return | +0.67% | -1.13% |
| TRAIN, worst | -0.80% | -2.62% |
| TRAIN, profitable | 8 of 10 | 3 of 10 |
| TEST data sets, median return | +0.28% | -0.08% |
| TEST, worst | -4.59% | -5.22% |
| TEST, profitable | 6 of 10 | 5 of 10 |
Re-tuning chased whatever worked last year and did worse. Kept as a tool (agent/tuner.py), off.

Also new: deploy/ kit for an Ubuntu server (systemd services that restart themselves, .env
template, `run.py check`), and .env loading for manual runs.

## First real-data result (Binance, Dec 2024 to Dec 2026, run by Aadi on 2026-12-21)
Both years were falling markets. Settings compared on the older year, judged on the newer year:
| Setting | BTC newer year | ETH newer year |
| --- | --- | --- |
| Holding the coin | -48.17% | -49.22% |
| default (4h, EMA 50/200) | -1.93% | -1.30% |
| 1h candles | -5.39% | -3.57% |
| trend only | -1.95% | -1.24% |
| momentum instead of trend | -3.04% | -3.33% |
| wider stop 3.5 ATR | -2.34% | -1.66% |
| EMA 20/50 | +6.49% | -2.20% |
Reading: the agent protected money in a 48% fall, losing about 2%. It did not find a way to
profit: no setting won on both coins. 1h candles were worst on both, which confirms the 4h
choice. EMA 20/50's +6.49% on BTC is one result and not repeated on ETH, so defaults stay.
Positions are small (0.75% risk per trade), so gains and losses are both small.
Raw output: research/real_round1.json. Next: research/real_data_report2.py covers 5 years
(rising and falling markets), 5 coins, per-year results and many-coin mode.

## Next rounds (need real data)
1. Run `python run.py backtest --days 730` on real BTC/USDT and ETH/USDT candles; walk-forward
   (tune on one year, test on the next).
2. Test 4h candles: the arXiv study found 6h bars beat 1h on risk-adjusted return.
3. Turn on the Claude news analyst in paper mode and compare paused-vs-not periods.
4. Add Telegram alerts and a password-protected dashboard for a VPS.

Reproduce: `python research/round2.py`, `python research/round2b.py`.
