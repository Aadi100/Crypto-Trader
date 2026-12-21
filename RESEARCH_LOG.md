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

## Second real-data result: 5 years, 5 coins (Binance, Dec 2021 to Dec 2026)
Holding each coin for the whole 5 years: BTC -6.9%, ETH -62.7%, SOL -67.8%, XRP -19.5%,
BNB -16.3%; holding all 5 equally -34.9%. 2022 fell 52 to 94%; 2023 and 2024 rose strongly.

Whole 5 years (return / largest drop / round trips):
| Setting | BTC | ETH | SOL | XRP | BNB | All 5 together |
| --- | --- | --- | --- | --- | --- | --- |
| default EMA 50/200 | +6.4% | +1.4% | -1.2% | +0.6% | +0.6% | +4.3% / 6.3% / 85 |
| EMA 20/50 | +20.5% | -6.8% | +9.3% | +7.1% | -2.6% | +18.1% / 9.4% / 124 |
| EMA 30/100 | +17.4% | -0.5% | -2.8% | -5.6% | -3.2% | |
| trend only | +3.6% | +2.1% | -3.1% | -1.5% | -1.5% | |
| risk 1.5% | +4.5% | -0.2% | -1.8% | -0.5% | +0.5% | |
| daily candles | +0.1% | +1.6% | -1.0% | +10.5% | -2.3% | |

Reading: the agent never lost much (worst drop under 11% in every setting, while the coins
fell 52 to 94% in 2022), but it also kept little of the 2023 and 2024 rises: it holds cash most
of the time and positions are capped at 15 to 25%. Over 5 years the default made +4.3% in total,
less than a savings account. EMA 20/50 did best on 3 of 5 coins and on all 5 together (+18.1%),
and was also best on BTC in the first report, so it becomes the default. It was picked as the
best of 6 settings, so some of its lead may be luck.
Raw output: research/real_round2.json (summary of the pasted block).

## Round 6 (v6.2): put more money to work in rising markets
research/round6_real_report.py tests, on 10 coins over 5 years in many-coin mode: old vs new
default, bigger positions (25% per coin, 35% BTC/ETH, 90% total, 1.5% risk), trend only, a
wider stop, and no market filter. Waiting on a real-data run.

## Round 6b: daily coin scan (Aadi asked: check trends every day, trade only where it profits)
agent/scan.py ranks coins once a day by trend (30-day risk-adjusted rise, price above slow
average) and recent edge (90-day result of the trend rule on that coin, after fees); buys only
the top 5 with both positive. On 10 demo markets (mostly falling): baseline -2.58% median,
worst -8.86%; with the scan -0.24%, worst -1.02%, but only 2 round trips a year, because few
coins pass in falling markets. Edge-only (no trend check): -0.85%. Off by default; added to
research/round6_real_report.py so real data decides.

## Third real-data result: 10 coins, 5 years, many-coin mode
Holding all 10 equally: -56.5%. Whole period (return / largest drop / round trips):
| Setting | Result |
| --- | --- |
| EMA 50/200 (old default) | -9.0% / 14.3% / 171 |
| EMA 20/50 | -15.2% / 15.4% / 68, stopped for good in 2023 |
| 20/50 + bigger positions | -15.4% / 16.2% / 29, stopped in 2023 |
| 20/50 + bigger + trend only | -11.1% / 15.1% / 21, stopped in 2022 |
| 20/50 + bigger + wider stop | -15.9% / 15.9% / 28, stopped in 2023 |
| 20/50 + bigger, no market filter | -14.7% / 15.5% / 26, stopped in 2022 |
| 20/50 + daily scan | +1.5% / 6.0% / 57 |
| 20/50 + bigger + daily scan | +2.4% / 9.3% / 55 |
| **20/50 + bigger + daily scan top 3** | **+6.4% / 6.8% / 46** |
Reading: without the scan, every setting hit the 15% drawdown stop and then sat in cash (in
live use you would press Resume). EMA 20/50's +18% on 5 coins did not repeat on 10 coins, so
that earlier lead was partly luck. The daily scan was the only family that stayed positive and
far from the stop. New defaults (v6.4): daily scan on, top 3 coins, 1.5% risk per trade, up to
25% per coin, 35% BTC/ETH, 90% total. Picked as the best of 9, so it needs the next check.
Raw: research/real_round3.json.

## Round 7: check the scan's lead
research/round7_real_report.py compares settings with the scan on (EMA 50/200, 30/100, top
2 or 5, 60- or 180-day record, 0.75% risk), runs the default on two separate halves of the
coins, adds an optional auto-resume after a drawdown stop (off by default), and lists when the
drawdown stop fired.

## Fourth real-data result (round 7): 10 coins, 5 years, scan on
| Setting | 5 years | Largest drop | Trips |
| --- | --- | --- | --- |
| default v6.4 (scan top 3, 90-day record) | +6.41% | 6.84% | 46 |
| EMA 50/200 | -3.00% | 9.96% | 25 |
| EMA 30/100 | -1.23% | 10.07% | 43 |
| scan top 2 | +3.65% | 7.48% | 38 |
| scan top 5 | +2.42% | 9.28% | 55 |
| scan 60-day record | +7.14% | 13.80% | 41 |
| **scan 180-day record** | **+17.10%** | **8.04%** | 40 |
| risk 0.75% per trade | +1.85% | 4.97% | 47 |
| no scan | -15.42% | 16.18% | 29, stopped 2023-02-16 |
| default, first 5 coins only (hold -34.9%) | -1.86% | 9.12% | 38 |
| default, other 5 coins only (hold -78.2%) | +2.94% | 6.97% | 26 |
Reading: with the scan the agent never hit the 15% stop and lost at most 5 to 14% at any
point, while holding lost 35 to 78%. Profit is small and not steady: the default lost 1.9% on
one half of the coins and made 2.9% on the other. EMA 20/50 stays. The 180-day record did best
(2023 +10.0%, 2025 +9.5%) and becomes the default (v6.5), but as the best of 11 it may be luck,
so round 8 tries 90 to 365 days x top 2 to 4 on each half of the coins.
Raw: research/real_round4.json.

## Fifth real-data result (round 8): is the 180-day record real?
5-year return, top 3 coins a day (all 10 / first 5 big coins / other 5 smaller coins):
| Record length | All 10 | First 5 | Other 5 |
| --- | --- | --- | --- |
| 90 days | +6.4% | -1.9% | +2.9% |
| 120 days | +11.2% | +11.9% | -3.5% |
| 180 days | +17.1% | +23.8% | -6.1% |
| 270 days | -6.9% | -7.7% | -2.5% |
| 365 days | +23.0% | +23.1% | -1.8% |
(top 2 and top 4 coins showed the same pattern; all 45 runs: no drawdown stop, largest drop
at most 13.8%, while holding lost 35 to 78%.)
Reading: the best length jumps around (180 good, 270 bad, 365 good), so picking one is partly
luck. Almost all the profit came from the 5 big coins (BTC, ETH, SOL, XRP, BNB), mostly in 2023;
on the 5 smaller coins nearly every setting lost a little. Only 90 days with top 2 was positive
on all three groups, and that only by +0.5% to +5%. Firm conclusions: the scan protects money
very reliably; its profit is not yet reliable. Defaults unchanged. Raw: research/real_round5.json.

## Round 9: average several record lengths; big coins only
agent/scan.py now accepts a list of record lengths and averages them (each scaled to 180 days),
so no single lucky length decides. research/round9_real_report.py compares 180 days with blends
of 90+180+365 and 120+180+270+365 on all 10, first 5, other 5, and BTC+ETH only.

## Sixth real-data result (round 9): blended record lengths
5-year return, top 3 coins a day:
| Scan record | All 10 | First 5 | Other 5 | BTC+ETH |
| --- | --- | --- | --- | --- |
| 180 days | +17.1% | +23.8% | -6.1% | +7.7% |
| 90+180+365 blend | +19.6% | +17.4% | -1.4% | +4.0% |
| 120+180+270+365 blend | +15.4% | +13.9% | -4.3% | +2.2% |
Blend 90+180+365 on all 10: largest drop 8.2%, 44 round trips; by year 2023 +10.3%,
2024 -1.1%, 2025 +8.8%, 2026 +0.8%. It is the best on all 10 coins and loses least on the
smaller coins, so it is the new default (v6.7). Raw: research/real_round6.json.
Further tuning on the same 5 years would start fitting the past; the next test is paper
trading on live prices for a few weeks. v6.7 also caches candles in multi-coin paper mode
(full history once, then 3 days per poll).

## Round 10 (v7.0): web app, every exchange, account connections, news scraping
Aadi asked for every exchange, account connections, web scraping for more data and a complete,
dynamic web app.
- Exchange catalog: all 105 ccxt exchanges with their abilities; 77 supply candles for trading,
  93 can be connected to read balances, 15 are on-chain. Ones that need a wallet private key are
  listed but can't be connected (the app never stores private keys or 2FA secrets).
- Accounts: encrypted vault (Fernet; key from VAULT_PASSWORD or a local key file), read-only
  balance checks valued in the account currency. Live orders still need the three switches.
- News scraper: RSS sites, Reddit, Google News per watchlist coin, CoinGecko trending, any web
  page with a CSS selector (robots.txt checked, 2 s per site). Headlines are tagged by coin; a
  coin with a high-risk headline (hack, exploit, delisting...) in the last 24 h can't be bought.
- Web app: 8 pages, live updates, start/stop paper trading, backtest lab, settings editor.
  Page token on every change, host check, strict content policy, secrets never sent to the page.
- Not measured yet: whether the per-coin news block helps returns. Needs weeks of paper trading
  with collected headlines; headlines can't be fetched for past years.

## Next rounds (need real data)
1. Run `python run.py backtest --days 730` on real BTC/USDT and ETH/USDT candles; walk-forward
   (tune on one year, test on the next).
2. Test 4h candles: the arXiv study found 6h bars beat 1h on risk-adjusted return.
3. Turn on the Claude news analyst in paper mode and compare paused-vs-not periods.
4. Add Telegram alerts and a password-protected dashboard for a VPS.

Reproduce: `python research/round2.py`, `python research/round2b.py`.

## v7.0.1: news pause was far too easy to trigger
Aadi's first live paper day (2026-12-21) showed "news risk high, buys paused: hack, ban, fraud".
The free keyword reader matched any of those words anywhere in about 30 headlines, and as parts of
other words ("ban" in "bank"), so ordinary crypto news paused all buying. Now: whole words only;
the whole market pauses only for a severe event (withdrawals halted, insolvency, depeg,
liquidation cascade), a hack/ban/crash story about BTC, ETH, stablecoins or the biggest exchanges,
or risk stories in at least 3 headlines and 10% of all headlines. Other risk stories give
"medium" (no pause), and the per-coin news check still skips the coin named in them.

## v7.0.2: show why there is no trade; narrower per-coin news block
Aadi's first hours in the web app: no trades. The Overview now has "What the agent is waiting
for": market filter (BTC vs its 500-candle average), market news pause, coins skipped for news,
risk guard, each picked coin's latest decision, and the next candle time.
The per-coin news check had skipped BTC, ETH, XRP and SOL over a headline about bank collapse
fears; it now reacts only to hacks, exploits, delistings and severe events (withdrawals halted,
insolvency, depeg), and re-scores stored headlines with the current rules.
