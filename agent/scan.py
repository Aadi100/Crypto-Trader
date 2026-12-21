"""Daily coin scan: once a day, rank every coin by its trend and by how the trend strategy has
recently done on it, and allow new buys only on the best few.

Two scores per coin, both using only candles up to now (no look-ahead):
- trend score: return over `trend_days`, divided by its volatility, and only if the price is
  above its slow average. Positive means a steady rise.
- recent edge: what holding the coin only while the trend rule was "on" would have returned
  over the last `edge_days`, minus fees for each switch. `edge_days` can be a list such as
  [90, 180, 365]: the windows are then averaged (each scaled to 180 days), so no single
  window length decides. Positive means the rule has been
  working on this coin lately.

A coin makes today's watchlist when both scores are above zero; the best `top_k` by recent
edge are kept. This cannot know future profits: it bets that what has worked lately keeps
working for a while, which past markets do not guarantee.
"""
import math

import numpy as np
import pandas as pd

from .backtest import BARS_PER_YEAR


def prepare(df, cfg):
    s = cfg.get("scan", {})
    bpd = BARS_PER_YEAR.get(cfg["timeframe"], 6 * 365) / 365
    t = cfg["strategies"]["trend"]
    close = df["close"]
    fast = close.ewm(span=t["fast"], adjust=False, min_periods=t["fast"]).mean()
    slow = close.ewm(span=t["slow"], adjust=False, min_periods=t["slow"]).mean()
    on = ((fast > slow) & (close > fast)).astype(float)
    held = on.shift(1).fillna(0)                      # position decided at the previous close
    ret = close.pct_change().fillna(0)
    fee = cfg["fee_rate"] + cfg["slippage"]
    strat = held * ret - held.diff().abs().fillna(0) * fee
    days = s.get("edge_days", 180)
    windows = days if isinstance(days, (list, tuple)) else [days]
    parts = []
    for d in windows:                     # several windows: average, each scaled to 180 days
        n = max(2, int(d * bpd))
        parts.append(strat.rolling(n, min_periods=n // 2).sum() * (180 / d if len(windows) > 1 else 1))
    df["scan_edge"] = sum(parts) / len(parts)
    n_tr = max(2, int(s.get("trend_days", 30) * bpd))
    mom = close / close.shift(n_tr) - 1
    vol = ret.rolling(n_tr, min_periods=n_tr // 2).std() * math.sqrt(n_tr)
    df["scan_trend"] = (mom / vol.replace(0, np.nan)).where(close > slow, -1.0)
    return df


def pick(rows: dict, cfg):
    """rows: key -> current candle with scan columns. Returns (allowed keys, table for display)."""
    s = cfg.get("scan", {})
    table = []
    for k, r in rows.items():
        e, tr = r.get("scan_edge", float("nan")), r.get("scan_trend", float("nan"))
        if e != e or tr != tr:
            continue
        table.append({"coin": k, "edge_pct": round(100 * e, 2), "trend": round(tr, 2),
                      "ok": e > s.get("min_edge", 0.0) and tr > s.get("min_trend", 0.0)})
    table.sort(key=lambda x: x["edge_pct"], reverse=True)
    allowed = [x["coin"] for x in table if x["ok"]][: s.get("top_k", 5)]
    for x in table:
        x["picked"] = x["coin"] in allowed
    return set(allowed), table
