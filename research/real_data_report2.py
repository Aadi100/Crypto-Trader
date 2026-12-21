"""Round 6 real-data report. Run on a computer that can reach the exchange:

    python research/real_data_report2.py

Downloads up to 5 years of public candles for 5 coins (no account or key), runs each setting
over the whole period, and reports results YEAR BY YEAR, so rising and falling markets are both
covered. Also runs the many-coin mode on all 5 coins together. Prints one block to paste back.
Takes 3 to 15 minutes.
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

PAIRS = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "XRP/USDT", "BNB/USDT"]
DAYS = int(os.environ.get("REPORT_DAYS", "1825"))
VARIANTS = {
    "default": {},
    "EMA 20/50": {"strategies__trend__fast": 20, "strategies__trend__slow": 50},
    "EMA 30/100": {"strategies__trend__fast": 30, "strategies__trend__slow": 100},
    "trend only": {"strategies__meanrev__enabled": False},
    "risk 1.5%": {"risk__risk_per_trade": 0.015},
    "daily candles": {"timeframe": "1d", "regime__vol_lookback": 365, "regime__vol_period": 14,
                      "strategies__trend__fast": 20, "strategies__trend__slow": 50},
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


def by_year(curve, trades):
    """Return % and trade count per calendar year from an equity curve."""
    out, first = {}, {}
    for ts, v in curve:
        y = ts[:4]
        first.setdefault(y, v)
        out[y] = v
    years = sorted(out)
    res = {}
    for i, y in enumerate(years):
        start = out[years[i - 1]] if i else first[y]
        n = sum(1 for t in trades if t["side"] == "sell" and t["ts"][:4] == y)
        res[y] = [round(100 * (out[y] / start - 1), 2), n]
    return res


def hold_by_year(df):
    c = df["close"]
    res, prev = {}, None
    for y in sorted({str(t)[:4] for t in c.index}):
        last = float(c[c.index.year == int(y)].iloc[-1])
        start = prev if prev is not None else float(c[c.index.year == int(y)].iloc[0])
        res[y] = round(100 * (last / start - 1), 1)
        prev = last
    return res


def main():
    base = load_config(None)
    ex = base["exchange"]
    t0 = time.time()
    rep = {"v": 2, "exchange": ex, "days": DAYS, "fee": base["fee_rate"], "coins": {}, "errors": []}
    h1 = {}
    for pair in PAIRS:
        print(f"downloading {pair} ...", file=sys.stderr)
        try:
            h1[pair] = load_or_fetch(f"data/{ex}_{pair.replace('/', '')}_1h_{DAYS}d.csv", exchange=ex,
                                     symbol=pair, timeframe="1h", days=DAYS)
        except Exception as e:
            rep["errors"].append(f"{pair}: {type(e).__name__}: {str(e)[:120]}")
    for pair, df in h1.items():
        print(f"testing {pair} ...", file=sys.stderr)
        row = {"from": str(df.index[0])[:10], "hold": hold_by_year(df), "v": {}}
        for name, ch in VARIANTS.items():
            c = variant(base, ch)
            d = df if c["timeframe"] == "1h" else resample(df, c["timeframe"])
            r = run_backtest(d, c)
            row["v"][name] = {"years": by_year(r["curve"], r["trades"]),
                              "all": [r["metrics"]["total_return_pct"], r["metrics"]["max_drawdown_pct"],
                                      r["metrics"]["round_trips"]]}
        rep["coins"][pair] = row
    if len(h1) >= 3:
        print("testing many-coin mode ...", file=sys.stderr)
        from agent.portfolio import run_portfolio_backtest
        from agent.universe import Market
        mk = [Market(ex, p, *p.split("/")) for p in h1]
        for name in ("default", "EMA 20/50"):
            c = variant(base, VARIANTS[name])
            data = {m.key: resample(h1[m.symbol], c["timeframe"]) for m in mk}
            r = run_portfolio_backtest(data, mk, c)
            m = r["metrics"]
            rep.setdefault("portfolio", {})[name] = {
                "years": by_year(r["curve"], r["trades"]),
                "all": [m["total_return_pct"], m["max_drawdown_pct"], m["round_trips"],
                        m["equal_weight_buy_hold_pct"]],
                "blocked": m["blocked_by_reason"]}
    rep["minutes"] = round((time.time() - t0) / 60, 1)
    print("\n===== PASTE EVERYTHING BELOW THIS LINE INTO THE CHAT =====")
    print(json.dumps(rep, separators=(",", ":")))
    print("===== END =====")


if __name__ == "__main__":
    main()
