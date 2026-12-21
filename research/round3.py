"""Round 3: why does the many-coin version lose more than BTC alone, and what fixes it?
Each variant runs on 10 TRAIN demo markets (12 coins, 1 year of 1h candles). The best one is
then checked once on 10 unseen TEST markets. Usage: python research/round3.py [train|test NAME]"""
import json, os, statistics as st, sys
from multiprocessing import Pool
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.config import load_config
from agent.data import synthetic_universe, resample
from agent.evaluate import TEST_SEEDS, TRAIN_SEEDS
from agent.portfolio import run_portfolio_backtest
from agent.universe import Market


def cfg_for(changes):
    c = load_config(None)
    for path, v in changes.items():
        node = c
        ks = path.split("__")
        for k in ks[:-1]:
            node = node[k]
        node[ks[-1]] = v
    return c


VARIANTS = {
    "v3 baseline": {},
    "market filter (BTC > EMA200)": {"portfolio__market_filter": True},
    "market filter EMA 500": {"portfolio__market_filter": True, "portfolio__market_filter_ema": 500},
    "trend only (no dip buying)": {"portfolio__strategies": ["trend"]},
    "max 3 coins": {"portfolio__max_positions": 3},
    "filter + trend only": {"portfolio__market_filter": True, "portfolio__strategies": ["trend"]},
    "filter + max 3 coins": {"portfolio__market_filter": True, "portfolio__max_positions": 3},
    "filter + cooldown 24": {"portfolio__market_filter": True, "entry__cooldown_bars": 24},
    "4h candles": {"timeframe": "4h", "regime__vol_lookback": 540, "portfolio__corr_window": 180},
    "4h + filter": {"timeframe": "4h", "regime__vol_lookback": 540, "portfolio__corr_window": 180,
                    "portfolio__market_filter": True},
    "4h + trend only": {"timeframe": "4h", "regime__vol_lookback": 540, "portfolio__corr_window": 180,
                        "portfolio__strategies": ["trend"]},
    "4h + filter EMA 500": {"timeframe": "4h", "regime__vol_lookback": 540, "portfolio__corr_window": 180,
                            "portfolio__market_filter": True, "portfolio__market_filter_ema": 500},
    "4h + max 3 coins": {"timeframe": "4h", "regime__vol_lookback": 540, "portfolio__corr_window": 180,
                         "portfolio__max_positions": 3},
}
BASE4 = {}  # v4 defaults already use 4h + market filter
R4 = {
    "v4 baseline": {},
    "drawdown scaling": {"risk__dd_scaling": True},
    "vol target 60%": {"risk__vol_target": 0.6},
    "vol target 90%": {"risk__vol_target": 0.9},
    "drawdown + vol 90%": {"risk__dd_scaling": True, "risk__vol_target": 0.9},
    "risk 0.75% per trade": {"risk__risk_per_trade": 0.0075},
    "risk 1.5% per trade": {"risk__risk_per_trade": 0.015},
}
VARIANTS.update(R4)
R7 = {"v6.2 baseline": {}, "daily scan top 5": {"scan__enabled": True},
      "daily scan top 3": {"scan__enabled": True, "scan__top_k": 3},
      "daily scan, 60-day edge": {"scan__enabled": True, "scan__edge_days": 60},
      "daily scan, edge only": {"scan__enabled": True, "scan__min_trend": -99}}
VARIANTS.update(R7)
ROUND3B = ["4h candles", "4h + trend only", "4h + filter EMA 500", "4h + max 3 coins"]


def one(args):
    name, seed = args
    c = cfg_for(VARIANTS[name])
    data, rates = synthetic_universe(n=8760, seed=seed)
    if c["timeframe"] == "4h" and name not in R4:
        pass
    if c["timeframe"] == "4h":
        data = {k: resample(v, "4h") for k, v in data.items()}
        rates = {k: v.resample("4h").last() for k, v in rates.items()}
    mk = [Market("demo", s, *s.split("/")) for s in data]
    m = run_portfolio_backtest({x.key: data[x.symbol] for x in mk}, mk, c, rate_series=rates)["metrics"]
    return name, m


def summarize(rows):
    f = lambda k: round(st.median(r[k] for r in rows), 2)
    return {"median_return_pct": f("total_return_pct"),
            "worst_return_pct": min(r["total_return_pct"] for r in rows),
            "median_max_dd_pct": f("max_drawdown_pct"),
            "profitable": f"{sum(r['total_return_pct'] > 0 for r in rows)} of {len(rows)}",
            "median_round_trips": f("round_trips"), "median_fees": f("fees_paid"),
            "median_hold_all_pct": f("equal_weight_buy_hold_pct")}


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "train"
    names = (list(VARIANTS) if mode == "train" else ROUND3B if mode == "train4h" else list(R4) if mode == "train4" else ["daily scan, edge only"] if mode == "train7b" else list(R7) if mode == "train7"
             else [sys.argv[3] if len(sys.argv) > 3 else "v3 baseline", sys.argv[2]])
    seeds = TEST_SEEDS if mode == "test" else TRAIN_SEEDS
    with Pool(min(8, os.cpu_count() or 2)) as pool:
        res = pool.map(one, [(n, s) for n in names for s in seeds])
    out = {n: summarize([m for k, m in res if k == n]) for n in names}
    for n, v in out.items():
        print(f"{n:<34} {json.dumps(v)}")
    json.dump(out, open(f"research/round3_{mode}.json", "w"), indent=2)
