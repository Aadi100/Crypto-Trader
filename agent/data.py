"""Market data: exchange candles via ccxt (public, no key), CSV cache, or synthetic data."""
import os
import time

import numpy as np
import pandas as pd

COLS = ["open", "high", "low", "close", "volume"]


def to_frame(rows):
    df = pd.DataFrame(rows, columns=["ts"] + COLS)
    df["ts"] = pd.to_datetime(df["ts"], unit="ms", utc=True)
    return df.drop_duplicates("ts").set_index("ts").sort_index().astype(float)


def fetch_ohlcv(exchange="binance", symbol="BTC/USDT", timeframe="1h", days=365, ex=None):
    """Download candles with pagination from the exchange's public API."""
    import ccxt
    ex = ex or getattr(ccxt, exchange)({"enableRateLimit": True})
    tf_ms = ex.parse_timeframe(timeframe) * 1000
    since = ex.milliseconds() - days * 86_400_000
    rows = []
    while since < ex.milliseconds() - tf_ms:
        batch = ex.fetch_ohlcv(symbol, timeframe, since=since, limit=1000)
        if not batch:
            break
        rows += batch
        since = batch[-1][0] + tf_ms
        time.sleep(ex.rateLimit / 1000)
    df = to_frame(rows)
    # drop the still-forming last candle
    now = pd.Timestamp.now(tz="UTC")
    return df[df.index + pd.Timedelta(milliseconds=tf_ms) <= now]


def history_days(timeframe, bars):
    """Days of history needed for `bars` candles of this timeframe."""
    unit = {"m": 1 / 1440, "h": 1 / 24, "d": 1.0}[timeframe[-1]]
    return max(10, int(int(timeframe[:-1]) * unit * bars) + 2)


def load_or_fetch(path, **kw):
    if os.path.exists(path):
        return pd.read_csv(path, index_col="ts", parse_dates=["ts"])
    df = fetch_ohlcv(**kw)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    df.to_csv(path)
    return df


def synthetic_ohlcv(n=8760, seed=7, start_price=40000.0, start="2025-01-01"):
    """Regime-switching random walk: uptrends, downtrends, ranges and rare crashes.

    Used for tests and for demos when the exchange cannot be reached. It is NOT real market
    data, so results on it say nothing about real profits.
    """
    rng = np.random.default_rng(seed)
    regimes = [("up", 0.00025, 0.006), ("down", -0.00025, 0.007),
               ("range", 0.0, 0.005), ("calm", 0.00005, 0.003)]
    rets, i = [], 0
    level = np.log(start_price)
    anchor = level
    while i < n:
        name, mu, sig = regimes[rng.integers(len(regimes))]
        length = int(rng.integers(150, 700))
        if name == "range":
            anchor = level
        for _ in range(min(length, n - i)):
            r = mu + sig * rng.standard_t(4) / np.sqrt(2)
            if name == "range":
                r += -0.02 * (level - anchor)
            if rng.random() < 0.0008:
                r -= abs(rng.normal(0.06, 0.02))  # crash candle
            level += r
            rets.append(r)
            i += 1
    close = start_price * np.exp(np.cumsum(rets))
    open_ = np.concatenate([[start_price], close[:-1]])
    wiggle = np.abs(rng.normal(0, 0.003, n))
    high = np.maximum(open_, close) * (1 + wiggle)
    low = np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.003, n)))
    vol = rng.lognormal(3, 0.5, n)
    idx = pd.date_range(start, periods=n, freq="h", tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close,
                         "volume": vol}, index=idx).rename_axis("ts")


def synthetic_universe(n=8760, seed=7):
    """A made-up market of 12 coins that move partly together (a shared market factor plus
    their own noise), including pairs quoted in BTC and EUR. For tests and demos only."""
    rng = np.random.default_rng(seed + 1000)
    btc = synthetic_ohlcv(n=n, seed=seed, start_price=40000.0)
    mret = np.log(btc["close"]).diff().fillna(0).to_numpy()
    idx = btc.index
    specs = [("ETH/USDT", 2500, 1.1), ("SOL/USDT", 120, 1.5), ("XRP/USDT", 0.6, 1.2),
             ("ADA/USDT", 0.5, 1.3), ("DOGE/USDT", 0.12, 1.6), ("LINK/USDT", 14, 1.3),
             ("AVAX/USDT", 30, 1.5), ("LTC/USDT", 80, 1.0), ("DOT/USDT", 6, 1.3),
             ("XLM/BTC", 0.000003, 0.4), ("TRX/EUR", 0.11, 0.8)]
    eur = 1.08 * np.exp(np.cumsum(rng.normal(0, 0.0004, n)))  # USDT per EUR
    out = {"BTC/USDT": btc}
    for sym, p0, beta in specs:
        sub = synthetic_ohlcv(n=n, seed=int(rng.integers(1, 10**6)), start_price=1.0)
        own = np.log(sub["close"]).diff().fillna(0).to_numpy()
        r = beta * mret + 0.8 * own
        if sym.endswith("/BTC"):
            r = r - mret            # priced in BTC
        if sym.endswith("/EUR"):
            r = r - np.log(eur / np.roll(eur, 1)) * (np.arange(n) > 0)
        close = p0 * np.exp(np.cumsum(r))
        open_ = np.concatenate([[p0], close[:-1]])
        w = np.abs(rng.normal(0, 0.004, n))
        out[sym] = pd.DataFrame({"open": open_, "close": close,
                                 "high": np.maximum(open_, close) * (1 + w),
                                 "low": np.minimum(open_, close) * (1 - np.abs(rng.normal(0, 0.004, n))),
                                 "volume": rng.lognormal(3, 0.5, n)}, index=idx).rename_axis("ts")
    rates = {"EUR/USDT": pd.Series(eur, index=idx)}
    return out, rates


def resample(df, rule="4h"):
    """Turn 1h candles into 4h (or other) candles."""
    o = df.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"})
    return o.dropna()
