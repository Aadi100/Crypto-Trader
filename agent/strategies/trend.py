import math

from .. import indicators as ind
from .base import Signal, Strategy


class TrendFollowing(Strategy):
    """Buy while EMA(fast) > EMA(slow) and price is above the fast EMA; trailing ATR stop."""
    name = "trend"

    def prepare(self, df):
        df[self.col("fast")] = ind.ema(df["close"], self.p["fast"])
        df[self.col("slow")] = ind.ema(df["close"], self.p["slow"])
        df[self.col("atr")] = ind.atr(df, self.p["atr_period"])
        below = (df[self.col("fast")] <= df[self.col("slow")]).astype(float)
        k = int(self.p.get("cross_window", 0))
        # 1.0 if the fast EMA was at or below the slow EMA at some point in the last k bars
        df[self.col("recent_cross")] = below.shift(1).rolling(k, min_periods=1).max() if k else 1.0
        return df

    def entry(self, row):
        fast, slow, atr = row[self.col("fast")], row[self.col("slow")], row[self.col("atr")]
        if any(map(math.isnan, (fast, slow, atr))):
            return Signal("hold", "trend: not enough history")
        if fast > slow and row["close"] > fast and row[self.col("recent_cross")] == 1.0:
            stop = row["close"] - self.p["atr_mult"] * atr
            return Signal("buy", f"trend: EMA{self.p['fast']} {fast:.2f} above EMA{self.p['slow']} "
                                 f"{slow:.2f}, price above both", stop=stop, trailing=True)
        return Signal("hold", "trend: no uptrend")

    def exit(self, row, position):
        fast, slow = row[self.col("fast")], row[self.col("slow")]
        if fast < slow:
            return Signal("sell", f"trend: EMA{self.p['fast']} crossed below EMA{self.p['slow']}")
        return Signal("hold", "trend: uptrend intact")

    def trail(self, row):
        return row["close"] - self.p["atr_mult"] * row[self.col("atr")]
