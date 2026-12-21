"""Round 7 real-data report: many-coin mode with the daily scan on, 10 coins, 5 years.

    python research/round7_real_report.py

Compares settings now that the daily scan is on by default, checks whether the scan's lead
holds on a different set of coins, and shows when the 15% drawdown stop fired. Public data only, no account or key. Reuses candles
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
VARIANTS = {
    "default v6.4 (scan top 3)": {},
    "EMA 50/200": {"strategies__trend__fast": 50, "strategies__trend__slow": 200},
    "EMA 30/100": {"strategies__trend__fast": 30, "strategies__trend__slow": 100},
    "scan top 2": {"scan__top_k": 2},
    "scan top 5": {"scan__top_k": 5},
    "scan 60-day record": {"scan__edge_days": 60},
    "scan 180-day record": {"scan__edge_days": 180},
    "risk 0.75% per trade": {"risk__risk_per_trade": 0.0075},
    "auto-resume 30 days after a stop": {"risk__auto_resume_days": 30},
    "no scan (for comparison)": {"scan__enabled": False},
    "default, first 5 coins only": {"_coins": FIVE},
    "default, other 5 coins only": {"_coins": OTHER5},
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
    rep = {"v": 4, "exchange": ex, "days": DAYS, "coins": [], "errors": [], "variants": {}}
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
        rep["variants"][name] = {"years": by_year(r["curve"]), "ret": m["total_return_pct"],
                                 "dd": m["max_drawdown_pct"], "trips": m["round_trips"],
                                 "fees": m["fees_paid"], "hold": m["equal_weight_buy_hold_pct"],
                                 "best": list(m["pnl_by_coin"].items())[-2:],
                                 "worst": list(m["pnl_by_coin"].items())[:2],
                                 "stops": m.get("drawdown_stops", [])}
    rep["minutes"] = round((time.time() - t0) / 60, 1)
    print("\n===== PASTE EVERYTHING BELOW THIS LINE INTO THE CHAT =====")
    print(json.dumps(rep, separators=(",", ":")))
    print("===== END =====")


if __name__ == "__main__":
    main()
