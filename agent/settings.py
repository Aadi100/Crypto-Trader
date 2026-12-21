"""Settings the web app may change, with types and limits. Saved to config.json.

Anything not listed here (live trading switches, API key names, file paths) cannot be changed
from the browser on purpose: real money stays a manual, deliberate step.
"""
import json
import os

from .config import DEFAULT_CONFIG, _merge

# (path, type, label, help, extra)
FIELDS = [
    # Trading
    ("exchanges", "exchanges", "Exchanges for prices", "Where the agent reads candles and finds coins.", {"group": "Trading"}),
    ("account_currency", "select", "Account currency", "Cash, equity and limits are kept in this currency.",
     {"group": "Trading", "options": ["USDT", "USDC", "FDUSD", "USD", "EUR", "BTC"]}),
    ("timeframe", "select", "Candle size", "Real data: 4 hours beat 1 hour.", {"group": "Trading", "options": ["1h", "2h", "4h", "6h", "12h", "1d"]}),
    ("starting_cash", "number", "Paper starting cash", "Simulated money the paper account starts with.", {"group": "Trading", "min": 10, "max": 10_000_000}),
    ("paper.poll_seconds", "int", "Check prices every (seconds)", "", {"group": "Trading", "min": 10, "max": 3600}),
    ("app.autostart_agent", "bool", "Start paper trading when the app opens", "", {"group": "Trading"}),
    # Coins
    ("universe.top_n", "int", "Coins to follow", "The most traded coins that pass the filters.", {"group": "Coins", "min": 1, "max": 100}),
    ("universe.min_volume", "number", "Minimum 24h volume", "In account currency.", {"group": "Coins", "min": 0, "max": 1e12}),
    ("universe.max_spread", "percent", "Maximum bid/ask spread", "", {"group": "Coins", "min": 0.0001, "max": 0.05}),
    ("universe.quote_currencies", "tags", "Quote currencies", "Pairs priced in these currencies are allowed.", {"group": "Coins"}),
    ("universe.deny", "tags", "Never trade", "Coins or pairs to skip, like DOGE or PEPE/USDT.", {"group": "Coins"}),
    # Daily scan
    ("scan.enabled", "bool", "Daily coin scan", "Each day trade only the coins with the best trend and record.", {"group": "Daily scan"}),
    ("scan.top_k", "int", "Coins allowed per day", "", {"group": "Daily scan", "min": 1, "max": 20}),
    ("scan.edge_days", "intlist", "Record lengths (days)", "Averaged. Real data: 90, 180, 365 was steadiest.", {"group": "Daily scan", "min": 7, "max": 1000}),
    ("scan.trend_days", "int", "Trend window (days)", "", {"group": "Daily scan", "min": 3, "max": 365}),
    # Risk
    ("risk.risk_per_trade", "percent", "Risk per trade", "Loss if the stop is hit, as a share of equity.", {"group": "Risk", "min": 0.001, "max": 0.05}),
    ("risk.daily_loss_limit", "percent", "Daily loss stop", "No new buys for the day after this loss.", {"group": "Risk", "min": 0.005, "max": 0.2}),
    ("risk.max_drawdown", "percent", "Drawdown stop", "Everything stops after this drop from the peak.", {"group": "Risk", "min": 0.03, "max": 0.5}),
    ("risk.max_trades_per_day", "int", "Trades per day", "", {"group": "Risk", "min": 1, "max": 100}),
    ("risk.auto_resume_days", "intornull", "Resume after a drawdown stop (days)", "Empty: you resume by hand.", {"group": "Risk", "min": 1, "max": 365}),
    ("portfolio.max_positions", "int", "Most coins held at once", "", {"group": "Risk", "min": 1, "max": 30}),
    ("portfolio.max_total_exposure", "percent", "Most of equity in coins", "", {"group": "Risk", "min": 0.05, "max": 1.0}),
    ("portfolio.per_coin_cap", "percent", "Most in one altcoin", "", {"group": "Risk", "min": 0.01, "max": 1.0}),
    ("portfolio.major_coin_cap", "percent", "Most in BTC or ETH", "", {"group": "Risk", "min": 0.01, "max": 1.0}),
    ("portfolio.market_filter", "bool", "Buy only while BTC is above its long average", "", {"group": "Risk"}),
    # News
    ("news.provider", "select", "News reader", "Keyword rules are free. Claude needs your Anthropic key on this PC.", {"group": "News", "options": ["mock", "claude"]}),
    ("news.interval_minutes", "int", "Read the news every (minutes)", "", {"group": "News", "min": 5, "max": 1440}),
    ("news.pause_on_high_risk", "bool", "Pause buys on high-risk market news", "", {"group": "News"}),
    ("news.scraper.enabled", "bool", "Collect news from the web", "News sites, Reddit, Google News and trending coins.", {"group": "News"}),
    ("news.scraper.interval_minutes", "int", "Collect every (minutes)", "", {"group": "News", "min": 5, "max": 1440}),
    ("news.scraper.per_coin_block", "bool", "Skip coins with high-risk headlines", "Hacks, delistings, exploits in the last day.", {"group": "News"}),
    ("news.scraper.sources", "sources", "News sources", "", {"group": "News"}),
]
FIELD_MAP = {f[0]: f for f in FIELDS}
SOURCE_TYPES = {"rss": ["url"], "reddit": ["subreddit"], "google_news": [], "trending": [], "html": ["url", "selector"]}


def _get(cfg, path):
    cur = cfg
    for p in path.split("."):
        cur = cur.get(p) if isinstance(cur, dict) else None
    return cur


def _set(d, path, value):
    parts = path.split(".")
    for p in parts[:-1]:
        d = d.setdefault(p, {})
    d[parts[-1]] = value


def describe(cfg):
    from .scraper import DEFAULT_SOURCES
    out = []
    for path, typ, label, help_, extra in FIELDS:
        v = _get(cfg, path)
        if path == "news.scraper.sources" and not v:
            v = DEFAULT_SOURCES
        out.append({"path": path, "type": typ, "label": label, "help": help_, "value": v, **extra})
    return out


class SettingsError(ValueError):
    pass


def _check(path, value):
    _, typ, label, _, extra = FIELD_MAP[path]
    lo, hi = extra.get("min"), extra.get("max")

    def rng(x):
        if lo is not None and x < lo or hi is not None and x > hi:
            raise SettingsError(f"{label}: must be between {lo} and {hi}")
        return x
    try:
        if typ == "bool":
            if not isinstance(value, bool):
                raise SettingsError(f"{label}: must be on or off")
            return value
        if typ == "int":
            return rng(int(value))
        if typ == "intornull":
            return None if value in (None, "") else rng(int(value))
        if typ in ("number", "percent"):
            return rng(float(value))
        if typ == "select":
            if value not in extra["options"]:
                raise SettingsError(f"{label}: pick one of {', '.join(extra['options'])}")
            return value
        if typ == "tags":
            if isinstance(value, str):
                value = [v for v in value.replace(",", " ").split()]
            return [str(v).strip()[:30] for v in value if str(v).strip()][:200]
        if typ == "intlist":
            vals = [rng(int(v)) for v in value]
            if not vals:
                raise SettingsError(f"{label}: give at least one number")
            return vals if len(vals) > 1 else vals[0]
        if typ == "exchanges":
            from .catalog import get_exchange_info
            vals = [str(v) for v in value]
            if not vals:
                raise SettingsError("pick at least one exchange")
            for v in vals:
                info = get_exchange_info(v)
                if info is None or not info["candles"]:
                    raise SettingsError(f"{v} can't supply candles for trading")
            return vals[:10]
        if typ == "sources":
            out = []
            for s in value or []:
                t = s.get("type")
                if t not in SOURCE_TYPES:
                    raise SettingsError(f"unknown source type {t}")
                rec = {"type": t, "name": str(s.get("name") or t)[:60], "enabled": bool(s.get("enabled", True))}
                for k in SOURCE_TYPES[t]:
                    v = str(s.get(k) or "").strip()
                    if not v:
                        raise SettingsError(f"{rec['name']}: {k} is needed")
                    if k == "url" and not v.startswith(("https://", "http://")):
                        raise SettingsError(f"{rec['name']}: the address must start with https://")
                    if k == "subreddit":
                        v = v.removeprefix("r/").strip("/")
                        if not v.replace("_", "").isalnum():
                            raise SettingsError(f"{rec['name']}: subreddit name looks wrong")
                    rec[k] = v[:300]
                out.append(rec)
            return out
    except SettingsError:
        raise
    except (TypeError, ValueError):
        raise SettingsError(f"{label}: that value doesn't fit")
    raise SettingsError(f"{label}: unknown type")


def apply(changes, path="config.json"):
    """Validate `changes` ({path: value}) and write them into config.json. Returns new config."""
    clean = {}
    for k, v in (changes or {}).items():
        if k not in FIELD_MAP:
            raise SettingsError(f"{k} can't be changed from the app")
        clean[k] = _check(k, v)
    user = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            user = json.load(f)
    for k, v in clean.items():
        _set(user, k, v)
    merged = _merge(DEFAULT_CONFIG, user)
    p = merged["portfolio"]
    if p["per_coin_cap"] > p["max_total_exposure"] or p["major_coin_cap"] > p["max_total_exposure"]:
        raise SettingsError("a single coin can't be allowed more than the total in coins")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(user, f, indent=2)
    os.replace(tmp, path)
    return merged
