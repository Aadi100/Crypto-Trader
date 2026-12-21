# Crypto trading agent (paper trading by default)

An agent that trades one crypto pair on its own: it reads candles from the exchange's public API,
picks a strategy for the current market (trend or range), can be made more careful by an AI news
analyst, and places orders only inside hard risk limits. Every trade is logged with its reason and
a web dashboard has a kill switch.

**It trades simulated money until you turn on live trading yourself.** No strategy guarantees
profit; on test data this version still loses a little in most years (see RESEARCH_LOG.md).

## 1. Install (laptop, PC or Linux server; Python 3.10+)

```
cd crypto-agent
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install pandas numpy ccxt      # add: pip install anthropic  (only for the Claude news analyst)
```

The agent needs a computer or server to run. You can watch the dashboard from your phone's browser.

## 2. Test it

```
python -m unittest -v tests.test_agent tests.test_portfolio   # 38 tests
python run.py backtest --synthetic            # offline demo data
python run.py backtest --days 730             # real BTC/USDT candles from the exchange (public data, no key)
python research/real_data_report.py           # real-data walk-forward test; paste its output into the chat
python research/real_data_report2.py          # 5 years, 5 coins, per-year results; paste its output into the chat
```

Copy `config.example.json` to `config.json` to change the pair, timeframe, fees or limits.
Set `fee_rate` to your exchange's real fee before trusting any result.

## 3. Paper trade on live prices

```
python run.py paper           # terminal 1: acts once per closed 4h candle, simulated money
python run.py dashboard       # terminal 2: open http://127.0.0.1:8765
```

The dashboard shows account value, profit and loss, open positions, every trade with its reason,
orders the risk guard refused, and the latest news reading. It follows your phone's light or dark
setting. Buttons at the bottom: **Kill switch** (stop all new trades), **Close all** (sell positions),
**Resume**; each asks you to confirm.
You can also create a file named `STOP` in this folder to halt the agent.
For a quick look without waiting for live candles: `python run.py replay --synthetic`, then open the dashboard.

## 4. AI news analyst (optional)

Default is a free keyword analyst. To use Claude, set `"news": {"provider": "claude"}` in
config.json and sign in with `ant auth login` (or set `ANTHROPIC_API_KEY`). The analyst can only
pause buys on high-risk news or halve size on confident bearish news; it never places trades.
Check `python run.py news` to see one reading. The RSS feed list in config is an example; check
that each feed loads for you.

## 4b. Phone alerts (optional)

Make a Telegram bot with @BotFather, send it one message, then set two environment variables
before starting the agent:

```
export TELEGRAM_BOT_TOKEN=...      # from BotFather
export TELEGRAM_CHAT_ID=...        # see agent/alerts.py for how to find it
```

You then get a message for every buy and sell (with its reason), every change of status such as
the daily loss pause or the drawdown stop, and every error. Leave them unset to turn alerts off.

## 4c. Run it day and night on a small server

On an Ubuntu server (a $5 to $10 a month VPS is enough):

```
bash deploy/setup_ubuntu.sh            # installs, copies .env and config.json, adds two services
nano .env                              # set DASHBOARD_PASSWORD (and Telegram if you want alerts)
.venv/bin/python run.py check          # shows mode, limits, alerts, and whether the exchange answers
sudo systemctl enable --now crypto-agent crypto-dashboard
```

Both services restart by themselves after a crash or reboot. The dashboard listens only inside the
server. To open it from your phone, use Tailscale (free; install it on the server and your phone,
then open http://<server's Tailscale name>:8765 after setting `"host": "0.0.0.0"` in config.json),
or an SSH tunnel from a computer: `ssh -L 8765:127.0.0.1:8765 you@server`. Don't open port 8765 to
the whole internet.

## 5. Many coins, any quote currency, any exchange

```
python run.py exchanges                 # 76 exchanges from the ccxt library with spot prices and candles
python run.py universe                  # coins on your exchanges that pass the filters right now
python run.py portfolio-backtest --days 365
python run.py portfolio-paper           # multi-coin paper trading; then run the dashboard
```

In config.json:
- `"exchanges": ["binance", "kraken"]`: any names from `run.py exchanges`. If a coin trades on
  two of them, the busier market is used.
- `"universe"`: which quote currencies to trade against (`"*"` for all), minimum 24h volume,
  maximum bid/ask spread, how many coins (`top_n`), and a `deny` list. Leveraged tokens and
  stablecoin-to-stablecoin pairs are always skipped.
- `"account_currency"`: cash and limits are kept in this (default USDT). Pairs quoted in BTC,
  ETH, EUR and so on are converted with live exchange prices.
- `"fx_rates"`: optional extra display currencies the exchange doesn't list, for example
  `{"PKR": <rupees per 1 USDT>}`. Put in today's rate yourself.
- `"portfolio"`: at most 5 positions, at most 60% of equity in coins, 15% per altcoin, 25% for
  BTC or ETH, and no new coin that moves almost in step with one already held (correlation above 0.85).
  `market_filter` (on): no new buys while BTC is below its 500-candle average.

Multi-coin mode is paper only in this version. Exchanges ccxt doesn't cover can be added with
`agent.exchanges.register_exchange()`. Decentralized exchanges need a wallet and on-chain
signing and are not wired in.

### Daily coin scan
On by default since v6.4 (set `"scan": {"enabled": false}` to turn it off). Once a day the
agent ranks every coin by its trend and by how its trend rule has done on that coin over the
last 90 days, and buys only the best 3 where both are positive. The dashboard shows today's watchlist. It picks coins with a good
recent record; it cannot know which trades will profit. On 10 real coins over 5 years it was
the only setting that stayed positive (+6.4%, while holding them lost 56.5%).

## 6. Risk limits (config.json -> "risk")

| Limit | Default |
| --- | --- |
| Risk per trade (loss if the stop is hit) | 1.5% of equity |
| Largest position | 25% of equity |
| Daily loss before buys stop | 3% |
| Drawdown before full stop (needs Resume) | 15% |
| Trades per day | 6 |
| Allowed pairs | BTC/USDT, ETH/USDT |
| Shrink size after losses (`dd_scaling`) | off |
| Volatility targeting (`vol_target`) | off |

## 7. Live trading (off; read all of this first)

Live trading needs all three: `"live": {"enabled": true}` in config.json, the environment variable
`CONFIRM_LIVE=YES_I_ACCEPT_THE_RISK`, and your own key in `EXCHANGE_API_KEY` / `EXCHANGE_API_SECRET`.
Before doing that:
- Paper trade for several weeks and compare with the backtest.
- Create an API key with **trading only, withdrawals OFF, restricted to your server's IP**.
- Use a sub-account holding only money you can afford to lose.
- Check that your exchange is licensed or applying with Pakistan's regulator (PVARA), and how
  profits are taxed. The live broker has not been tested against a real exchange.

## Layout

```
agent/config.py      defaults and the three-switch live lock
agent/data.py        exchange candles (ccxt), CSV cache, synthetic data
agent/indicators.py  EMA, RSI, ATR, Bollinger, efficiency ratio
agent/strategies/    trend, meanrev, momentum (plug in more here)
agent/regime.py      trending / ranging / mixed + volatility brake
agent/news.py        mock and Claude analysts, RSS + Fear & Greed feeds
agent/brain.py       picks the strategy; news can only add caution
agent/risk.py        hard limits
agent/broker.py      paper broker (default) and locked live broker
agent/engine.py      one engine for backtest, paper and live
agent/backtest.py    metrics; agent/evaluate.py many-data-set check
agent/exchanges.py   any ccxt exchange + plug-in slot, fees, minimums, precision
agent/universe.py    coin discovery and volume/spread filters
agent/fx.py          currency conversion
agent/portfolio.py   multi-coin engine, portfolio limits, correlation check
agent/alerts.py      Telegram alerts
agent/tuner.py       walk-forward self-tuning (tested; off, it did worse)
deploy/              Ubuntu setup script, systemd services, .env template
agent/dashboard.py   web page + kill switch (standard library only)
research/            improvement rounds and their results
```
