"""Backtest: replays candles through the same Engine with the paper broker."""
import math

import numpy as np
import pandas as pd

from .brain import Brain
from .broker import PaperBroker
from .engine import Engine
from .news import NEUTRAL

BARS_PER_YEAR = {"1h": 24 * 365, "4h": 6 * 365, "1d": 365, "15m": 4 * 24 * 365}


def run_backtest(df, config, news_at=None, journal=None):
    """news_at: optional function(ts) -> NewsView, for scenario tests."""
    brain = Brain(config)
    data = brain.prepare(df)
    broker = PaperBroker(config["starting_cash"], config["fee_rate"], config["slippage"])
    eng = Engine(config, broker, journal=journal, brain=brain)
    for ts, row in data.iterrows():
        eng.execute_pending(ts, float(row["open"]))
        eng.on_bar_close(ts, row, news_at(ts) if news_at else NEUTRAL)
    if eng.position:  # mark to market at the end
        eng._sell(data.index[-1], float(data["close"].iloc[-1]), eng.position.strategy,
                  "backtest end: close position")
    return {"metrics": metrics(eng, data, config), "trades": eng.trades,
            "blocked": eng.blocked, "curve": eng.curve}


def metrics(eng, data, config):
    eq = pd.Series([v for _, v in eng.curve], dtype=float)
    start = config["starting_cash"]
    end = eng.broker.cash
    rets = eq.pct_change().dropna()
    bpy = BARS_PER_YEAR.get(config["timeframe"], 24 * 365)
    sharpe = float(rets.mean() / rets.std() * math.sqrt(bpy)) if rets.std() > 0 else 0.0
    dd = float((1 - eq / eq.cummax()).max()) if len(eq) else 0.0
    sells = [t for t in eng.trades if t["side"] == "sell"]
    wins = [t["pnl"] for t in sells if t["pnl"] > 0]
    losses = [-t["pnl"] for t in sells if t["pnl"] <= 0]
    years = len(data) / bpy
    total = end / start - 1
    bh = float(data["close"].iloc[-1] / data["close"].iloc[0] - 1)
    bh_dd = float((1 - data["close"] / data["close"].cummax()).max())
    by_strat = {}
    for t in sells:
        s = by_strat.setdefault(t["strategy"], {"trades": 0, "pnl": 0.0})
        s["trades"] += 1
        s["pnl"] += float(t["pnl"])
    return {
        "bars": len(data), "start": str(data.index[0])[:10], "end": str(data.index[-1])[:10],
        "final_equity": round(end, 2),
        "total_return_pct": round(100 * total, 2),
        "annual_return_pct": round(100 * ((1 + total) ** (1 / years) - 1), 2) if years > 0 and total > -1 else None,
        "buy_and_hold_pct": round(100 * bh, 2),
        "buy_and_hold_max_dd_pct": round(100 * bh_dd, 2),
        "max_drawdown_pct": round(100 * dd, 2),
        "sharpe": round(sharpe, 2),
        "round_trips": len(sells),
        "win_rate_pct": round(100 * len(wins) / len(sells), 1) if sells else 0.0,
        "profit_factor": round(sum(wins) / sum(losses), 2) if losses and sum(losses) > 0 else None,
        "fees_paid": round(sum(t["fee"] for t in eng.trades), 2),
        "exposure_pct": round(100 * float(np.mean([1 if p else 0 for p in _exposure(eng, data)])), 1),
        "blocked_orders": len(eng.blocked),
        "by_strategy": {k: {"trades": v["trades"], "pnl": round(v["pnl"], 2)} for k, v in by_strat.items()},
    }


def _exposure(eng, data):
    """Rough exposure: bars between each buy and the next sell."""
    held = pd.Series(0, index=range(len(data)))
    pos = {str(ts): i for i, ts in enumerate(data.index)}
    open_i = None
    for t in eng.trades:
        i = pos.get(t["ts"])
        if i is None:
            continue
        if t["side"] == "buy":
            open_i = i
        elif open_i is not None:
            held.iloc[open_i:i + 1] = 1
            open_i = None
    return held.tolist()


def format_report(m):
    lines = [
        f"Period {m['start']} to {m['end']} ({m['bars']} bars)",
        f"Final equity      {m['final_equity']}",
        f"Total return      {m['total_return_pct']}%   (buy and hold {m['buy_and_hold_pct']}%)",
        f"Max drawdown      {m['max_drawdown_pct']}%   (buy and hold {m['buy_and_hold_max_dd_pct']}%)",
        f"Sharpe            {m['sharpe']}",
        f"Round trips       {m['round_trips']}   win rate {m['win_rate_pct']}%   profit factor {m['profit_factor']}",
        f"Fees paid         {m['fees_paid']}   time in market {m['exposure_pct']}%",
        f"Blocked orders    {m['blocked_orders']}",
        f"By strategy       {m['by_strategy']}",
    ]
    return "\n".join(lines)
