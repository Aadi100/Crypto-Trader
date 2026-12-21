"""Many coins, many quote currencies, several exchanges, one account.

Positions are keyed "exchange:BASE/QUOTE". Prices and stops stay in each pair's quote currency;
cash, equity and risk limits are in the account currency (default USDT), converted with live
exchange prices. Paper trading values a BTC- or EUR-quoted trade as if the quote currency were
bought at the current rate; live trading in v3 supports pairs quoted in the account currency.
"""
import math
from dataclasses import dataclass

import pandas as pd

from .brain import Brain, Decision
from .fx import Converter
from .news import NEUTRAL
from .risk import RiskGuard

MAJORS = {"BTC", "ETH"}


@dataclass
class PPosition:
    key: str
    quote: str
    qty: float
    entry: float          # quote units
    entry_rate: float     # account units per quote unit at entry
    stop: float           # quote units
    strategy: str
    opened_at: str
    trailing: bool = False
    fees: float = 0.0     # account units


@dataclass
class PFill:
    side: str
    symbol: str
    qty: float
    price: float
    fee: float
    pnl: float = 0.0


class PortfolioBroker:
    mode = "paper"

    def __init__(self, cash, fee_rate, slippage):
        self.cash = cash
        self.fee_rate = fee_rate
        self.slippage = slippage
        self.positions = {}

    def value(self, key, price, rate):
        return self.positions[key].qty * price * rate

    def buy(self, key, quote, qty, price, rate, stop, strategy, ts, trailing=False):
        px = price * (1 + self.slippage)
        cost = qty * px * rate
        fee = cost * self.fee_rate
        if cost + fee > self.cash:
            qty = self.cash / (px * rate * (1 + self.fee_rate))
            cost, fee = qty * px * rate, qty * px * rate * self.fee_rate
        self.cash -= cost + fee
        self.positions[key] = PPosition(key, quote, qty, px, rate, stop, strategy, str(ts), trailing, fee)
        return PFill("buy", key, qty, px, fee)

    def sell(self, key, price, rate):
        pos = self.positions.pop(key)
        px = price * (1 - self.slippage)
        gross = pos.qty * px * rate
        fee = gross * self.fee_rate
        self.cash += gross - fee
        pnl = gross - fee - pos.qty * pos.entry * pos.entry_rate - pos.fees
        return PFill("sell", key, pos.qty, px, fee, pnl)


class PortfolioEngine:
    def __init__(self, cfg, markets, journal=None, brain=None, converter=None):
        """markets: list of universe.Market (or objects with key, symbol, base, quote), in rank order."""
        self.cfg = cfg
        self.markets = {m.key: m for m in markets}
        self.rank = {m.key: i for i, m in enumerate(markets)}
        self.journal = journal
        self.brain = brain or Brain(cfg)
        self.conv = converter or Converter(cfg["account_currency"], manual_rates=cfg.get("fx_rates"))
        self.broker = PortfolioBroker(cfg["starting_cash"], cfg["fee_rate"], cfg["slippage"])
        self.guard = RiskGuard(dict(cfg["risk"], allowed_symbols="*"), cfg["starting_cash"])
        self.pcfg = cfg["portfolio"]
        self.pending, self.last_close, self.bars_since_exit = {}, {}, {}
        self.returns = {}     # key -> pd.Series of close-to-close returns (for correlation)
        self.trades, self.blocked, self.curve = [], [], []
        self.last_decisions = {}
        self.market_ok = True
        self.market_info = None
        self.last_vol = {}
        self.alerts = None
        self.scan_day, self.watchlist, self.scan_table = None, None, []
        self.coin_news = {}          # base coin -> scraped news view (agent/scraper.py)
        stable = {"USDT", "USDC", "FDUSD", "USD", "BUSD", "DAI"}
        self.market_key = next((m.key for m in markets if m.base == "BTC" and m.quote in stable), None)

    # ---- helpers ------------------------------------------------------------
    def rate(self, quote):
        try:
            return self.conv.rate(quote)
        except KeyError:
            return float("nan")

    def equity(self):
        eq = self.broker.cash
        for k, p in self.broker.positions.items():
            px = self.last_close.get(k, p.entry)
            r = self.rate(p.quote)
            eq += p.qty * px * (r if not math.isnan(r) else p.entry_rate)
        return eq

    def exposure(self):
        return self.equity() - self.broker.cash

    def _log(self, ts, fill, strategy, reason):
        self.trades.append(dict(ts=str(ts), symbol=fill.symbol, side=fill.side, qty=fill.qty,
                                price=fill.price, fee=fill.fee, pnl=fill.pnl, strategy=strategy,
                                reason=reason))
        if self.journal:
            self.journal.trade(ts, self.broker.mode, fill, strategy, reason)
        if self.alerts:
            self.alerts.trade(self.broker.mode, fill, strategy, reason)

    def _block(self, ts, key, reason):
        self.blocked.append(dict(ts=str(ts), symbol=key, reason=reason))
        if self.journal:
            self.journal.block(ts, key, reason)

    def _sell(self, ts, key, price, strategy, reason):
        pos = self.broker.positions[key]
        fill = self.broker.sell(key, price, self.rate(pos.quote))
        self._log(ts, fill, strategy, reason)
        self.bars_since_exit[key] = 0

    def vol_scale(self, key):
        """Volatility targeting: a wild coin gets a smaller position than a calm one."""
        target = self.cfg["risk"].get("vol_target")
        v = self.last_vol.get(key, float("nan"))
        if not target or not (v == v) or v <= 0:
            return 1.0
        from .backtest import BARS_PER_YEAR
        yearly = v * math.sqrt(BARS_PER_YEAR.get(self.cfg["timeframe"], 24 * 365))
        return min(self.cfg["risk"].get("vol_max_boost", 1.0), target / yearly)

    def max_correlation(self, key, ts):
        """Highest correlation of `key`'s recent returns with any coin we hold."""
        n = self.pcfg["corr_window"]
        a = self.returns.get(key)
        if a is None:
            return None, None
        a = a.loc[:ts].tail(n)
        best, who = None, None
        for k in self.broker.positions:
            b = self.returns.get(k)
            if b is None or k == key:
                continue
            j = pd.concat([a, b.loc[:ts].tail(n)], axis=1, join="inner").dropna()
            if len(j) < n // 2:
                continue
            c = float(j.iloc[:, 0].corr(j.iloc[:, 1]))
            if best is None or c > best:
                best, who = c, k
        return best, who

    # ---- controls -------------------------------------------------------------
    def apply_controls(self, ts):
        self.guard.check_kill_file(".")
        if not self.journal:
            return
        ctl = self.journal.get("control", {}) or {}
        changed = False
        if ctl.get("kill"):
            self.guard.killed = True
        if ctl.get("resume"):
            self.guard.resume(self.equity())
            ctl["resume"] = ctl["kill"] = False
            changed = True
        if ctl.get("close_all"):
            for k in list(self.broker.positions):
                self._sell(ts, k, self.last_close.get(k, self.broker.positions[k].entry),
                           self.broker.positions[k].strategy, "manual: close all from dashboard")
            ctl["close_all"] = False
            changed = True
        if changed:
            self.journal.set("control", ctl)

    # ---- one time step for every coin that has a candle -----------------------------
    def step(self, ts, rows: dict, news=NEUTRAL, fill_prices=None):
        """rows: key -> candle dict with indicator columns. fill_prices: key -> price for
        pending orders (backtest: this candle's open)."""
        # 1) prices for currency conversion come from this candle's opens, then closes
        self.conv.update({self.markets[k].symbol: r["open"] for k, r in rows.items()})
        for k, r in rows.items():
            self._execute_pending(ts, k, (fill_prices or {}).get(k, r["open"]))
        self.conv.update({self.markets[k].symbol: r["close"] for k, r in rows.items()})

        # 2) stops and trailing stops
        for k, r in rows.items():
            pos = self.broker.positions.get(k)
            if pos and r["low"] <= pos.stop:
                self._sell(ts, k, min(pos.stop, r["open"]), pos.strategy, f"stop-loss hit at {pos.stop:.6g}")
                self.pending.pop(k, None)
            elif pos:
                pos.stop = self.brain.trail_stop(r, pos)
            self.last_close[k] = float(r["close"])
            self.last_vol[k] = float(r.get("regime_vol", float("nan")))

        # 3) account-level limits
        eq = self.equity()
        self.guard.on_bar(eq, str(ts)[:10])
        if self.alerts:
            self.alerts.status(self.guard.status, eq)
        self.curve.append((str(ts), eq))
        if self.journal:
            self.journal.equity(ts, eq)
        self.apply_controls(ts)

        # 4) daily scan: once per day, pick the coins that may be bought today
        if self.cfg.get("scan", {}).get("enabled") and str(ts)[:10] != self.scan_day:
            from . import scan
            self.watchlist, self.scan_table = scan.pick(rows, self.cfg)
            self.scan_day = str(ts)[:10]

        # 5) market filter: BTC above its long average means the whole market may be bought
        if self.market_key in rows:
            r = rows[self.market_key]
            e = r.get("mkt_ema", float("nan"))
            self.market_ok = (not (e == e)) or r["close"] > e
            self.market_info = {"close": float(r["close"]), "ema": float(e) if e == e else None}

        # 5) decisions
        for k, r in sorted(rows.items(), key=lambda kv: self.rank.get(kv[0], 999)):
            if self.guard.killed:
                self.pending.clear()
                break
            d = self.brain.decide(r, self.broker.positions.get(k), news, self.bars_since_exit.get(k))
            self.last_decisions[k] = d
            if d.action in ("buy", "sell"):
                self.pending[k] = d
        for k in rows:
            if k in self.bars_since_exit:
                self.bars_since_exit[k] += 1
        if self.journal:
            self.publish_state(ts, news)

    def _execute_pending(self, ts, k, price):
        d = self.pending.pop(k, None)
        if d is None:
            return
        m = self.markets[k]
        if d.action == "sell" and k in self.broker.positions:
            self._sell(ts, k, price, d.strategy, d.reason)
            return
        if d.action != "buy" or k in self.broker.positions:
            return
        p = self.pcfg
        if p.get("market_filter") and not self.market_ok:
            return self._block(ts, k, f"{d.strategy} buy refused: market filter, BTC below its "
                                      f"{p.get('market_filter_ema', 200)}-candle average")
        if p.get("strategies") and d.strategy not in p["strategies"]:
            return
        if self.watchlist is not None and k not in self.watchlist:
            return self._block(ts, k, f"{d.strategy} buy refused: not on today's watchlist")
        scfg = self.cfg.get("news", {}).get("scraper", {}) or {}
        cv = self.coin_news.get(m.base) if scfg.get("per_coin_block", True) else None
        if cv and cv.get("risk") == "high":
            return self._block(ts, k, f"{d.strategy} buy refused: high-risk news for {m.base}: "
                                      f"{str(cv.get('risk_headline') or '')[:120]}")
        rate = self.rate(m.quote)
        if math.isnan(rate):
            return self._block(ts, k, f"no price to convert {m.quote} to {self.cfg['account_currency']}")
        if len(self.broker.positions) >= p["max_positions"]:
            return self._block(ts, k, f"{d.strategy} buy refused: already {p['max_positions']} positions")
        eq = self.equity()
        room = p["max_total_exposure"] * eq - self.exposure()
        if room <= 0:
            return self._block(ts, k, f"{d.strategy} buy refused: total exposure limit "
                                      f"{p['max_total_exposure']:.0%} reached")
        corr, who = self.max_correlation(k, ts)
        if corr is not None and corr > p["max_correlation"]:
            return self._block(ts, k, f"{d.strategy} buy refused: moves with {who} "
                                      f"(correlation {corr:.2f} > {p['max_correlation']})")
        cap = p["major_coin_cap"] if m.base in MAJORS else p["per_coin_cap"]
        mult = d.size_mult * self.guard.size_scale(eq) * self.vol_scale(k)
        ok = self.guard.approve_buy(k, price, self.last_close.get(k, price), d.stop, eq / rate,
                                    min(self.broker.cash, room) / rate, mult,
                                    max_position_pct=cap,
                                    min_order=self.cfg["risk"].get("min_order_value", 10) / rate)
        if not ok.ok:
            return self._block(ts, k, f"{d.strategy} buy refused: {ok.reason}")
        fill = self.broker.buy(k, m.quote, ok.qty, price, rate, d.stop, d.strategy, ts, d.trailing)
        self.guard.record_trade()
        self._log(ts, fill, d.strategy, f"{d.reason}; {ok.reason}; stop {d.stop:.6g} {m.quote}")

    def publish_state(self, ts, news):
        eq = self.equity()
        pos = []
        for k, p in self.broker.positions.items():
            px = self.last_close.get(k, p.entry)
            r = self.rate(p.quote)
            pos.append({"symbol": k, "qty": p.qty, "entry": p.entry, "price": px, "stop": p.stop,
                        "quote": p.quote, "value": p.qty * px * (r if not math.isnan(r) else p.entry_rate),
                        "strategy": p.strategy, "since": p.opened_at})
        self.journal.set("state", {
            "ts": str(ts), "mode": self.broker.mode, "account_currency": self.cfg["account_currency"],
            "equity": eq, "cash": self.broker.cash, "start_equity": self.cfg["starting_cash"],
            "peak": self.guard.peak, "day_start_equity": self.guard.day_start_equity,
            "status": self.guard.status, "positions": pos, "universe": list(self.markets),
            "exposure_pct": 100 * (eq - self.broker.cash) / eq if eq else 0,
            "display": self.conv.display(eq), "news": news.to_dict(),
            "watchlist": self.scan_table[:15],
            "timeframe": self.cfg["timeframe"],
            "market": {"filter_on": bool(self.pcfg.get("market_filter")), "ok": self.market_ok,
                       "ema_len": self.pcfg.get("market_filter_ema", 500), "symbol": self.market_key,
                       **(self.market_info or {})},
            "coin_news": [v for v in self.coin_news.values() if v.get("risk") == "high"][:10],
            "decisions": {k: {"action": d.action, "strategy": d.strategy, "reason": d.reason}
                          for k, d in list(self.last_decisions.items())[:40]},
        })


# ---- backtest --------------------------------------------------------------------

def run_portfolio_backtest(market_data: dict, markets, cfg, rate_series=None, journal=None, news_at=None):
    """market_data: key -> OHLCV DataFrame. rate_series: {"EUR/USDT": close Series} for currencies
    that are only used for conversion."""
    brain = Brain(cfg)
    eng = PortfolioEngine(cfg, markets, journal=journal, brain=brain)
    prepared = {k: brain.prepare(df) for k, df in market_data.items()}
    for k, df in prepared.items():
        eng.returns[k] = df["close"].pct_change()
    rows = {k: df.to_dict("index") for k, df in prepared.items()}
    rates = {p: s.to_dict() for p, s in (rate_series or {}).items()}
    stamps = sorted(set().union(*[set(df.index) for df in prepared.values()]))
    for ts in stamps:
        eng.conv.update({p: d[ts] for p, d in rates.items() if ts in d})
        now = {k: r[ts] for k, r in rows.items() if ts in r}
        eng.step(ts, now, news_at(ts) if news_at else NEUTRAL)
    for k in list(eng.broker.positions):
        eng._sell(stamps[-1], k, eng.last_close[k], eng.broker.positions[k].strategy, "backtest end")
    return {"metrics": portfolio_metrics(eng, prepared, cfg), "trades": eng.trades,
            "blocked": eng.blocked, "curve": eng.curve, "engine": eng}


def portfolio_metrics(eng, prepared, cfg):
    eq = pd.Series([v for _, v in eng.curve], dtype=float)
    rets = eq.pct_change().dropna()
    from .backtest import BARS_PER_YEAR
    bpy = BARS_PER_YEAR.get(cfg["timeframe"], 24 * 365)
    start = cfg["starting_cash"]
    sells = [t for t in eng.trades if t["side"] == "sell"]
    wins = [t["pnl"] for t in sells if t["pnl"] > 0]
    losses = [-t["pnl"] for t in sells if t["pnl"] <= 0]
    per = {}
    for t in sells:
        per.setdefault(t["symbol"], 0.0)
        per[t["symbol"]] += float(t["pnl"])
    bh = [float(df["close"].iloc[-1] / df["close"].iloc[0] - 1) for df in prepared.values()]
    return {
        "coins": len(prepared),
        "final_equity": round(eng.broker.cash, 2),
        "total_return_pct": round(100 * (eng.broker.cash / start - 1), 2),
        "equal_weight_buy_hold_pct": round(100 * sum(bh) / len(bh), 2),
        "max_drawdown_pct": round(100 * float((1 - eq / eq.cummax()).max()), 2),
        "sharpe": round(float(rets.mean() / rets.std() * math.sqrt(bpy)), 2) if rets.std() > 0 else 0.0,
        "round_trips": len(sells),
        "win_rate_pct": round(100 * len(wins) / len(sells), 1) if sells else 0.0,
        "profit_factor": round(sum(wins) / sum(losses), 2) if losses and sum(losses) > 0 else None,
        "fees_paid": round(sum(t["fee"] for t in eng.trades), 2),
        "blocked_orders": len(eng.blocked),
        "drawdown_stops": eng.guard.stops,
        "blocked_by_reason": _count_reasons(eng.blocked),
        "pnl_by_coin": {k: round(v, 2) for k, v in sorted(per.items(), key=lambda kv: kv[1])},
    }


def _count_reasons(blocked):
    out = {}
    for b in blocked:
        r = b["reason"].split("refused: ")[-1].split(" (")[0]
        r = "correlation" if "moves with" in r else r
        r = "max positions" if "positions" in r else r
        r = "market filter" if r.startswith("market filter") else r
        r = "not on watchlist" if "watchlist" in r else r
        out[r] = out.get(r, 0) + 1
    return out
