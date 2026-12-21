"""Catalog of every exchange the agent can talk to, with what each one can do.

Built from the ccxt library (105+ exchanges, centralized and on-chain) plus any adapter added
with exchanges.register_exchange(). Each entry says whether the exchange can feed candles to the
agent (spot + OHLCV), whether an account can be connected to read balances, and which login
fields that needs.

Wallet private keys and 2FA secrets are never accepted: a private key can move all funds, so
on-chain exchanges are connected by public wallet address only, where they allow that.
"""
import threading

FORBIDDEN_FIELDS = {"privateKey", "twofa"}          # never stored, never asked for
FIELD_LABELS = {
    "apiKey": "API key", "secret": "API secret", "password": "Passphrase", "uid": "User ID",
    "accountId": "Account ID", "login": "Login", "token": "Token", "walletAddress": "Wallet address",
}
SECRET_FIELDS = {"secret", "password", "token"}     # shown masked in the app

_cache = {"list": None}
_lock = threading.Lock()


def _entry(name, ex):
    h = getattr(ex, "has", {}) or {}
    req = [k for k, v in (getattr(ex, "requiredCredentials", {}) or {}).items() if v]
    blocked = sorted(set(req) & FORBIDDEN_FIELDS)
    urls = getattr(ex, "urls", {}) or {}
    www = urls.get("www")
    if isinstance(www, (list, tuple)):
        www = www[0] if www else None
    spot, ohlcv = bool(h.get("spot")), bool(h.get("fetchOHLCV"))
    return {
        "id": name,
        "name": getattr(ex, "name", name) or name,
        "countries": list(getattr(ex, "countries", None) or []),
        "website": www if isinstance(www, str) and www.startswith("https://") else None,
        "dex": bool(getattr(ex, "dex", False)),
        "spot": spot, "futures": bool(h.get("swap") or h.get("future")),
        "candles": spot and ohlcv,                      # usable for data + paper trading
        "orders": bool(h.get("createOrder")),
        "balance": bool(h.get("fetchBalance")),
        "fields": [f for f in req if f not in FORBIDDEN_FIELDS],
        "connectable": bool(h.get("fetchBalance")) and not blocked,
        "not_connectable_reason": (f"needs {', '.join(blocked)}, which this app never stores"
                                   if blocked else None),
        "plugin": False,
    }


def exchange_catalog(refresh=False):
    """List of dicts, one per exchange, sorted by name. Cached after the first call."""
    with _lock:
        if _cache["list"] is not None and not refresh:
            return _cache["list"]
        import ccxt
        from .exchanges import _PLUGINS
        out = []
        for name in ccxt.exchanges:
            try:
                ex = getattr(ccxt, name)()
            except Exception:
                continue
            out.append(_entry(name, ex))
        for name, factory in _PLUGINS.items():
            if any(e["id"] == name for e in out):
                continue
            out.append({"id": name, "name": name, "countries": [], "website": None, "dex": False,
                        "spot": True, "futures": False, "candles": True, "orders": True,
                        "balance": True, "fields": ["apiKey", "secret"], "connectable": True,
                        "not_connectable_reason": None, "plugin": True})
        out.sort(key=lambda e: e["name"].lower())
        _cache["list"] = out
        return out


def get_exchange_info(name):
    for e in exchange_catalog():
        if e["id"] == name:
            return e
    return None


def catalog_summary():
    cat = exchange_catalog()
    return {"total": len(cat), "candles": sum(e["candles"] for e in cat),
            "connectable": sum(e["connectable"] for e in cat), "dex": sum(e["dex"] for e in cat)}
