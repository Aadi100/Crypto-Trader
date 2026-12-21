"""Round 8 real-data report: many-coin mode with the daily scan on, 10 coins, 5 years.

    python research/round8_real_report.py

Checks whether a longer track record in the daily scan (180 days, the new default) really helps,
or was luck: tries neighbouring settings and runs each on both halves of the coins separately. Public data only, no account or key. Reuses candles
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
FIVE = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT"]
OTHER5 = ["DOGE/USDT", "ADA/USDT", "AVAX/USDT", "LINK/USDT", "LTC/USDT"]
VARIANTS = {}
for days in (90, 120, 180, 270, 365):
    for k in (2, 3, 4):
        for name, coins in (("all 10", None), ("first 5", FIVE), ("other 5", OTHER5)):
            ch = {"scan__edge_days": days, "scan__top_k": k}
            if coins:
                ch["_coins"] = coins
            VARIANTS[f"{days}d top{k} {name}"] = ch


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
    rep = {"v": 5, "exchange": ex, "days": DAYS, "coins": [], "errors": [], "variants": {}}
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
        ch = dict(ch)
        coins = ch.pop("_coins", None)
        c = variant(base, ch)
        use = [m for m in mk if coins is None or m.symbol in coins]
        r = run_portfolio_backtest({m.key: four[m.key] for m in use}, use, c)
        m = r["metrics"]
        rep["variants"][name] = {"y": list(by_year(r["curve"]).values()), "ret": m["total_return_pct"],
                                 "dd": m["max_drawdown_pct"], "trips": m["round_trips"],
                                 "stops": len(m.get("drawdown_stops", []))}
    rep["minutes"] = round((time.time() - t0) / 60, 1)
    print("\n===== PASTE EVERYTHING BELOW THIS LINE INTO THE CHAT =====")
    print(json.dumps(rep, separators=(",", ":")))
    print("===== END =====")


if __name__ == "__main__":
    main()
