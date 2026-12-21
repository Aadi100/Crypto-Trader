"""Hard limits in plain code. Nothing else in the agent can change them at run time."""
import os
from dataclasses import dataclass


@dataclass
class Approval:
    ok: bool
    qty: float = 0.0
    reason: str = ""


class RiskGuard:
    def __init__(self, cfg: dict, starting_equity: float):
        self.c = dict(cfg)
        self.peak = starting_equity
        self.day = None
        self.day_start_equity = starting_equity
        self.trades_today = 0
        self.day_halted = False
        self.stopped = False          # drawdown stop: needs manual resume
        self.stop_reason = ""
        self.stopped_on = None
        self.stops = []               # (day stopped, day resumed or None)
        self.killed = False           # kill switch

    # --- state updates -------------------------------------------------------
    def on_bar(self, equity: float, day_key) -> None:
        if day_key != self.day:
            self.day = day_key
            self.day_start_equity = equity
            self.trades_today = 0
            self.day_halted = False
        self.peak = max(self.peak, equity)
        dd = 1 - equity / self.peak if self.peak > 0 else 0
        if not self.stopped and dd >= self.c["max_drawdown"]:
            self.stopped = True
            self.stopped_on = day_key
            self.stops.append([day_key, None])
            self.stop_reason = f"drawdown {dd:.1%} >= limit {self.c['max_drawdown']:.0%}"
        wait = self.c.get("auto_resume_days")
        if self.stopped and wait and self.stopped_on and day_key != self.stopped_on:
            from datetime import date
            try:
                gap = (date.fromisoformat(day_key) - date.fromisoformat(self.stopped_on)).days
            except ValueError:
                gap = 0
            if gap >= wait:
                self.stops[-1][1] = day_key
                self.stopped, self.stop_reason, self.stopped_on = False, "", None
                self.peak = equity
        day_pnl = equity / self.day_start_equity - 1 if self.day_start_equity > 0 else 0
        if not self.day_halted and day_pnl <= -self.c["daily_loss_limit"]:
            self.day_halted = True

    def check_kill_file(self, base_dir="."):
        if os.path.exists(os.path.join(base_dir, self.c.get("kill_file", "STOP"))):
            self.killed = True
        return self.killed

    def resume(self, equity: float):
        """Manual resume after a drawdown stop or kill: resets the peak to today's equity."""
        self.killed = False
        self.stopped = False
        self.stop_reason = ""
        self.peak = equity

    @property
    def status(self):
        if self.killed:
            return "killed"
        if self.stopped:
            return "stopped: " + self.stop_reason
        if self.day_halted:
            return "paused for today: daily loss limit"
        return "running"

    # --- order checks ----------------------------------------------------------
    def approve_buy(self, symbol, price, last_price, stop, equity, cash, size_mult=1.0,
                    max_position_pct=None, min_order=None) -> Approval:
        c = self.c
        cap_pct = c["max_position_pct"] if max_position_pct is None else max_position_pct
        if self.killed:
            return Approval(False, reason="kill switch is on")
        if self.stopped:
            return Approval(False, reason=self.stop_reason)
        if self.day_halted:
            return Approval(False, reason=f"daily loss limit {c['daily_loss_limit']:.0%} hit")
        if c["allowed_symbols"] != "*" and symbol not in c["allowed_symbols"]:
            return Approval(False, reason=f"{symbol} not in allowed list")
        if self.trades_today >= c["max_trades_per_day"]:
            return Approval(False, reason=f"max {c['max_trades_per_day']} trades today")
        if last_price <= 0 or abs(price / last_price - 1) > c["price_tolerance"]:
            return Approval(False, reason="price sanity check failed")
        if stop is None or stop >= price or stop <= 0:
            return Approval(False, reason="no valid stop-loss")
        risk_cash = equity * c["risk_per_trade"] * size_mult
        qty_risk = risk_cash / (price - stop)
        qty_cap = equity * cap_pct * size_mult / price
        qty_cash = cash * 0.98 / price
        qty = min(qty_risk, qty_cap, qty_cash)
        if qty * price < (c.get("min_order_value", 10) if min_order is None else min_order):
            return Approval(False, reason="order below minimum size")
        why = "risk" if qty == qty_risk else "max position" if qty == qty_cap else "cash"
        return Approval(True, qty, f"sized by {why} limit")

    def size_scale(self, equity: float) -> float:
        """Drawdown scaling: full size at the peak, shrinking linearly toward dd_floor as the drop
        from peak approaches the max_drawdown stop."""
        if not self.c.get("dd_scaling") or self.peak <= 0:
            return 1.0
        dd = max(0.0, 1 - equity / self.peak)
        return max(self.c.get("dd_floor", 0.25), 1 - dd / self.c["max_drawdown"])

    def record_trade(self):
        self.trades_today += 1
