"""Brokers share one interface, so paper and live run the same agent code."""
import os
from dataclasses import dataclass, field

from .config import live_trading_allowed


@dataclass
class Position:
    symbol: str
    qty: float
    entry: float
    stop: float
    strategy: str
    opened_at: str
    trailing: bool = False
    fees: float = 0.0


@dataclass
class Fill:
    side: str
    symbol: str
    qty: float
    price: float
    fee: float
    pnl: float = 0.0


class PaperBroker:
    """Simulated money with fees and slippage. Default broker."""
    mode = "paper"

    def __init__(self, cash: float, fee_rate: float, slippage: float):
        self.cash = cash
        self.fee_rate = fee_rate
        self.slippage = slippage
        self.positions = {}

    def equity(self, prices: dict) -> float:
        return self.cash + sum(p.qty * prices.get(s, p.entry) for s, p in self.positions.items())

    def buy(self, symbol, qty, price, stop, strategy, ts, trailing=False) -> Fill:
        px = price * (1 + self.slippage)
        cost = qty * px
        fee = cost * self.fee_rate
        if cost + fee > self.cash:
            qty = self.cash / (px * (1 + self.fee_rate))
            cost, fee = qty * px, qty * px * self.fee_rate
        self.cash -= cost + fee
        self.positions[symbol] = Position(symbol, qty, px, stop, strategy, str(ts), trailing, fee)
        return Fill("buy", symbol, qty, px, fee)

    def sell(self, symbol, price) -> Fill:
        pos = self.positions.pop(symbol)
        px = price * (1 - self.slippage)
        gross = pos.qty * px
        fee = gross * self.fee_rate
        self.cash += gross - fee
        pnl = gross - fee - pos.qty * pos.entry - pos.fees
        return Fill("sell", symbol, pos.qty, px, fee, pnl)


class LiveBroker(PaperBroker):
    """Real orders through ccxt. Refuses to exist unless all three live switches are on.

    Not exercised by the tests against a real exchange. Read every line before using it,
    start with a tiny balance, and use an API key that CANNOT withdraw.
    """
    mode = "live"

    def __init__(self, config):
        ok, why = live_trading_allowed(config)
        if not ok:
            raise PermissionError(f"live trading locked: {why}")
        import ccxt
        live = config["live"]
        self.ex = getattr(ccxt, config["exchange"])({
            "apiKey": os.environ[live["api_key_env"]],
            "secret": os.environ[live["api_secret_env"]],
            "enableRateLimit": True,
        })
        self.ex.load_markets()
        quote = config["symbol"].split("/")[1]
        bal = self.ex.fetch_balance()
        super().__init__(float(bal["free"].get(quote, 0.0)), config["fee_rate"], 0.0)

    def buy(self, symbol, qty, price, stop, strategy, ts, trailing=False) -> Fill:
        qty = float(self.ex.amount_to_precision(symbol, qty))
        order = self.ex.create_order(symbol, "market", "buy", qty)
        filled = float(order.get("filled") or qty)
        avg = float(order.get("average") or price)
        fee = float((order.get("fee") or {}).get("cost") or filled * avg * self.fee_rate)
        self.cash -= filled * avg + fee
        self.positions[symbol] = Position(symbol, filled, avg, stop, strategy, str(ts), trailing, fee)
        return Fill("buy", symbol, filled, avg, fee)

    def sell(self, symbol, price) -> Fill:
        pos = self.positions[symbol]
        qty = float(self.ex.amount_to_precision(symbol, pos.qty))
        order = self.ex.create_order(symbol, "market", "sell", qty)
        self.positions.pop(symbol)
        avg = float(order.get("average") or price)
        fee = float((order.get("fee") or {}).get("cost") or qty * avg * self.fee_rate)
        self.cash += qty * avg - fee
        return Fill("sell", symbol, qty, avg, fee, qty * avg - fee - pos.qty * pos.entry - pos.fees)


def build_broker(config):
    ok, _ = live_trading_allowed(config)
    if ok:
        return LiveBroker(config)
    return PaperBroker(config["starting_cash"], config["fee_rate"], config["slippage"])
