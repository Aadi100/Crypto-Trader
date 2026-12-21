"""Coin selection: discover every spot market the exchange lists, then keep the liquid ones.

Filters: active spot market, quote currency in the allowed list, not a leveraged token,
not stablecoin-to-stablecoin, 24h volume above a minimum (in account currency), bid/ask spread
below a maximum, and not on your deny list. Ranked by volume; top N kept.
"""
import re
from dataclasses import dataclass

from .exchanges import fetch_tickers_safe
from .fx import STABLES, Converter

LEVERAGED = re.compile(r"(UP|DOWN|BULL|BEAR|[0-9]+L|[0-9]+S)$")


@dataclass
class Market:
    exchange: str
    symbol: str
    base: str
    quote: str
    volume_account: float = 0.0
    spread: float = 0.0

    @property
    def key(self):
        return f"{self.exchange}:{self.symbol}"


def discover(ex, exchange_name, cfg, converter: Converter):
    """ex: a ccxt exchange object (or a test double with the same methods)."""
    u = cfg["universe"]
    markets = ex.load_markets()
    quotes = set(u["quote_currencies"]) if u["quote_currencies"] != "*" else None
    deny = set(u.get("deny", []))
    cands = []
    for sym, m in markets.items():
        if not m.get("spot") or m.get("active") is False:
            continue
        base, quote = m.get("base"), m.get("quote")
        if quotes is not None and quote not in quotes:
            continue
        if base in deny or sym in deny or LEVERAGED.search(base or ""):
            continue
        if base in STABLES and quote in STABLES:
            continue
        cands.append(Market(exchange_name, sym, base, quote))
    tickers = fetch_tickers_safe(ex, [c.symbol for c in cands]) if cands else {}
    converter.update({s: t.get("last") for s, t in tickers.items() if t.get("last")})
    keep = []
    for c in cands:
        t = tickers.get(c.symbol) or {}
        bid, ask, last = t.get("bid"), t.get("ask"), t.get("last")
        qv = t.get("quoteVolume")
        if qv is None and t.get("baseVolume") and last:
            qv = t["baseVolume"] * last
        if not (qv and bid and ask and last):
            continue
        try:
            c.volume_account = float(qv) * converter.rate(c.quote)
        except KeyError:
            continue
        c.spread = (ask - bid) / ((ask + bid) / 2)
        if c.volume_account >= u["min_volume"] and c.spread <= u["max_spread"]:
            keep.append(c)
    keep.sort(key=lambda c: c.volume_account, reverse=True)
    return keep


def build_universe(exchanges: dict, cfg, converter: Converter):
    """exchanges: {"binance": ccxt_obj, ...}. Same coin on two exchanges: keep the busier one."""
    best = {}
    for name, ex in exchanges.items():
        for m in discover(ex, name, cfg, converter):
            k = (m.base, m.quote)
            if k not in best or m.volume_account > best[k].volume_account:
                best[k] = m
    out = sorted(best.values(), key=lambda m: m.volume_account, reverse=True)
    one_per_coin = cfg["universe"].get("one_pair_per_coin", True)
    if one_per_coin:
        seen, uniq = set(), []
        for m in out:
            if m.base not in seen:
                seen.add(m.base)
                uniq.append(m)
        out = uniq
    return out[: cfg["universe"]["top_n"]]
