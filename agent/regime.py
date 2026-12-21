"""Market regime: trending, ranging or mixed, plus a high-volatility brake."""
import math

from . import indicators as ind


def prepare(df, p):
    df["regime_er"] = ind.efficiency_ratio(df["close"], p["er_period"])
    df["regime_vol"] = ind.realized_vol(df["close"], p["vol_period"])
    df["regime_vol_pct"] = ind.rolling_percentile(df["regime_vol"], p["vol_lookback"])
    return df


def classify(row, p):
    er = row["regime_er"]
    if math.isnan(er):
        return "unknown", False
    vp = row["regime_vol_pct"]
    high_vol = (not math.isnan(vp)) and vp > p["vol_pct_max"]
    if er >= p["trend_er"]:
        return "trend", high_vol
    if er <= p["range_er"]:
        return "range", high_vol
    return "mixed", high_vol
