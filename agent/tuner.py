"""Self-tuning: every few months the agent re-picks its strategy settings from a small, fixed
menu, using only the most recent year of candles. Hard risk limits are never part of the menu.

walk_forward() measures whether this helps: it tunes on the past, trades the next stretch it
has not seen, and strings those unseen stretches together.
"""
import copy
import itertools

from .backtest import run_backtest

GRID = {
    "strategies__trend__fast,strategies__trend__slow": [(20, 50), (30, 100), (50, 200)],
    "strategies__trend__atr_mult": [2.0, 2.5, 3.5],
    "strategies__meanrev__enabled": [True, False],
}


def apply(cfg, choice):
    c = copy.deepcopy(cfg)
    for keys, val in choice.items():
        names = keys.split(",")
        vals = val if len(names) > 1 else (val,)
        for name, v in zip(names, vals):
            node = c
            ks = name.split("__")
            for k in ks[:-1]:
                node = node.setdefault(k, {})
            node[ks[-1]] = v
    return c


def candidates(grid=GRID):
    keys = list(grid)
    for combo in itertools.product(*(grid[k] for k in keys)):
        yield dict(zip(keys, combo))


def score(m):
    """Return per unit of drawdown; a setting that barely trades can't win on luck."""
    if m["round_trips"] < 3:
        return -1e9
    return m["total_return_pct"] / max(m["max_drawdown_pct"], 2.0)


def tune(df, cfg, grid=GRID):
    best, best_s = None, None
    for ch in candidates(grid):
        s = score(run_backtest(df, apply(cfg, ch))["metrics"])
        if best_s is None or s > best_s:
            best, best_s = ch, s
    return best, best_s


def walk_forward(df, cfg, train_bars, step_bars, grid=GRID, fixed=False):
    """Returns (out-of-sample return %, max drawdown %, list of choices)."""
    eq, peak, dd, choices = 1.0, 1.0, 0.0, []
    t = train_bars
    while t < len(df):
        end = min(t + step_bars, len(df))
        if fixed:
            c, ch = cfg, None
        else:
            ch, _ = tune(df.iloc[t - train_bars:t], cfg, grid)
            c = apply(cfg, ch)
        res = run_backtest(df.iloc[max(0, t - train_bars):end], c)
        ts0 = str(df.index[t])
        seg = [v for ts, v in res["curve"] if ts >= ts0]
        for a, b in zip(seg, seg[1:]):
            eq *= b / a
            peak = max(peak, eq)
            dd = max(dd, 1 - eq / peak)
        choices.append(ch)
        t = end
    return round(100 * (eq - 1), 2), round(100 * dd, 2), choices
