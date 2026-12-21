"""The decision maker: regime picks the strategy, news can only add caution."""
from dataclasses import dataclass
from typing import Optional

from . import regime as rg
from .news import NewsView, NEUTRAL
from .strategies import build_strategies


@dataclass
class Decision:
    action: str                      # buy | sell | hold
    strategy: str
    reason: str
    stop: Optional[float] = None
    trailing: bool = False
    size_mult: float = 1.0
    regime: str = "unknown"


class Brain:
    def __init__(self, config):
        self.cfg = config
        self.strategies = build_strategies(config)

    def prepare(self, df):
        df = df.copy()
        for s in self.strategies.values():
            df = s.prepare(df)
        n = self.cfg.get("portfolio", {}).get("market_filter_ema", 200)
        from .indicators import ema
        df["mkt_ema"] = ema(df["close"], n)
        if self.cfg.get("scan", {}).get("enabled"):
            from . import scan
            df = scan.prepare(df, self.cfg)
        return rg.prepare(df, self.cfg["regime"])

    def decide(self, row, position=None, news: NewsView = NEUTRAL, bars_since_exit=None) -> Decision:
        regime, high_vol = rg.classify(row, self.cfg["regime"])
        tag = f"[regime {regime}{', high vol' if high_vol else ''}; news {news.mood}/{news.risk}]"

        # 1) Open position: only the strategy that opened it decides the exit.
        if position is not None:
            strat = self.strategies[position.strategy]
            sig = strat.exit(row, position)
            if sig.action == "sell":
                return Decision("sell", strat.name, f"{sig.reason} {tag}", regime=regime)
            return Decision("hold", strat.name, f"{sig.reason} {tag}", regime=regime)

        # 2) No position: caution filters first.
        ncfg = self.cfg["news"]
        if ncfg.get("pause_on_high_risk", True) and news.risk == "high":
            return Decision("hold", "-", f"news risk high, buys paused: {news.summary} {tag}", regime=regime)
        if high_vol:
            return Decision("hold", "-", f"volatility brake {tag}", regime=regime)
        cool = self.cfg.get("entry", {}).get("cooldown_bars", 0)
        if cool and bars_since_exit is not None and bars_since_exit < cool:
            return Decision("hold", "-", f"cooldown: {bars_since_exit}/{cool} bars since last exit {tag}",
                            regime=regime)

        size_mult = 1.0
        if news.mood == "bearish" and news.confidence >= ncfg.get("bearish_min_confidence", 0.6):
            size_mult = ncfg.get("bearish_size_mult", 0.5)

        # 3) Regime chooses who may trade.
        e = self.cfg.get("entry", {})
        candidates = {"trend": e.get("trend_regime_strategies", ["trend"]),
                      "range": e.get("range_regime_strategies", ["meanrev"])}.get(regime, [])
        if regime == "mixed":
            sigs = {n: s.entry(row) for n, s in self.strategies.items()}
            if sigs and all(sig.action == "buy" for sig in sigs.values()):
                best = max(sigs.items(), key=lambda kv: kv[1].stop or 0)
                return Decision("buy", best[0], f"all strategies agree: {best[1].reason} {tag}",
                                best[1].stop, best[1].trailing, size_mult, regime)
            return Decision("hold", "-", f"mixed regime, no agreement {tag}", regime=regime)
        for name in candidates:
            if name not in self.strategies:
                continue
            sig = self.strategies[name].entry(row)
            if sig.action == "buy":
                note = f" (size x{size_mult} on bearish news)" if size_mult < 1 else ""
                return Decision("buy", name, f"{sig.reason}{note} {tag}", sig.stop, sig.trailing,
                                size_mult, regime)
        return Decision("hold", "-", f"no entry {tag}", regime=regime)

    def trail_stop(self, row, position):
        s = self.strategies.get(position.strategy)
        if position.trailing and hasattr(s, "trail"):
            return max(position.stop, s.trail(row))
        return position.stop
