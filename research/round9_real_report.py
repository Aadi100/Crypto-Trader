"""Round 9 real-data report: many-coin mode with the daily scan on, 10 coins, 5 years.

    python research/round9_real_report.py

Round 8 showed the best record length jumps around (180 good, 270 bad, 365 good) and the
profit came mostly from the 5 largest coins in 2023. This checks an average of several record
lengths, which depends less on one lucky number, and big coins only. Public data only, no account or key. Reuses candles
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
MAJORS2 = ["BTC/USDT", "ETH/USDT"]
VARIANTS = {}
for label, days in (("180d", 180), ("blend 90+180+365", [90, 180, 365]),
                    ("blend 120+180+270+365", [120, 180, 270, 365])):
    for name, coins in (("all 10", None), ("first 5", FIVE), ("other 5", OTHER5), ("BTC+ETH", MAJORS2)):
        ch = {"scan__edge_days": days}
        if coins:
            ch["_coins"] = coins
        VARIANTS[f"{label} {name}"] = ch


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
    rep = {"v": 6, "exchange": ex, "days": DAYS, "coins": [], "errors": [], "variants": {}}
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
