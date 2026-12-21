import os
import sys
import tempfile
import threading
import unittest
import urllib.request
import json

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from agent import indicators as ind
from agent.backtest import run_backtest
from agent.brain import Brain
from agent.broker import LiveBroker, PaperBroker, build_broker
from agent.config import DEFAULT_CONFIG, load_config, live_trading_allowed
from agent.data import synthetic_ohlcv
from agent.engine import Engine
from agent.journal import Journal
from agent.news import ClaudeAnalyst, MockAnalyst, NewsView
from agent.risk import RiskGuard


def cfg(**over):
    c = load_config(None)
    c.update(over)
    return c


class TestIndicators(unittest.TestCase):
    def test_rsi_bounds_and_ema(self):
        s = pd.Series(np.linspace(1, 100, 200))
        self.assertGreater(ind.rsi(s).iloc[-1], 99)
        self.assertAlmostEqual(ind.ema(pd.Series([5.0] * 50), 10).iloc[-1], 5.0)

    def test_efficiency_ratio(self):
        line = pd.Series(np.arange(100, dtype=float))
        self.assertAlmostEqual(ind.efficiency_ratio(line, 30).iloc[-1], 1.0)
        zig = pd.Series([1.0, 2.0] * 50)
        self.assertLess(ind.efficiency_ratio(zig, 30).iloc[-1], 0.05)

    def test_no_lookahead(self):
        """Changing future candles must not change any earlier indicator value."""
        df = synthetic_ohlcv(n=1500, seed=3)
        brain = Brain(cfg())
        a = brain.prepare(df)
        df2 = df.copy()
        df2.iloc[1000:, :] = df2.iloc[1000:, :] * 3.0
        b = brain.prepare(df2)
        cols = [c for c in a.columns if c not in ("regime_vol_pct",)]
        pd.testing.assert_frame_equal(a.iloc[:1000][cols], b.iloc[:1000][cols])


class TestRiskGuard(unittest.TestCase):
    def setUp(self):
        self.g = RiskGuard(DEFAULT_CONFIG["risk"], 1000)
        self.g.on_bar(1000, "2026-01-01")

    def test_sizing_respects_risk_and_cap(self):
        a = self.g.approve_buy("BTC/USDT", 100, 100, 98, 1000, 1000)
        self.assertTrue(a.ok)
        # 1.5% of 1000 = 15 risk / 2 per unit = 7.5 units, but cap 25% = 2.5 units
        self.assertAlmostEqual(a.qty, 2.5)
        a = self.g.approve_buy("BTC/USDT", 100, 100, 80, 1000, 1000)
        self.assertAlmostEqual(a.qty, 0.75)  # risk-limited: 1.5% of 1000 = 15 / 20

    def test_rejections(self):
        self.assertFalse(self.g.approve_buy("DOGE/USDT", 100, 100, 98, 1000, 1000).ok)
        self.assertFalse(self.g.approve_buy("BTC/USDT", 110, 100, 98, 1000, 1000).ok)  # sanity
        self.assertFalse(self.g.approve_buy("BTC/USDT", 100, 100, None, 1000, 1000).ok)  # no stop
        self.assertFalse(self.g.approve_buy("BTC/USDT", 100, 100, 101, 1000, 1000).ok)  # bad stop

    def test_daily_loss_and_drawdown(self):
        self.g.on_bar(965, "2026-01-01")
        self.assertIn("daily loss", self.g.approve_buy("BTC/USDT", 100, 100, 98, 965, 965).reason)
        self.g.on_bar(965, "2026-01-02")  # new day resets the daily halt
        self.assertTrue(self.g.approve_buy("BTC/USDT", 100, 100, 98, 965, 965).ok)
        self.g.on_bar(840, "2026-01-03")  # -16% from peak
        self.assertTrue(self.g.stopped)
        self.g.on_bar(840, "2026-01-04")
        self.assertFalse(self.g.approve_buy("BTC/USDT", 100, 100, 98, 840, 840).ok)
        self.g.resume(840)
        self.assertTrue(self.g.approve_buy("BTC/USDT", 100, 100, 98, 840, 840).ok)

    def test_max_trades_and_kill(self):
        for _ in range(6):
            self.g.record_trade()
        self.assertFalse(self.g.approve_buy("BTC/USDT", 100, 100, 98, 1000, 1000).ok)
        g = RiskGuard(DEFAULT_CONFIG["risk"], 1000)
        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "STOP"), "w").close()
            self.assertTrue(g.check_kill_file(d))
        self.assertFalse(g.approve_buy("BTC/USDT", 100, 100, 98, 1000, 1000).ok)


class TestBroker(unittest.TestCase):
    def test_fees_and_pnl(self):
        b = PaperBroker(1000, 0.001, 0.0)
        b.buy("BTC/USDT", 1, 100, 90, "trend", "t0")
        self.assertAlmostEqual(b.cash, 1000 - 100 - 0.1)
        f = b.sell("BTC/USDT", 110)
        self.assertAlmostEqual(f.pnl, 110 - 0.11 - 100 - 0.1)

    def test_live_is_locked_by_default(self):
        c = cfg()
        self.assertFalse(live_trading_allowed(c, environ={})[0])
        c["live"] = dict(c["live"], enabled=True)
        self.assertFalse(live_trading_allowed(c, environ={})[0])
        env = {"CONFIRM_LIVE": "YES_I_ACCEPT_THE_RISK"}
        self.assertFalse(live_trading_allowed(c, environ=env)[0])  # still no keys
        self.assertIsInstance(build_broker(cfg()), PaperBroker)
        with self.assertRaises(PermissionError):
            LiveBroker(cfg())


class TestNews(unittest.TestCase):
    def test_mock_analyst(self):
        a = MockAnalyst()
        self.assertEqual(a.analyze(["Major exchange hacked, withdrawals halted"]).risk, "high")
        self.assertEqual(a.analyze(["ETF approved, record inflows, rally"]).mood, "bullish")
        self.assertEqual(a.analyze([]).mood, "neutral")

    def test_one_small_hack_story_does_not_pause_the_market(self):
        a = MockAnalyst()
        calm = ["Bitcoin steady near support"] * 40
        # real screen 2026-12-21: routine "hack", "ban", "fraud" words paused all buys for hours
        self.assertEqual(a.analyze(["Small DeFi protocol hacked for $2m"] + calm).risk, "medium")
        self.assertEqual(a.analyze(["Bank earnings", "Urban mining", "Hackathon winners"]).risk, "low")
        self.assertEqual(a.analyze(["Binance faces new lawsuit"]).risk, "medium")
        self.assertEqual(a.analyze(["Coinbase hacked"]).risk, "high")
        self.assertEqual(a.analyze(["Tether depegs to 0.95"]).risk, "high")
        self.assertEqual(a.analyze(["a hacked", "b exploit", "c fraud"] + calm[:10]).risk, "high")

    def test_claude_analyst_falls_back_to_neutral(self):
        class Broken:
            class beta:
                class messages:
                    @staticmethod
                    def create(**kw):
                        raise RuntimeError("no network")
        v = ClaudeAnalyst(client=Broken()).analyze(["anything"])
        self.assertEqual((v.mood, v.risk), ("neutral", "low"))

    def test_claude_analyst_parses_json(self):
        class Block:
            type = "text"
            text = '{"mood":"bearish","risk":"high","confidence":0.9,"summary":"exchange hack"}'

        class Resp:
            stop_reason = "end_turn"
            content = [Block()]

        class Fake:
            class beta:
                class messages:
                    @staticmethod
                    def create(**kw):
                        assert kw["model"] == "claude-opus-5-5"
                        return Resp()
        v = ClaudeAnalyst(client=Fake()).analyze(["x"])
        self.assertEqual((v.mood, v.risk, v.confidence), ("bearish", "high", 0.9))

    def test_high_risk_news_pauses_buys(self):
        df = synthetic_ohlcv(n=3000, seed=11)
        calm = run_backtest(df, cfg())
        scared = run_backtest(df, cfg(), news_at=lambda ts: NewsView("bearish", "high", 0.9, "hack"))
        self.assertGreater(calm["metrics"]["round_trips"], 0)
        self.assertEqual(scared["metrics"]["round_trips"], 0)


class TestBacktest(unittest.TestCase):
    def test_end_to_end(self):
        res = run_backtest(synthetic_ohlcv(n=4000, seed=5), cfg())
        m = res["metrics"]
        self.assertEqual(m["bars"], 4000)
        self.assertGreater(m["round_trips"], 0)
        for t in res["trades"]:
            self.assertTrue(t["reason"])
        # never more than 25% of equity in a position plus 1% tolerance for price moves
        self.assertLess(m["max_drawdown_pct"], 30)

    def test_fills_happen_after_decision(self):
        """Buys are filled at the NEXT bar's open, never at the signal bar's close."""
        df = synthetic_ohlcv(n=3000, seed=2)
        res = run_backtest(df, cfg(slippage=0.0))
        buys = [t for t in res["trades"] if t["side"] == "buy"]
        self.assertTrue(buys)
        for t in buys[:10]:
            ts = pd.Timestamp(t["ts"])
            self.assertAlmostEqual(t["price"], df.loc[ts, "open"], places=6)


class TestDashboard(unittest.TestCase):
    def test_kill_switch_round_trip(self):
        from http.server import ThreadingHTTPServer
        from agent.dashboard import make_handler
        j = Journal(":memory:")
        srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(j))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/kill", method="POST", data=b"")
            urllib.request.urlopen(req).read()
            self.assertTrue(j.get("control")["kill"])
            # the engine obeys it on the next bar
            c = cfg()
            eng = Engine(c, PaperBroker(1000, 0.001, 0.0), journal=j)
            df = eng.brain.prepare(synthetic_ohlcv(n=300, seed=1))
            for ts, row in df.iterrows():
                eng.execute_pending(ts, float(row["open"]))
                eng.on_bar_close(ts, row)
            self.assertEqual(len(eng.trades), 0)
            self.assertEqual(eng.guard.status, "killed")
            html = urllib.request.urlopen(f"http://127.0.0.1:{port}/").read().decode()
            self.assertIn("Kill switch", html)
            state = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state").read())
            self.assertEqual(state["state"]["status"], "killed")
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()


class TestRound2(unittest.TestCase):
    def test_momentum_strategy_and_cooldown(self):
        c = cfg()
        c["strategies"] = dict(c["strategies"])
        c["strategies"]["momentum"] = dict(c["strategies"]["momentum"], enabled=True)
        c["entry"] = dict(c["entry"], cooldown_bars=24)
        res = run_backtest(synthetic_ohlcv(n=5000, seed=9), c)
        trades = res["trades"]
        self.assertTrue(any(t["strategy"] == "momentum" for t in trades))
        # no buy within 24 bars of the previous exit
        idx = {str(ts): i for i, ts in enumerate(synthetic_ohlcv(n=5000, seed=9).index)}
        last_exit = None
        for t in trades:
            i = idx[t["ts"]]
            if t["side"] == "sell":
                last_exit = i
            elif last_exit is not None:
                self.assertGreaterEqual(i - last_exit, 24)

    def test_disabled_strategy_is_not_built(self):
        self.assertNotIn("momentum", Brain(cfg()).strategies)
