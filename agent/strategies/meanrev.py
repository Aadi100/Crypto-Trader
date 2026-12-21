import math

from .. import indicators as ind
from .base import Signal, Strategy


class MeanReversion(Strategy):
    """Buy an oversold dip below the lower Bollinger band; sell back at the middle band."""
    name = "meanrev"

    def prepare(self, df):
        lo, mid, hi = ind.bollinger(df["close"], self.p["bb_period"], self.p["bb_std"])
        df[self.col("lower")], df[self.col("mid")] = lo, mid
        df[self.col("rsi")] = ind.rsi(df["close"], self.p["rsi_period"])
        df[self.col("atr")] = ind.atr(df, self.p["atr_period"])
        return df

    def entry(self, row):
        lo, r, atr = row[self.col("lower")], row[self.col("rsi")], row[self.col("atr")]
        if any(map(math.isnan, (lo, r, atr))):
            return Signal("hold", "meanrev: not enough history")
        if row["close"] < lo and r < self.p["rsi_buy"]:
            stop = row["close"] - self.p["atr_mult"] * atr
            return Signal("buy", f"meanrev: close {row['close']:.2f} under lower band {lo:.2f}, "
                                 f"RSI {r:.1f} oversold", stop=stop)
        return Signal("hold", "meanrev: no oversold dip")

    def exit(self, row, position):
        mid, r = row[self.col("mid")], row[self.col("rsi")]
        if row["close"] >= mid:
            return Signal("sell", f"meanrev: back to middle band {mid:.2f}")
        if r > self.p["rsi_exit"]:
            return Signal("sell", f"meanrev: RSI {r:.1f} recovered")
        return Signal("hold", "meanrev: waiting for bounce")
