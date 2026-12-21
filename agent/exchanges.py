"""One exchange interface for every exchange.

- Any exchange in the ccxt library works by name (config "exchanges": ["binance", "kraken", ...]).
- Per-exchange fees, price/amount precision, minimum order size and rate limits come from the
  exchange's own market data, so the same agent code fits each venue.
- Exchanges ccxt doesn't cover can be plugged in with register_exchange() by writing a small
  adapter class with the same methods (see PLUGIN_METHODS).
- Decentralized exchanges (Uniswap and similar) need a wallet, gas fees and on-chain signing;
  they are a later option and deliberately not wired in.
"""
import math

PLUGIN_METHODS = ["load_markets", "fetch_tickers", "fetch_ohlcv", "fetch_ticker",
                  "create_order", "fetch_balance", "amount_to_precision", "parse_timeframe"]
_PLUGINS = {}
DERIVATIVE_ONLY = {"binancecoinm", "binanceusdm", "krakenfutures", "kucoinfutures", "dydx",
                   "apex", "polymarket", "derive", "hibachi", "grvt", "extended", "modetrade",
                   "woofipro"}


def register_exchange(name, factory):
    """factory(config) -> object with PLUGIN_METHODS. Lets you add an exchange ccxt lacks."""
    _PLUGINS[name] = factory


def supported_exchanges():
    """Exchanges whose ccxt feature flags show spot markets plus candles: usable for data and
    paper trading. Live order support varies; check has['createOrder'] for yours."""
    import ccxt
    out = []
    for name in ccxt.exchanges:
        if name in DERIVATIVE_ONLY:
            continue
        try:
            h = getattr(ccxt, name)().has
        except Exception:
            continue
        if h.get("spot") and h.get("fetchOHLCV"):
            out.append(name)
    return sorted(out + [p for p in _PLUGINS if p not in out])


def make_exchange(name, credentials=None):
    """Public-data client by default; credentials only for live trading."""
    if name in _PLUGINS:
        return _PLUGINS[name](credentials or {})
    import ccxt
    if not hasattr(ccxt, name):
        raise ValueError(f"unknown exchange '{name}'; see supported_exchanges()")
    opts = {"enableRateLimit": True}   # ccxt spaces requests by each exchange's own limit
    opts.update(credentials or {})
    return getattr(ccxt, name)(opts)


def fetch_tickers_safe(ex, symbols):
    """Batch tickers where the exchange supports it, else one by one."""
    has = getattr(ex, "has", {}) or {}
    if has.get("fetchTickers", True):
        try:
            return ex.fetch_tickers(symbols)
        except Exception:
            pass
    out = {}
    for s in symbols:
        try:
            out[s] = ex.fetch_ticker(s)
        except Exception:
            continue
    return out


def market_rules(ex, symbol, default_fee=0.001):
    """Fee, minimum order and precision for one market, read from the exchange."""
    m = (getattr(ex, "markets", None) or {}).get(symbol) or {}
    limits = m.get("limits") or {}
    return {
        "taker_fee": float(m.get("taker") or default_fee),
        "min_amount": float((limits.get("amount") or {}).get("min") or 0.0),
        "min_cost": float((limits.get("cost") or {}).get("min") or 0.0),
    }


def round_amount(ex, symbol, qty):
    try:
        return float(ex.amount_to_precision(symbol, qty))
    except Exception:
        return math.floor(qty * 1e8) / 1e8
