"""Configuration with safe defaults. Live trading is OFF unless three separate switches agree."""
import copy
import json
import os

DEFAULT_CONFIG = {
    "exchange": "binance",            # single-coin mode
    "exchanges": ["binance"],         # multi-coin mode: any names from `python run.py exchanges`
    "account_currency": "USDT",       # cash, equity and limits are kept in this currency
    "fx_rates": {},                   # optional display rates, e.g. {"PKR": <PKR per 1 USDT>}
    "universe": {
        "quote_currencies": ["USDT", "USDC", "FDUSD", "BTC", "ETH", "EUR"],  # or "*" for all
        "min_volume": 5_000_000,      # 24h volume in account currency
        "max_spread": 0.002,          # 0.2% bid/ask spread
        "top_n": 15,
        "one_pair_per_coin": True,
        "deny": [],
        "refresh_hours": 24,
    },
    "portfolio": {
        "max_positions": 5,
        "max_total_exposure": 0.90,   # round 6: at most 90% of equity in coins
        "per_coin_cap": 0.25,         # any one altcoin: at most 25% of equity
        "major_coin_cap": 0.35,       # BTC or ETH: at most 35%
        "max_correlation": 0.85,      # skip a coin that moves almost in step with one we hold
        "corr_window": 180,           # bars used for correlation (30 days of 4h candles)
        "market_filter": True,        # only buy while BTC is above its long average
        "market_filter_ema": 500,      # 500 x 4h = about 83 days
        "strategies": None,           # e.g. ["trend"] to allow only some strategies in multi-coin mode
    },
    "symbol": "BTC/USDT",
    "timeframe": "4h",               # round 3: 4h candles beat 1h on test data
    "starting_cash": 1000.0,
    "fee_rate": 0.001,        # 0.1% per side; set your exchange's real fee
    "slippage": 0.0005,       # 0.05% assumed price slippage per fill
    "db_path": "data/agent.db",
    "strategies": {
        "trend": {"fast": 20, "slow": 50, "atr_period": 14, "atr_mult": 2.5, "cross_window": 6},  # real data, 5 yrs
        "meanrev": {"bb_period": 20, "bb_std": 2.0, "rsi_period": 14,
                     "rsi_buy": 30, "rsi_exit": 55, "atr_period": 14, "atr_mult": 2.0},
        "momentum": {"enabled": False, "lookback": 72, "threshold": 0.03, "atr_period": 14,
                      "atr_mult": 3.0},
    },
    "entry": {"cooldown_bars": 0, "trend_regime_strategies": ["trend", "momentum"],
              "range_regime_strategies": ["meanrev"]},
    "regime": {"er_period": 30, "trend_er": 0.30, "range_er": 0.20,
                "vol_period": 24, "vol_lookback": 540, "vol_pct_max": 0.90},
    "risk": {
        "risk_per_trade": 0.015,      # round 6 real data: 1.5% with the daily scan
        "max_position_pct": 0.25,     # never more than 25% of equity in one position
        "daily_loss_limit": 0.03,     # stop new buys for the day after -3%
        "max_drawdown": 0.15,         # full stop after -15% from peak; needs manual Resume
        "auto_resume_days": None,     # e.g. 30: resume by itself after a drawdown stop (off: you resume)
        "max_trades_per_day": 6,
        "price_tolerance": 0.02,      # refuse orders >2% away from last price
        "allowed_symbols": ["BTC/USDT", "ETH/USDT"],
        "kill_file": "STOP",          # create this file to halt everything
        "dd_scaling": False,          # shrink new trades as the drop from peak grows
        "dd_floor": 0.25,             # never below 25% of normal size
        "vol_target": None,           # e.g. 0.6 = size coins toward 60% yearly volatility
        "vol_max_boost": 1.0,         # never size a calm coin above normal
    },
    "news": {
        "provider": "mock",           # "mock" (free, offline) or "claude"
        "model": "claude-opus-5-5",
        "interval_minutes": 60,
        "rss_feeds": [
            "https://www.coindesk.com/arc/outboundfeeds/rss/",
            "https://cointelegraph.com/rss",
        ],
        "use_fear_greed": True,
        "pause_on_high_risk": True,
        "bearish_size_mult": 0.5,
        "bearish_min_confidence": 0.6,
        "scraper": {                  # more data: news sites, Reddit, Google News, trending coins
            "enabled": True,
            "interval_minutes": 30,
            "min_delay": 2.0,         # seconds between requests to the same site
            "block_hours": 24,        # a coin with a high-risk headline this recent can't be bought
            "per_coin_block": True,
            "google_news_max_coins": 8,
            "sources": None,          # None = built-in list (see agent/scraper.py DEFAULT_SOURCES)
        },
    },
    "live": {
        "enabled": False,             # switch 1 of 3
        "confirm_env": "CONFIRM_LIVE",  # switch 2: env CONFIRM_LIVE must equal the phrase below
        "confirm_phrase": "YES_I_ACCEPT_THE_RISK",
        "api_key_env": "EXCHANGE_API_KEY",      # switch 3: your own keys, from env only
        "api_secret_env": "EXCHANGE_API_SECRET",
    },
    "scan": {                         # daily coin scan (many-coin mode)
        "enabled": True,              # round 6 real data: the only setting profitable on 10 coins
        "edge_days": [90, 180, 365], # blend of record lengths (round 9 real data: steadiest, +19.6% on 10 coins)
        "trend_days": 30,             # trend window
        "top_k": 3,                   # trade at most this many coins each day
        "min_edge": 0.0,
        "min_trend": 0.0,
    },
    "alerts": {"token_env": "TELEGRAM_BOT_TOKEN", "chat_env": "TELEGRAM_CHAT_ID",
               "events": ["trade", "status", "error"]},
    "paper": {"poll_seconds": 30, "history_bars": 3000},
    "dashboard": {"host": "127.0.0.1", "port": 8765, "password_env": "DASHBOARD_PASSWORD"},
    "app": {"autostart_agent": False},  # web app: start paper trading when the app opens
}


def _merge(base, override):
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config(path=None):
    """Load config.json (if present) on top of the defaults."""
    if path is None:
        path = "config.json" if os.path.exists("config.json") else None
    user = {}
    if path:
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
    return _merge(DEFAULT_CONFIG, user)


def live_trading_allowed(config, environ=None):
    """True only if all three switches agree. Returns (allowed, reason)."""
    env = os.environ if environ is None else environ
    live = config.get("live", {})
    if not live.get("enabled", False):
        return False, "live.enabled is false in config"
    if env.get(live.get("confirm_env", "CONFIRM_LIVE")) != live.get("confirm_phrase"):
        return False, "confirmation environment variable not set"
    if not env.get(live.get("api_key_env", "")) or not env.get(live.get("api_secret_env", "")):
        return False, "exchange API key/secret not found in environment"
    return True, "all live switches on"
