import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent.config import load_config as _load_config


def load_config(path=None, scan=False):
    """Mechanism tests run without the daily scan unless they ask for it."""
    c = _load_config(path)
    c["scan"] = dict(c["scan"], enabled=scan)
    return c
from agent.data import synthetic_universe
from agent.exchanges import make_exchange, register_exchange, supported_exchanges
from agent.fx import Converter
from agent.journal import Journal
from agent.portfolio import PortfolioBroker, PortfolioEngine, run_portfolio_backtest
from agent.universe import Market, build_universe


class FakeExchange:
    """Test double with the same methods as a ccxt exchange."""
    has = {"fetchTickers": True}

    def __init__(self, markets, tickers):
        self._m, self._t = markets, tickers
        self.markets = markets

    def load_markets(self):
        return self._m

    def fetch_tickers(self, symbols):
        return {s: self._t[s] for s in symbols if s in self._t}


def mk(sym, spot=True, active=True):
    b, q = sym.split("/")
    return {"spot": spot, "active": active, "base": b, "quote": q}


def tk(last, vol, spread=0.0005):
    return {"last": last, "bid": last * (1 - spread / 2), "ask": last * (1 + spread / 2), "quoteVolume": vol}


class TestFx(unittest.TestCase):
    def test_rates(self):
        c = Converter("USDT", {"BTC/USDT": 50000, "ETH/BTC": 0.05, "EUR/USDT": 1.1})
        self.assertEqual(c.rate("USDT"), 1.0)
        self.assertEqual(c.rate("BTC"), 50000)
        self.assertAlmostEqual(c.rate("ETH"), 2500)          # bridge through BTC
        self.assertAlmostEqual(c.rate("USDT", "BTC"), 1 / 50000)
        self.assertEqual(c.rate("USDC"), 1.0)                # stablecoin fallback
        with self.assertRaises(KeyError):
            c.rate("XYZ")
        self.assertEqual(Converter("USDT", manual_rates={"PKR": 2.0}).display(10), {"PKR": 20.0})


class TestUniverse(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(None)

    def test_filters_and_ranking(self):
        markets = {s: mk(s) for s in ["BTC/USDT", "ETH/USDT", "SOL/BTC", "BTCUP/USDT", "USDC/USDT",
                                      "TINY/USDT", "WIDE/USDT", "ADA/TRY", "DEAD/USDT", "PERP/USDT"]}
        markets["DEAD/USDT"]["active"] = False
        markets["PERP/USDT"]["spot"] = False
        tickers = {"BTC/USDT": tk(50000, 2e9), "ETH/USDT": tk(2500, 9e8), "SOL/BTC": tk(0.003, 500),
                   "BTCUP/USDT": tk(1, 9e7), "USDC/USDT": tk(1, 5e9), "TINY/USDT": tk(1, 1e5),
                   "WIDE/USDT": tk(1, 9e7, spread=0.01), "ADA/TRY": tk(10, 9e8),
                   "DEAD/USDT": tk(1, 9e7), "PERP/USDT": tk(1, 9e7)}
        u = build_universe({"x": FakeExchange(markets, tickers)}, self.cfg, Converter("USDT"))
        self.assertEqual([m.symbol for m in u], ["BTC/USDT", "ETH/USDT", "SOL/BTC"])
        # SOL/BTC volume 500 BTC converted to USDT
        self.assertAlmostEqual(u[2].volume_account, 500 * 50000)

    def test_all_quotes_and_multi_exchange(self):
        cfg = load_config(None)
        cfg["universe"] = dict(cfg["universe"], quote_currencies="*", min_volume=1)
        a = FakeExchange({"BTC/USDT": mk("BTC/USDT"), "XRP/USDT": mk("XRP/USDT")},
                         {"BTC/USDT": tk(50000, 1e9), "XRP/USDT": tk(0.5, 1e6)})
        b = FakeExchange({"XRP/USDT": mk("XRP/USDT"), "ADA/EUR": mk("ADA/EUR"), "EUR/USDT": mk("EUR/USDT")},
                         {"XRP/USDT": tk(0.5, 5e6), "ADA/EUR": tk(0.4, 1e6), "EUR/USDT": tk(1.1, 1e8)})
        u = build_universe({"a": a, "b": b}, cfg, Converter("USDT"))
        keys = [m.key for m in u]
        self.assertIn("b:XRP/USDT", keys)          # busier venue wins
        self.assertNotIn("a:XRP/USDT", keys)
        self.assertIn("b:ADA/EUR", keys)            # EUR-quoted pair, volume converted


class TestExchanges(unittest.TestCase):
    def test_any_ccxt_exchange_and_plugins(self):
        names = supported_exchanges()
        self.assertGreater(len(names), 60)
        for n in ("binance", "kraken", "coinbase", "okx", "bybit", "kucoin"):
            self.assertIn(n, names)
        self.assertEqual(make_exchange("kraken").id, "kraken")
        with self.assertRaises(ValueError):
            make_exchange("not-a-real-exchange")
        register_exchange("myexchange", lambda creds: FakeExchange({}, {}))
        self.assertIsInstance(make_exchange("myexchange"), FakeExchange)
        self.assertIn("myexchange", supported_exchanges())


class TestPortfolio(unittest.TestCase):
    def test_non_account_quote_pnl(self):
        b = PortfolioBroker(10000, 0.0, 0.0)
        b.buy("x:ETH/BTC", "BTC", 1.0, 0.05, 50000, 0.04, "trend", "t")   # 0.05 BTC = 2500 USDT
        self.assertAlmostEqual(b.cash, 10000 - 2500)
        f = b.sell("x:ETH/BTC", 0.05, 60000)                               # BTC rose 20%
        self.assertAlmostEqual(f.pnl, 500)

    def test_portfolio_limits_hold(self):
        cfg = load_config(None)
        data, rates = synthetic_universe(n=4000, seed=3)
        markets = [Market("demo", s, *s.split("/")) for s in data]
        p = cfg["portfolio"]
        seen = {"max_pos": 0, "violations": []}

        orig_buy = PortfolioBroker.buy

        def checked_buy(broker, key, quote, qty, price, rate, *a, **k):
            eq_before = broker.cash + sum(pp.qty * pp.entry * pp.entry_rate for pp in broker.positions.values())
            value = qty * price * rate
            base = key.split(":")[1].split("/")[0]
            cap = p["major_coin_cap"] if base in ("BTC", "ETH") else p["per_coin_cap"]
            if value > cap * eq_before * 1.05:
                seen["violations"].append(("coin cap", key, value, eq_before))
            fill = orig_buy(broker, key, quote, qty, price, rate, *a, **k)
            seen["max_pos"] = max(seen["max_pos"], len(broker.positions))
            return fill

        PortfolioBroker.buy = checked_buy
        try:
            res = run_portfolio_backtest({m.key: data[m.symbol] for m in markets}, markets, cfg,
                                         rate_series=rates)
        finally:
            PortfolioBroker.buy = orig_buy
        self.assertEqual(seen["violations"], [])
        self.assertLessEqual(seen["max_pos"], p["max_positions"])
        self.assertGreater(res["metrics"]["round_trips"], 10)
        self.assertGreater(len({t["symbol"] for t in res["trades"]}), 5)   # trades many coins

    def test_correlation_filter_blocks_twin_coin(self):
        cfg = load_config(None)
        data, rates = synthetic_universe(n=3000, seed=4)
        twin = data["ETH/USDT"].copy() * 0.001            # moves exactly like ETH
        data = {"ETH/USDT": data["ETH/USDT"], "TWIN/USDT": twin}
        markets = [Market("demo", s, *s.split("/")) for s in data]
        res = run_portfolio_backtest({m.key: data[m.symbol] for m in markets}, markets, cfg)
        self.assertTrue(any("moves with" in b["reason"] for b in res["blocked"]))

    def test_kill_switch_stops_all_coins(self):
        cfg = load_config(None)
        j = Journal(":memory:")
        j.set("control", {"kill": True})
        data, rates = synthetic_universe(n=1500, seed=5)
        markets = [Market("demo", s, *s.split("/")) for s in data]
        res = run_portfolio_backtest({m.key: data[m.symbol] for m in markets}, markets, cfg,
                                     rate_series=rates, journal=j)
        self.assertEqual(res["trades"], [])
        self.assertEqual(j.get("state")["status"], "killed")


if __name__ == "__main__":
    unittest.main()


class TestRound3(unittest.TestCase):
    def test_market_filter_blocks_buys_when_btc_is_weak(self):
        cfg = load_config(None)
        cfg["timeframe"] = "1h"
        data, rates = synthetic_universe(n=3000, seed=6)
        # force a falling BTC so it sits below its average most of the time
        import numpy as np
        btc = data["BTC/USDT"].copy()
        fall = np.linspace(1.0, 0.4, len(btc))
        for c in ("open", "high", "low", "close"):
            btc[c] = btc[c] * fall
        data["BTC/USDT"] = btc
        mk = [Market("demo", s, *s.split("/")) for s in data]
        on = run_portfolio_backtest({m.key: data[m.symbol] for m in mk}, mk, cfg, rate_series=rates)
        cfg["portfolio"] = dict(cfg["portfolio"], market_filter=False)
        off = run_portfolio_backtest({m.key: data[m.symbol] for m in mk}, mk, cfg, rate_series=rates)
        self.assertIn("market filter", on["metrics"]["blocked_by_reason"])
        self.assertLess(on["metrics"]["round_trips"], off["metrics"]["round_trips"])

    def test_resample_and_history_days(self):
        from agent.data import history_days, resample, synthetic_ohlcv
        h = synthetic_ohlcv(n=48, seed=1)
        f = resample(h, "4h")
        self.assertEqual(len(f), 12)
        self.assertEqual(f["open"].iloc[0], h["open"].iloc[0])
        self.assertEqual(f["close"].iloc[0], h["close"].iloc[3])
        self.assertEqual(f["high"].iloc[0], h["high"].iloc[:4].max())
        self.assertEqual(history_days("4h", 3000), 502)
        self.assertEqual(history_days("1h", 240), 12)


class TestRound4(unittest.TestCase):
    def test_alerts_send_trades_and_status_changes(self):
        from agent.alerts import Alerts
        sent = []
        cfg = load_config(None)
        cfg["timeframe"] = "1h"
        data, rates = synthetic_universe(n=2500, seed=8)
        mk = [Market("demo", s, *s.split("/")) for s in data]
        a = Alerts(cfg, sender=sent.append)
        from agent.brain import Brain
        eng = PortfolioEngine(cfg, mk, brain=Brain(cfg))
        eng.alerts = a
        # drive it with the backtester's loop
        import agent.portfolio as pf
        orig = pf.PortfolioEngine
        pf.PortfolioEngine = lambda *x, **k: eng
        try:
            res = run_portfolio_backtest({m.key: data[m.symbol] for m in mk}, mk, cfg, rate_series=rates)
        finally:
            pf.PortfolioEngine = orig
        trades = [t for t in sent if "PAPER" in t]
        self.assertEqual(len(trades), len(res["trades"]))
        self.assertTrue(all("TELEGRAM" not in t for t in sent))

    def test_alerts_off_without_env(self):
        from agent.alerts import Alerts
        a = Alerts(load_config(None), environ={})
        self.assertFalse(a.enabled)
        self.assertFalse(a.error("x"))

    def test_status_alert_only_on_change(self):
        from agent.alerts import Alerts
        sent = []
        a = Alerts(load_config(None), sender=sent.append)
        a.status("running", 1000)
        a.status("running", 1000)
        a.status("paused for today: daily loss limit", 970)
        a.status("paused for today: daily loss limit", 965)
        self.assertEqual(len(sent), 1)

    def test_drawdown_scaling(self):
        from agent.risk import RiskGuard
        r = dict(load_config(None)["risk"], dd_scaling=True)
        g = RiskGuard(r, 1000)
        g.on_bar(1000, "d1")
        self.assertEqual(g.size_scale(1000), 1.0)
        self.assertAlmostEqual(g.size_scale(925), 0.5)     # 7.5% drop is half of the 15% stop
        self.assertEqual(g.size_scale(860), 0.25)          # floor


class TestRound5(unittest.TestCase):
    def test_tuner_picks_from_grid_and_walk_forward_runs(self):
        from agent.data import resample, synthetic_ohlcv
        from agent.tuner import apply, candidates, tune, walk_forward
        cfg = load_config(None)
        grid = {"strategies__trend__fast,strategies__trend__slow": [(20, 50), (50, 200)],
                "strategies__trend__atr_mult": [2.5]}
        self.assertEqual(len(list(candidates(grid))), 2)
        c = apply(cfg, {"strategies__trend__fast,strategies__trend__slow": (20, 50)})
        self.assertEqual((c["strategies"]["trend"]["fast"], c["strategies"]["trend"]["slow"]), (20, 50))
        c2 = apply(cfg, {"strategies__trend__fast,strategies__trend__slow": (50, 200)})
        self.assertEqual(cfg["strategies"]["trend"]["fast"], 20)            # original untouched
        self.assertEqual(c["risk"], cfg["risk"])                            # limits never tuned
        df = resample(synthetic_ohlcv(n=6000, seed=2), "4h")
        best, _ = tune(df.iloc[:1000], cfg, grid)
        self.assertIn(best, list(candidates(grid)))
        r, dd, ch = walk_forward(df, cfg, 1000, 250, grid=grid)
        self.assertEqual(len(ch), 2)
        self.assertGreaterEqual(dd, 0)

    def test_dotenv_does_not_override(self):
        import tempfile
        import run
        with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as f:
            f.write("# comment\nX_TEST_A=1\nX_TEST_B=\nX_TEST_C=new\n")
        os.environ["X_TEST_C"] = "old"
        run.load_dotenv(f.name)
        self.assertEqual(os.environ.get("X_TEST_A"), "1")
        self.assertNotIn("X_TEST_B", os.environ)
        self.assertEqual(os.environ["X_TEST_C"], "old")
        os.unlink(f.name)

    def test_deploy_files(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env = open(os.path.join(root, "deploy", "env.example")).read()
        self.assertIn("# CONFIRM_LIVE=", env)          # live switch stays commented out
        svc = open(os.path.join(root, "deploy", "crypto-agent.service")).read()
        self.assertIn("portfolio-paper", svc)
        self.assertIn("Restart=always", svc)


class TestDailyScan(unittest.TestCase):
    def test_scan_no_lookahead_and_limits_buys(self):
        from agent.scan import pick, prepare
        cfg = load_config(None)
        cfg["scan"] = dict(cfg["scan"], enabled=True, top_k=2)
        data, rates = synthetic_universe(n=4000, seed=12)
        df = data["SOL/USDT"]
        a = prepare(df.copy(), cfg)
        b = df.copy()
        b.iloc[600:] = b.iloc[600:] * 2.0
        b = prepare(b, cfg)
        pd_ = __import__("pandas")
        pd_.testing.assert_series_equal(a["scan_edge"].iloc[:600], b["scan_edge"].iloc[:600])
        allowed, table = pick({"x": {"scan_edge": 0.05, "scan_trend": 1.0},
                               "y": {"scan_edge": 0.10, "scan_trend": 0.5},
                               "z": {"scan_edge": 0.02, "scan_trend": 2.0},
                               "w": {"scan_edge": -0.01, "scan_trend": 3.0}}, cfg)
        self.assertEqual(allowed, {"y", "x"})
        mk = [Market("demo", s, *s.split("/")) for s in data]
        res = run_portfolio_backtest({m.key: data[m.symbol] for m in mk}, mk, cfg, rate_series=rates)
        held_max = 0
        for t in res["trades"]:
            pass
        self.assertIn("not on watchlist", res["metrics"]["blocked_by_reason"])


class TestRound7(unittest.TestCase):
    def test_defaults_have_scan_on(self):
        self.assertTrue(_load_config(None)["scan"]["enabled"])

    def test_auto_resume_after_drawdown_stop(self):
        from agent.risk import RiskGuard
        r = dict(_load_config(None)["risk"], auto_resume_days=30)
        g = RiskGuard(r, 1000)
        g.on_bar(1000, "2025-01-01")
        g.on_bar(800, "2025-01-02")
        self.assertTrue(g.stopped)
        g.on_bar(800, "2025-01-20")
        self.assertTrue(g.stopped)
        g.on_bar(790, "2025-02-01")
        self.assertFalse(g.stopped)
        self.assertEqual(g.peak, 790)
        self.assertEqual(g.stops, [["2025-01-02", "2025-02-01"]])
        g2 = RiskGuard(_load_config(None)["risk"], 1000)       # default: stays stopped
        g2.on_bar(800, "2025-01-02")
        g2.on_bar(800, "2026-01-02")
        self.assertTrue(g2.stopped)


class TestRound9(unittest.TestCase):
    def test_blended_record_windows(self):
        from agent.scan import prepare
        from agent.data import synthetic_ohlcv, resample
        cfg = load_config(None, scan=True)
        df = resample(synthetic_ohlcv(n=24 * 500, seed=4), "4h")
        one = prepare(df.copy(), dict(cfg, scan=dict(cfg["scan"], edge_days=180)))["scan_edge"]
        blend = prepare(df.copy(), dict(cfg, scan=dict(cfg["scan"], edge_days=[90, 180, 365])))["scan_edge"]
        self.assertEqual(len(one), len(blend))
        self.assertTrue(blend.notna().sum() > 0)
        self.assertFalse(one.dropna().equals(blend.dropna()))


def test_candle_cache_appends_recent_only(monkeypatch):
    import types
    from agent import paper
    from agent.data import synthetic_ohlcv
    full = synthetic_ohlcv(n=600, seed=3)
    calls = []

    def fake(exchange, symbol, tf, days, ex=None):
        calls.append(days)
        return full.iloc[:500] if days > 3 else full.iloc[495:510]
    monkeypatch.setattr(paper, "fetch_ohlcv", fake)
    m = types.SimpleNamespace(key="x:BTC/USDT", exchange="x", symbol="BTC/USDT")
    cache = {}
    a = paper._cached_candles(cache, m, "4h", 100, None, 1000)
    b = paper._cached_candles(cache, m, "4h", 100, None, 1000)
    assert calls == [100, 3]
    assert len(a) == 500 and len(b) == 510 and b.index.is_unique
    c = paper._cached_candles(cache, m, "4h", 100, None, 505)
    assert len(c) == 505
