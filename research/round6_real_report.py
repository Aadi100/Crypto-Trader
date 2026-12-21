"""Round 6 real-data report: many-coin mode on 10 coins over 5 years.

    python research/round6_real_report.py

Tests whether faster averages (EMA 20/50) and letting the agent put more money to work in
rising markets improve the 5-year result. Public data only, no account or key. Reuses candles
already downloaded by real_data_report2.py. Prints one block to paste back. 5 to 15 minutes.
"""
import copy
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.config import load_config
from agent.data import load_or_fetch, resample
from agent.portfolio import run_portfolio_backtest
from agent.universe import Market

PAIRS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT",
         "DOGE/USDT", "ADA/USDT", "AVAX/USDT", "LINK/USDT", "LTC/USDT"]
DAYS = int(os.environ.get("REPORT_DAYS", "1825"))
BIGGER = {"portfolio__per_coin_cap": 0.25, "portfolio__major_coin_cap": 0.35,
          "portfolio__max_total_exposure": 0.90, "risk__risk_per_trade": 0.015}
VARIANTS = {
    "EMA 50/200 (old default)": {"strategies__trend__fast": 50, "strategies__trend__slow": 200},
    "EMA 20/50 (new default)": {},
    "20/50 + bigger positions": dict(BIGGER),
    "20/50 + bigger + trend only": dict(BIGGER, strategies__meanrev__enabled=False),
    "20/50 + bigger + wider stop 4 ATR": dict(BIGGER, strategies__trend__atr_mult=4.0),
    "20/50 + bigger, no market filter": dict(BIGGER, portfolio__market_filter=False),
    "20/50 + daily scan": {"scan__enabled": True},
    "20/50 + bigger + daily scan": dict(BIGGER, scan__enabled=True),
    "20/50 + bigger + daily scan top 3": dict(BIGGER, scan__enabled=True, scan__top_k=3),
}


def variant(base, changes):
    c = copy.deepcopy(base)
    for path, v in changes.items():
        node = c
        ks = path.split("__")
        for k in ks[:-1]:
            node = node[k]
        node[ks[-1]] = v
    return c


def by_year(curve):
    end, first = {}, {}
    for ts, v in curve:
        first.setdefault(ts[:4], v)
        end[ts[:4]] = v
    ys = sorted(end)
    return {y: round(100 * (end[y] / (end[ys[i - 1]] if i else first[y]) - 1), 2) for i, y in enumerate(ys)}


def main():
    base = load_config(None)
    ex = base["exchange"]
    t0 = time.time()
    rep = {"v": 3, "exchange": ex, "days": DAYS, "coins": [], "errors": [], "variants": {}}
    data = {}
    for p in PAIRS:
        print(f"downloading {p} ...", file=sys.stderr)
        try:
            data[p] = load_or_fetch(f"data/{ex}_{p.replace('/', '')}_1h_{DAYS}d.csv", exchange=ex,
                                    symbol=p, timeframe="1h", days=DAYS)
            rep["coins"].append(p)
        except Exception as e:
            rep["errors"].append(f"{p}: {type(e).__name__}: {str(e)[:100]}")
    mk = [Market(ex, p, *p.split("/")) for p in data]
    four = {m.key: resample(data[m.symbol], "4h") for m in mk}
    for name, ch in VARIANTS.items():
        print(f"testing {name} ...", file=sys.stderr)
        c = variant(base, ch)
        r = run_portfolio_backtest(four, mk, c)
        m = r["metrics"]
        rep["variants"][name] = {"years": by_year(r["curve"]), "ret": m["total_return_pct"],
                                 "dd": m["max_drawdown_pct"], "trips": m["round_trips"],
                                 "fees": m["fees_paid"], "hold": m["equal_weight_buy_hold_pct"],
                                 "best": list(m["pnl_by_coin"].items())[-2:],
                                 "worst": list(m["pnl_by_coin"].items())[:2]}
    rep["minutes"] = round((time.time() - t0) / 60, 1)
    print("\n===== PASTE EVERYTHING BELOW THIS LINE INTO THE CHAT =====")
    print(json.dumps(rep, separators=(",", ":")))
    print("===== END =====")


if __name__ == "__main__":
    main()
