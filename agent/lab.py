"""Backtest lab: run a multi-coin backtest with chosen settings and return a compact result
the web app can draw (metrics, a thinned equity curve, buy-and-hold line, last trades)."""
import copy

from .config import _merge


def _thin(curve, n=400):
    if len(curve) <= n:
        return curve
    step = len(curve) / n
    out = [curve[int(i * step)] for i in range(n)]
    return out + [curve[-1]]


def run_lab(cfg, source="demo", days=365, top_n=10, seed=7, overrides=None, progress=None):
    from .portfolio import run_portfolio_backtest
    from .universe import Market
    cfg = _merge(copy.deepcopy(cfg), overrides or {})
    say = progress or (lambda msg: None)
    if source == "demo":
        from .data import resample, synthetic_universe
        say("making demo coins")
        bars = max(500, int(days * 24))
        data, rates = synthetic_universe(n=bars, seed=seed)
        if cfg["timeframe"] != "1h":
            data = {k: resample(v, cfg["timeframe"]) for k, v in data.items()}
            rates = {k: v.resample(cfg["timeframe"]).last() for k, v in rates.items()}
        markets = [Market("demo", s, *s.split("/")) for s in data]
        md = {m.key: data[m.symbol] for m in markets}
    else:
        from .data import fetch_ohlcv
        from .exchanges import make_exchange
        from .fx import Converter
        from .universe import build_universe
        cfg["universe"]["top_n"] = int(top_n)
        exs = {n: make_exchange(n) for n in cfg["exchanges"]}
        say(f"finding the top {top_n} coins on {', '.join(exs)}")
        markets = build_universe(exs, cfg, Converter(cfg["account_currency"], cfg.get("fx_rates")))
        md, rates = {}, {}
        for i, m in enumerate(markets, 1):
            say(f"downloading {m.symbol} ({i}/{len(markets)})")
            md[m.key] = fetch_ohlcv(m.exchange, m.symbol, cfg["timeframe"], days=days, ex=exs[m.exchange])
        for q in {m.quote for m in markets} - {cfg["account_currency"]}:
            pair = f"{q}/{cfg['account_currency']}"
            for n, ex in exs.items():
                if pair in (ex.markets or {}):
                    rates[pair] = fetch_ohlcv(n, pair, cfg["timeframe"], days=days, ex=ex)["close"]
                    break
    if not md:
        raise ValueError("no coins passed the filters")
    say(f"testing {len(md)} coins")
    res = run_portfolio_backtest(md, markets, cfg, rate_series=rates)
    start = cfg["starting_cash"]
    curve = [(str(t)[:16], round(v, 2)) for t, v in res["curve"]]
    # equal-weight buy and hold for comparison, on the same timestamps
    closes = {k: df["close"] for k, df in md.items()}
    bh = []
    import pandas as pd
    frame = pd.DataFrame(closes).ffill()
    norm = (frame / frame.bfill().iloc[0]).mean(axis=1) * start
    for t, _ in res["curve"]:
        if t in norm.index:
            bh.append((str(t)[:16], round(float(norm.loc[t]), 2)))
    trades = [{"ts": str(t["ts"])[:16], "symbol": t["symbol"], "side": t["side"],
               "price": t["price"], "pnl": t.get("pnl", 0.0), "reason": t.get("reason", "")}
              for t in res["trades"][-60:]]
    note = None
    sc = cfg.get("scan", {})
    if sc.get("enabled"):
        ed = sc.get("edge_days", 180)
        need = int(max(ed if isinstance(ed, (list, tuple)) else [ed]) / 2) + 1
        if days < need * 1.5:
            note = (f"The daily scan needs about {need} days of prices before it picks any coin, "
                    f"so most of this {days}-day test had no picks. Try a longer test.")
    return {"metrics": res["metrics"], "curve": _thin(curve), "note": note, "hold": _thin(bh),
            "trades": trades[::-1], "coins": [m.key for m in markets], "source": source,
            "days": days, "timeframe": cfg["timeframe"]}
