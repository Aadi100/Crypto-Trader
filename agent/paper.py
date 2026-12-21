"""Paper trading loop (default) and replay mode for offline demos."""
import os
import time

import pandas as pd

from .brain import Brain
from .broker import build_broker
from .data import fetch_ohlcv, history_days, synthetic_ohlcv
from .engine import Engine
from .journal import Journal
from .news import NewsService, NEUTRAL


def run_live_feed(config, max_cycles=None):
    """Polls the exchange's public candles; acts once per newly closed candle.

    Uses PaperBroker unless all three live switches are on (see config.live_trading_allowed).
    """
    journal = Journal(config["db_path"])
    broker = build_broker(config)
    brain = Brain(config)
    eng = Engine(config, broker, journal=journal, brain=brain)
    from .alerts import Alerts
    eng.alerts = Alerts(config)
    news = NewsService(config)
    import ccxt
    ex = getattr(ccxt, config["exchange"])({"enableRateLimit": True})
    journal.set("meta", {"mode": broker.mode, "started": time.time()})
    print(f"[agent] mode={broker.mode} symbol={config['symbol']} tf={config['timeframe']}")
    last_bar, cycles = None, 0
    hist_days = history_days(config["timeframe"], config["paper"]["history_bars"])
    while max_cycles is None or cycles < max_cycles:
        cycles += 1
        try:
            df = fetch_ohlcv(config["exchange"], config["symbol"], config["timeframe"],
                             days=hist_days, ex=ex)
            data = brain.prepare(df)
            ts = data.index[-1]
            if ts != last_bar:
                price = float(ex.fetch_ticker(config["symbol"])["last"])
                eng.on_bar_close(ts, data.iloc[-1], news.current())
                eng.execute_pending(pd.Timestamp.now(tz="UTC"), price)
                last_bar = ts
                print(f"[agent] {ts} {eng.last_decision.action}: {eng.last_decision.reason}")
            else:
                price = float(ex.fetch_ticker(config["symbol"])["last"])
                eng.apply_controls(pd.Timestamp.now(tz="UTC"), price)
        except Exception as e:  # keep running; log and retry
            journal.set("last_error", f"{type(e).__name__}: {e}")
            print(f"[agent] error: {e}")
            if eng is not None and getattr(eng, "alerts", None):
                eng.alerts.error(f"{type(e).__name__}: {e}")
        time.sleep(config["paper"]["poll_seconds"])


def run_replay(config, df=None, delay=0.0, bars=None):
    """Replays historical or synthetic candles as if live, writing to the dashboard DB."""
    journal = Journal(config["db_path"])
    journal.clear()
    from .broker import PaperBroker
    broker = PaperBroker(config["starting_cash"], config["fee_rate"], config["slippage"])
    brain = Brain(config)
    eng = Engine(config, broker, journal=journal, brain=brain)
    if df is None:
        from .data import resample
        df = synthetic_ohlcv()
        df = df if config["timeframe"] == "1h" else resample(df, config["timeframe"])
    data = brain.prepare(df)
    if bars:
        data = data.iloc[:bars]
    for ts, row in data.iterrows():
        eng.execute_pending(ts, float(row["open"]))
        eng.on_bar_close(ts, row, NEUTRAL)
        if delay:
            time.sleep(delay)
    return eng


def _cached_candles(cache, m, tf, hist_days, ex, max_bars):
    """Full history once per coin, then only the last few days on each poll.

    Saves re-downloading ~500 days of candles for every coin every 30 seconds.
    """
    old = cache.get(m.key)
    if old is None or old.empty:
        df = fetch_ohlcv(m.exchange, m.symbol, tf, days=hist_days, ex=ex)
    else:
        recent = fetch_ohlcv(m.exchange, m.symbol, tf, days=3, ex=ex)
        df = pd.concat([old, recent])
        df = df[~df.index.duplicated(keep="last")].sort_index()
    df = df.iloc[-max_bars:]
    cache[m.key] = df
    return df


def run_portfolio_feed(config, max_cycles=None, exchanges=None, stop_event=None, journal=None,
                       on_engine=None):
    """Multi-coin paper trading across one or more exchanges (public data only).

    Every `universe.refresh_hours` it re-discovers coins; each poll it fetches recent candles
    for each coin and acts once per newly closed candle.
    """
    from .exchanges import make_exchange, fetch_tickers_safe
    from .fx import Converter
    from .portfolio import PortfolioEngine
    from .universe import build_universe
    journal = journal or Journal(config["db_path"])
    exs = exchanges or {n: make_exchange(n) for n in config["exchanges"]}
    conv = Converter(config["account_currency"], manual_rates=config.get("fx_rates"))
    news = NewsService(config, journal=journal)
    eng, last_uni, last_bar, cache = None, 0.0, {}, {}
    tf = config["timeframe"]
    hist_days = history_days(config["timeframe"], config["paper"]["history_bars"])
    cycles = 0
    stopped = (lambda: stop_event.is_set()) if stop_event is not None else (lambda: False)
    while (max_cycles is None or cycles < max_cycles) and not stopped():
        cycles += 1
        try:
            if eng is None or time.time() - last_uni > config["universe"]["refresh_hours"] * 3600:
                markets = build_universe(exs, config, conv)
                held = eng.broker.positions if eng else {}
                if eng is None:
                    eng = PortfolioEngine(config, markets, journal=journal, converter=conv)
                    from .alerts import Alerts
                    eng.alerts = Alerts(config)
                else:  # keep coins we still hold even if they dropped out of the list
                    keep = [m for k, m in eng.markets.items() if k in held and k not in {x.key for x in markets}]
                    eng.markets = {m.key: m for m in markets + keep}
                    eng.rank = {m.key: i for i, m in enumerate(markets + keep)}
                last_uni = time.time()
                journal.set("universe", [m.key for m in eng.markets.values()])
                print(f"[agent] trading universe: {', '.join(eng.markets)}")
                if on_engine:
                    on_engine(eng)
            rows, fills = {}, {}
            for key, m in eng.markets.items():
                df = _cached_candles(cache, m, tf, hist_days, exs[m.exchange],
                                     config["paper"]["history_bars"])
                data = eng.brain.prepare(df)
                eng.returns[key] = data["close"].pct_change()
                ts = data.index[-1]
                if last_bar.get(key) != ts:
                    rows[key] = data.iloc[-1].to_dict()
                    last_bar[key] = ts
            if rows:
                for name, ex in exs.items():
                    syms = [m.symbol for m in eng.markets.values() if m.exchange == name]
                    t = fetch_tickers_safe(ex, syms)
                    for key, m in eng.markets.items():
                        if m.exchange == name and m.symbol in t and t[m.symbol].get("last"):
                            fills[key] = float(t[m.symbol]["last"])
                now = pd.Timestamp.now(tz="UTC")
                wl = eng.watchlist or set()
                news.coins = sorted({m.base for k, m in eng.markets.items() if k in wl or k in eng.broker.positions}
                                    or {m.base for m in list(eng.markets.values())[:8]})
                view = news.current()
                eng.coin_news = news.coin_views
                eng.step(now, rows, view)
                for key, px in fills.items():          # act on this close right away
                    eng._execute_pending(now, key, px)
                print(f"[agent] {now:%Y-%m-%d %H:%M} equity {eng.equity():.2f} "
                      f"positions {list(eng.broker.positions)}")
            else:
                eng.apply_controls(pd.Timestamp.now(tz="UTC"))
        except Exception as e:
            journal.set("last_error", f"{type(e).__name__}: {e}")
            print(f"[agent] error: {e}")
            if eng is not None and getattr(eng, "alerts", None):
                eng.alerts.error(f"{type(e).__name__}: {e}")
        journal.set("heartbeat", time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()))
        if stop_event is not None:
            stop_event.wait(config["paper"]["poll_seconds"])
        else:
            time.sleep(config["paper"]["poll_seconds"])
    return eng


def run_portfolio_replay(config, seed=7, bars=None):
    from .data import synthetic_universe
    from .portfolio import run_portfolio_backtest
    from .universe import Market
    journal = Journal(config["db_path"])
    journal.clear()
    from .data import resample
    data, rates = synthetic_universe(n=bars or 8760, seed=seed)
    if config["timeframe"] != "1h":
        data = {k: resample(v, config["timeframe"]) for k, v in data.items()}
        rates = {k: v.resample(config["timeframe"]).last() for k, v in rates.items()}
    markets = [Market("demo", s, *s.split("/")) for s in data]
    md = {m.key: data[m.symbol] for m in markets}
    return run_portfolio_backtest(md, markets, config, rate_series=rates, journal=journal)
