"""One command for real data. Run on a computer that can reach the exchange:

    python research/real_data_report.py

It downloads public candles (no account or key), then does a walk-forward test: settings are
compared on the older year and judged on the newer year they never saw. It prints one compact
block. Paste that block back into the chat so the next round can be tuned on real prices.
Takes 5 to 20 minutes, mostly downloading.
"""
import copy
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.backtest import run_backtest
from agent.config import load_config
from agent.data import load_or_fetch, resample

PAIRS = ["BTC/USDT", "ETH/USDT"]
VARIANTS = {
    "default (4h, EMA 50/200 fresh cross)": {},
    "1h candles": {"timeframe": "1h", "regime__vol_lookback": 2160},
    "trend only": {"strategies__meanrev__enabled": False},
    "momentum instead of trend": {"strategies__momentum__enabled": True, "strategies__trend__enabled": False,
                                  "strategies__momentum__lookback": 42},
    "wider stop 3.5 ATR": {"strategies__trend__atr_mult": 3.5},
    "EMA 20/50": {"strategies__trend__fast": 20, "strategies__trend__slow": 50},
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


def slim(m):
    return {k: m[k] for k in ("total_return_pct", "buy_and_hold_pct", "max_drawdown_pct", "sharpe",
                              "round_trips", "win_rate_pct", "fees_paid")}


def main():
    base = load_config(None)
    ex = base["exchange"]
    t0 = time.time()
    report = {"exchange": ex, "fee_rate": base["fee_rate"], "pairs": {}}
    for pair in PAIRS:
        path = f"data/{ex}_{pair.replace('/', '')}_1h_730d.csv"
        print(f"downloading {pair} ...", file=sys.stderr)
        h1 = load_or_fetch(path, exchange=ex, symbol=pair, timeframe="1h", days=730)
        cut = h1.index[0] + (h1.index[-1] - h1.index[0]) / 2
        rows = {}
        for name, ch in VARIANTS.items():
            c = variant(base, ch)
            df = h1 if c["timeframe"] == "1h" else resample(h1, c["timeframe"])
            # warm-up: indicators need history, so the test year starts with the older year as history
            train = run_backtest(df[df.index < cut], c)["metrics"]
            full = run_backtest(df, c)
            test_trades = [t for t in full["trades"] if t["ts"] >= str(cut)]
            eq = [v for ts, v in full["curve"] if ts >= str(cut)]
            test_ret = round(100 * (eq[-1] / eq[0] - 1), 2) if eq else None
            dd = 0.0
            peak = eq[0] if eq else 0
            for v in eq:
                peak = max(peak, v)
                dd = max(dd, 1 - v / peak)
            rows[name] = {"older_year": slim(train),
                          "newer_year": {"return_pct": test_ret, "max_dd_pct": round(100 * dd, 2),
                                         "trades": len([t for t in test_trades if t["side"] == "sell"])}}
        report["pairs"][pair] = {"from": str(h1.index[0])[:10], "to": str(h1.index[-1])[:10],
                                 "split": str(cut)[:10], "hold_newer_year_pct":
                                 round(100 * (h1["close"].iloc[-1] / h1.loc[h1.index >= cut, "close"].iloc[0] - 1), 2),
                                 "variants": rows}
    report["minutes"] = round((time.time() - t0) / 60, 1)
    print("\n===== PASTE EVERYTHING BELOW THIS LINE INTO THE CHAT =====")
    print(json.dumps(report, separators=(",", ":")))
    print("===== END =====")


if __name__ == "__main__":
    main()
