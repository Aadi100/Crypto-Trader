"""Multi-coin portfolio on 10 unseen demo markets (12 coins each, one year of 1h candles)."""
import json, os, statistics as st, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.config import load_config
from agent.data import synthetic_universe
from agent.evaluate import TEST_SEEDS
from agent.portfolio import run_portfolio_backtest
from agent.universe import Market

if __name__ == "__main__":
    cfg = load_config(None)
    rows = []
    for s in TEST_SEEDS:
        data, rates = synthetic_universe(n=8760, seed=s)
        mk = [Market("demo", x, *x.split("/")) for x in data]
        rows.append(run_portfolio_backtest({m.key: data[m.symbol] for m in mk}, mk, cfg, rate_series=rates)["metrics"])
    f = lambda k: round(st.median(r[k] for r in rows), 2)
    out = {"median_return_pct": f("total_return_pct"), "worst_return_pct": min(r["total_return_pct"] for r in rows),
           "median_max_dd_pct": f("max_drawdown_pct"), "worst_max_dd_pct": max(r["max_drawdown_pct"] for r in rows),
           "profitable": sum(r["total_return_pct"] > 0 for r in rows), "median_round_trips": f("round_trips"),
           "median_fees": f("fees_paid"), "median_equal_weight_buy_hold_pct": f("equal_weight_buy_hold_pct"),
           "median_blocked": f("blocked_orders")}
    print(json.dumps(out, indent=1))
    json.dump(out, open("research/multicoin_test.json", "w"), indent=2)
