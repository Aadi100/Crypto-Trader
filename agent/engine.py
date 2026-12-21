"""One engine for backtest, paper and live: decide at bar close, fill at the next price."""
from .brain import Brain, Decision
from .news import NEUTRAL
from .risk import RiskGuard


class Engine:
    def __init__(self, config, broker, journal=None, brain=None, base_dir="."):
        self.cfg = config
        self.symbol = config["symbol"]
        self.broker = broker
        self.journal = journal
        self.brain = brain or Brain(config)
        self.guard = RiskGuard(config["risk"], broker.cash)
        self.base_dir = base_dir
        self.pending = None           # Decision waiting for the next price
        self.last_close = None
        self.last_decision = None
        self.trades, self.blocked, self.curve = [], [], []
        self.bars_since_exit = None
        self.alerts = None

    # ---- helpers -------------------------------------------------------------
    @property
    def position(self):
        return self.broker.positions.get(self.symbol)

    def equity(self, price):
        return self.broker.equity({self.symbol: price})

    def _log_trade(self, ts, fill, strategy, reason):
        rec = dict(ts=str(ts), side=fill.side, qty=fill.qty, price=fill.price, fee=fill.fee,
                   pnl=fill.pnl, strategy=strategy, reason=reason)
        self.trades.append(rec)
        if self.journal:
            self.journal.trade(ts, self.broker.mode, fill, strategy, reason)
        if self.alerts:
            self.alerts.trade(self.broker.mode, fill, strategy, reason)

    def _log_block(self, ts, reason):
        self.blocked.append(dict(ts=str(ts), reason=reason))
        if self.journal:
            self.journal.block(ts, self.symbol, reason)

    def _sell(self, ts, price, strategy, reason):
        fill = self.broker.sell(self.symbol, price)
        self._log_trade(ts, fill, strategy, reason)
        self.bars_since_exit = 0

    # ---- dashboard controls ------------------------------------------------------
    def apply_controls(self, ts, price):
        self.guard.check_kill_file(self.base_dir)
        if not self.journal:
            return
        ctl = self.journal.get("control", {}) or {}
        changed = False
        if ctl.get("kill"):
            self.guard.killed = True
        if ctl.get("resume"):
            self.guard.resume(self.equity(price))
            ctl["resume"] = ctl["kill"] = False
            changed = True
        if ctl.get("close_all"):
            if self.position:
                self._sell(ts, price, self.position.strategy, "manual: close all from dashboard")
            ctl["close_all"] = False
            changed = True
        if changed:
            self.journal.set("control", ctl)

    # ---- the two events --------------------------------------------------------------
    def execute_pending(self, ts, price):
        """Fill the order decided at the previous close at this price (next open)."""
        d, self.pending = self.pending, None
        if d is None:
            return
        if d.action == "sell" and self.position:
            self._sell(ts, price, d.strategy, d.reason)
        elif d.action == "buy" and not self.position:
            eq = self.equity(price)
            ok = self.guard.approve_buy(self.symbol, price, self.last_close or price, d.stop, eq,
                                        self.broker.cash, d.size_mult * self.guard.size_scale(eq))
            if not ok.ok:
                self._log_block(ts, f"{d.strategy} buy refused: {ok.reason}")
                return
            fill = self.broker.buy(self.symbol, ok.qty, price, d.stop, d.strategy, ts, d.trailing)
            self.guard.record_trade()
            self._log_trade(ts, fill, d.strategy, f"{d.reason}; {ok.reason}; stop {d.stop:.2f}")

    def on_bar_close(self, ts, row, news=NEUTRAL):
        price = float(row["close"])
        self.apply_controls(ts, price)

        # stop-loss inside the bar (fills at the stop, or at the open if it gapped through)
        pos = self.position
        if pos and row["low"] <= pos.stop:
            px = min(pos.stop, float(row["open"]))
            self._sell(ts, px, pos.strategy, f"stop-loss hit at {pos.stop:.2f}")
            self.pending = None
        elif pos:
            pos.stop = self.brain.trail_stop(row, pos)

        eq = self.equity(price)
        self.guard.on_bar(eq, str(ts)[:10])
        if self.alerts:
            self.alerts.status(self.guard.status, eq)
        self.curve.append((str(ts), eq))
        if self.journal:
            self.journal.equity(ts, eq)

        if self.guard.killed:
            self.pending = None
            self.last_decision = Decision("hold", "-", "kill switch on")
        else:
            d = self.brain.decide(row, self.position, news, self.bars_since_exit)
            self.last_decision = d
            if d.action in ("buy", "sell"):
                self.pending = d
        self.last_close = price
        if self.bars_since_exit is not None:
            self.bars_since_exit += 1
        if self.journal:
            self.publish_state(ts, price, news)

    def publish_state(self, ts, price, news):
        pos = self.position
        self.journal.set("state", {
            "ts": str(ts), "mode": self.broker.mode, "symbol": self.symbol, "price": price,
            "equity": self.equity(price), "cash": self.broker.cash,
            "start_equity": self.cfg["starting_cash"], "peak": self.guard.peak,
            "day_start_equity": self.guard.day_start_equity, "status": self.guard.status,
            "position": None if not pos else {"qty": pos.qty, "entry": pos.entry, "stop": pos.stop,
                                              "strategy": pos.strategy, "since": pos.opened_at},
            "last_decision": None if not self.last_decision else {
                "action": self.last_decision.action, "strategy": self.last_decision.strategy,
                "reason": self.last_decision.reason},
            "news": news.to_dict(),
        })
