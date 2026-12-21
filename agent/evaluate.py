"""Robustness check: run the same config on many data sets and judge on the median.

Train seeds are used while tuning; test seeds are only looked at to accept or reject a change,
which guards against fitting the strategy to one lucky price history.
"""
import statistics as st

from .backtest import run_backtest
from .data import synthetic_ohlcv

TRAIN_SEEDS = list(range(1, 11))
TEST_SEEDS = list(range(101, 111))


def evaluate(config, seeds, bars=8760, datasets=None):
    rows = []
    for s in seeds:
        df = datasets[s] if datasets else synthetic_ohlcv(n=bars, seed=s)
        m = run_backtest(df, config)["metrics"]
        rows.append(m)
    ret = [m["total_return_pct"] for m in rows]
    dd = [m["max_drawdown_pct"] for m in rows]
    sh = [m["sharpe"] for m in rows]
    return {
        "median_return_pct": round(st.median(ret), 2),
        "mean_return_pct": round(st.mean(ret), 2),
        "worst_return_pct": round(min(ret), 2),
        "median_max_dd_pct": round(st.median(dd), 2),
        "worst_max_dd_pct": round(max(dd), 2),
        "median_sharpe": round(st.median(sh), 2),
        "profitable_share": round(sum(r > 0 for r in ret) / len(ret), 2),
        "median_round_trips": st.median(m["round_trips"] for m in rows),
        "median_fees": round(st.median(m["fees_paid"] for m in rows), 2),
        "median_buy_hold_pct": round(st.median(m["buy_and_hold_pct"] for m in rows), 2),
    }
