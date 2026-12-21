import math

from .. import indicators as ind
from .base import Signal, Strategy


class Momentum(Strategy):
    """Time-series momentum: buy when the return over `lookback` bars beats a threshold and
    price sits above its long average; exit on an ATR trailing stop or when momentum turns
    negative. Rule shape follows published crypto trend-following work (rate-of-change entry,
    ATR trailing exit)."""
    name = "momentum"

    def prepare(self, df):
        L = self.p["lookback"]
        df[self.col("roc")] = df["close"] / df["close"].shift(L) - 1
        df[self.col("ema")] = ind.ema(df["close"], L)
        df[self.col("atr")] = ind.atr(df, self.p["atr_period"])
        return df

    def entry(self, row):
        roc, e, atr = row[self.col("roc")], row[self.col("ema")], row[self.col("atr")]
        if any(map(math.isnan, (roc, e, atr))):
            return Signal("hold", "momentum: not enough history")
        if roc > self.p["threshold"] and row["close"] > e:
            stop = row["close"] - self.p["atr_mult"] * atr
            return Signal("buy", f"momentum: {self.p['lookback']}-bar return {roc:+.1%} above "
                                 f"{self.p['threshold']:.0%}, price above EMA{self.p['lookback']}",
                          stop=stop, trailing=True)
        return Signal("hold", "momentum: no strong move")

    def exit(self, row, position):
        roc = row[self.col("roc")]
        if roc < 0:
            return Signal("sell", f"momentum: {self.p['lookback']}-bar return turned negative ({roc:+.1%})")
        return Signal("hold", "momentum: still positive")

    def trail(self, row):
        return row["close"] - self.p["atr_mult"] * row[self.col("atr")]
