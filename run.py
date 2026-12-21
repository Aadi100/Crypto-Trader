#!/usr/bin/env python3
"""Command line for the crypto agent.

  python run.py backtest --days 365            # real candles from the exchange (public data)
  python run.py backtest --synthetic           # offline demo data
  python run.py paper                          # paper trading on live prices (default mode)
  python run.py replay --synthetic --delay 0.05  # fast replay that fills the dashboard
  python run.py app                            # the full web app at http://127.0.0.1:8765
                                               # (start/stop trading, backtests, news, accounts, settings)
  python run.py dashboard                      # same as app (old name)
  python run.py scrape                         # collect news headlines once and print per-coin views
  python run.py news                           # one news reading from the analyst

Many coins:
  python run.py exchanges                      # every exchange the agent can use
  python run.py universe                       # coins that pass the volume/spread filters now
  python run.py portfolio-backtest --synthetic # 12 demo coins incl. BTC- and EUR-quoted pairs
  python run.py portfolio-backtest --days 365  # real candles for the current universe
  python run.py portfolio-paper                # multi-coin paper trading on live prices
  python run.py portfolio-replay               # demo run that fills the dashboard
"""
import argparse
import json
import sys

from agent.config import load_config, live_trading_allowed


def load_dotenv(path=".env"):
    """Read KEY=value lines from .env into the environment (existing values win)."""
    import os
    if not os.path.exists(path):
        return
    for line in open(path, encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            if v.strip():
                os.environ.setdefault(k.strip(), v.strip())


def get_data(args, cfg):
    from agent import data
    if args.synthetic:
        df = data.synthetic_ohlcv(n=args.bars, seed=args.seed)
        return df if cfg["timeframe"] == "1h" else data.resample(df, cfg["timeframe"])
    if args.csv:
        import pandas as pd
        return pd.read_csv(args.csv, index_col="ts", parse_dates=["ts"])
    path = f"data/{cfg['exchange']}_{cfg['symbol'].replace('/', '')}_{cfg['timeframe']}_{args.days}d.csv"
    return data.load_or_fetch(path, exchange=cfg["exchange"], symbol=cfg["symbol"],
                              timeframe=cfg["timeframe"], days=args.days)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["backtest", "paper", "replay", "dashboard", "app", "news", "scrape", "exchanges",
                                        "universe", "portfolio-backtest", "portfolio-paper",
                                        "portfolio-replay", "check"])
    ap.add_argument("--config", default=None)
    ap.add_argument("--synthetic", action="store_true", help="use generated demo data")
    ap.add_argument("--csv", default=None, help="candles CSV with ts,open,high,low,close,volume")
    ap.add_argument("--days", type=int, default=365)
    ap.add_argument("--bars", type=int, default=8760)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--delay", type=float, default=0.0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--open", action="store_true", help="app: open the browser")
    args = ap.parse_args(argv)
    load_dotenv()
    cfg = load_config(args.config)

    if args.command == "backtest":
        from agent.backtest import run_backtest, format_report
        res = run_backtest(get_data(args, cfg), cfg)
        print(json.dumps(res["metrics"], indent=2) if args.json else format_report(res["metrics"]))
        print("\nPast results do not predict future results.")
    elif args.command == "paper":
        ok, why = live_trading_allowed(cfg)
        print(f"[agent] live trading {'ON' if ok else 'off'}: {why}")
        from agent.paper import run_live_feed
        run_live_feed(cfg)
    elif args.command == "replay":
        from agent.paper import run_replay
        eng = run_replay(cfg, get_data(args, cfg), delay=args.delay)
        print(f"replayed; final equity {eng.equity(eng.last_close):.2f}; open the dashboard to view")
    elif args.command in ("dashboard", "app"):
        from agent.webapp import serve
        serve(cfg, open_browser=args.open)
    elif args.command == "scrape":
        from agent.journal import Journal
        from agent.news import NewsService
        cfg["news"].setdefault("scraper", {})["enabled"] = True
        svc = NewsService(cfg, journal=Journal(cfg["db_path"]))
        svc.coins = ["BTC", "ETH", "SOL", "XRP", "BNB"]
        items = svc.scrape()
        for name, st in svc.scraper.status.items():
            print(f"  {name:<22} {'ok, ' + str(st['items']) + ' items' if st['ok'] else 'FAILED ' + st.get('error', '')}")
        print(f"{len(items)} headlines in the last day; coins in the news:")
        for v in list(svc.coin_views.values())[:15]:
            print(f"  {v['coin']:<6} {v['mentions']:>3} mentions  {v['mood']:<8} risk {v['risk']}"
                  + (f"  ({v['risk_headline'][:70]})" if v['risk_headline'] else ""))
    elif args.command == "news":
        from agent.news import NewsService
        print(json.dumps(NewsService(cfg).current().to_dict(), indent=2))
    elif args.command == "exchanges":
        from agent.catalog import catalog_summary, exchange_catalog
        s = catalog_summary()
        print(f"{s['total']} exchanges: {s['candles']} supply prices for trading, "
              f"{s['connectable']} can be connected to read balances, {s['dex']} on-chain.")
        for e in exchange_catalog():
            tags = [t for t, on in (("prices", e["candles"]), ("connect", e["connectable"]),
                                     ("on-chain", e["dex"]), ("futures", e["futures"])) if on]
            print(f"  {e['id']:<16} {e['name']:<22} {', '.join(tags)}")
    elif args.command in ("universe", "portfolio-backtest"):
        from agent.exchanges import make_exchange
        from agent.fx import Converter
        from agent.universe import Market, build_universe
        if args.command == "portfolio-backtest" and args.synthetic:
            from agent.data import resample, synthetic_universe
            from agent.portfolio import run_portfolio_backtest
            data, rates = synthetic_universe(n=args.bars, seed=args.seed)
            if cfg["timeframe"] != "1h":
                data = {k: resample(v, cfg["timeframe"]) for k, v in data.items()}
                rates = {k: v.resample(cfg["timeframe"]).last() for k, v in rates.items()}
            markets = [Market("demo", s, *s.split("/")) for s in data]
            res = run_portfolio_backtest({m.key: data[m.symbol] for m in markets}, markets, cfg,
                                         rate_series=rates)
            print(json.dumps(res["metrics"], indent=2))
            print("\nPast results do not predict future results.")
            return 0
        exs = {n: make_exchange(n) for n in cfg["exchanges"]}
        conv = Converter(cfg["account_currency"], manual_rates=cfg.get("fx_rates"))
        markets = build_universe(exs, cfg, conv)
        for i, m in enumerate(markets, 1):
            print(f"{i:>2}. {m.key:<28} volume {m.volume_account:>16,.0f} {cfg['account_currency']}"
                  f"  spread {m.spread:.3%}")
        if args.command == "portfolio-backtest":
            from agent.data import load_or_fetch
            from agent.portfolio import run_portfolio_backtest
            md = {}
            for m in markets:
                path = f"data/{m.exchange}_{m.symbol.replace('/', '')}_{cfg['timeframe']}_{args.days}d.csv"
                md[m.key] = load_or_fetch(path, exchange=m.exchange, symbol=m.symbol,
                                          timeframe=cfg["timeframe"], days=args.days)
            # conversion series for quote currencies that aren't the account currency
            rates = {}
            for q in {m.quote for m in markets} - {cfg["account_currency"]}:
                pair = f"{q}/{cfg['account_currency']}"
                for n, ex in exs.items():
                    if pair in ex.markets:
                        path = f"data/{n}_{pair.replace('/', '')}_{cfg['timeframe']}_{args.days}d.csv"
                        rates[pair] = load_or_fetch(path, exchange=n, symbol=pair,
                                                    timeframe=cfg["timeframe"], days=args.days)["close"]
                        break
            res = run_portfolio_backtest(md, markets, cfg, rate_series=rates)
            print(json.dumps(res["metrics"], indent=2))
            print("\nPast results do not predict future results.")
    elif args.command == "portfolio-paper":
        ok, why = live_trading_allowed(cfg)
        print(f"[agent] multi-coin mode is paper only in this version ({why})")
        from agent.paper import run_portfolio_feed
        run_portfolio_feed(cfg)
    elif args.command == "portfolio-replay":
        from agent.paper import run_portfolio_replay
        res = run_portfolio_replay(cfg, seed=args.seed, bars=args.bars)
        print(f"replayed {res['metrics']['coins']} demo coins; open the dashboard to view")
    elif args.command == "check":
        import os
        from agent.alerts import Alerts
        print(f"Exchanges      {', '.join(cfg['exchanges'])}  timeframe {cfg['timeframe']}")
        print(f"Account        {cfg['account_currency']}  start {cfg['starting_cash']}")
        r = cfg["risk"]
        print(f"Risk           {r['risk_per_trade']:.2%}/trade, daily stop {r['daily_loss_limit']:.0%}, "
              f"drawdown stop {r['max_drawdown']:.0%}")
        ok, why = live_trading_allowed(cfg)
        print(f"Live trading   {'ON' if ok else 'off'} ({why})")
        print(f"Alerts         {'on' if Alerts(cfg).enabled else 'off'}")
        print(f"News analyst   {cfg['news']['provider']}")
        pw = os.environ.get(cfg['dashboard'].get('password_env', 'DASHBOARD_PASSWORD'), '')
        print(f"Dashboard      {cfg['dashboard']['host']}:{cfg['dashboard']['port']}  password "
              f"{'set' if pw and not pw.startswith('change-me') else 'NOT SET'}")
        for n in cfg["exchanges"]:
            try:
                from agent.exchanges import make_exchange
                t = make_exchange(n).fetch_ticker("BTC/USDT")
                print(f"Reach {n:<9} ok, BTC/USDT {t['last']}")
            except Exception as e:
                print(f"Reach {n:<9} FAILED: {type(e).__name__}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:          # Ctrl+C: stop quietly, no error text
        print("\n[agent] stopped (Ctrl+C). Paper positions are saved in the journal.")
        sys.exit(0)
