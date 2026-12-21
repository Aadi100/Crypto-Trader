"""Technical indicators. Every value at row i uses only rows <= i (no look-ahead)."""
import numpy as np
import pandas as pd


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False, min_periods=n).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss != 0, 100.0)


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    prev_close = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"],
                    (df["high"] - prev_close).abs(),
                    (df["low"] - prev_close).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()


def bollinger(close: pd.Series, n: int = 20, k: float = 2.0):
    mid = sma(close, n)
    sd = close.rolling(n, min_periods=n).std(ddof=0)
    return mid - k * sd, mid, mid + k * sd


def efficiency_ratio(close: pd.Series, n: int = 30) -> pd.Series:
    """Kaufman efficiency ratio: 1 = straight line, 0 = pure noise."""
    direction = (close - close.shift(n)).abs()
    volatility = close.diff().abs().rolling(n, min_periods=n).sum()
    return direction / volatility.replace(0, np.nan)


def realized_vol(close: pd.Series, n: int = 24) -> pd.Series:
    return np.log(close).diff().rolling(n, min_periods=n).std()


def rolling_percentile(s: pd.Series, lookback: int) -> pd.Series:
    """Share of the last `lookback` values that are <= the current value."""
    min_p = max(20, lookback // 10)
    return s.rolling(lookback, min_periods=min_p).apply(
        lambda w: (w <= w[-1]).mean(), raw=True)
