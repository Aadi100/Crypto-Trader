"""Encrypted store for exchange account logins, kept only on your own computer.

- File: data/accounts.vault, encrypted with Fernet (AES-128 + HMAC) from the `cryptography`
  package. The key is derived from VAULT_PASSWORD (scrypt) when that is set, otherwise a random
  key in data/vault.key (keep the data folder private; it is never pushed to GitHub).
- The app only ever reads balances with these logins. Placing real orders still needs the three
  live-trading switches in config.py, which use environment variables and never this vault.
- Create exchange API keys with trading and withdrawals switched OFF (read-only).
- Secrets never leave this module: list_accounts() returns masked values only.
"""
import base64
import json
import os
import secrets
import threading
import time

from .catalog import FORBIDDEN_FIELDS, SECRET_FIELDS, get_exchange_info

STABLES = {"USDT", "USDC", "FDUSD", "DAI", "TUSD", "USDP", "BUSD", "PYUSD", "USDE"}


class VaultError(Exception):
    pass


def _fernet(key_bytes):
    from cryptography.fernet import Fernet
    return Fernet(base64.urlsafe_b64encode(key_bytes))


def _scrypt(password, salt):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())


def mask(value):
    v = str(value or "")
    return "••••" + v[-4:] if len(v) > 8 else "••••"


class Vault:
    def __init__(self, path="data/accounts.vault", key_path="data/vault.key", environ=None):
        self.path, self.key_path = path, key_path
        self.env = os.environ if environ is None else environ
        self.lock = threading.Lock()

    # ---- key handling -------------------------------------------------------------
    def _key(self, meta):
        pw = self.env.get("VAULT_PASSWORD", "")
        if meta.get("mode") == "password" or (pw and not os.path.exists(self.path)):
            if not pw:
                raise VaultError("this vault is locked with a password: set VAULT_PASSWORD")
            salt = base64.b64decode(meta.get("salt") or base64.b64encode(os.urandom(16)))
            meta.update(mode="password", salt=base64.b64encode(salt).decode())
            return _scrypt(pw, salt)
        meta["mode"] = "keyfile"
        if not os.path.exists(self.key_path):
            if os.path.exists(self.path):
                raise VaultError(f"key file {self.key_path} is missing, so the vault can't be opened")
            os.makedirs(os.path.dirname(self.key_path) or ".", exist_ok=True)
            with open(self.key_path, "wb") as f:
                f.write(secrets.token_bytes(32))
            try:
                os.chmod(self.key_path, 0o600)
            except OSError:
                pass
        with open(self.key_path, "rb") as f:
            return f.read()

    def _load(self):
        if not os.path.exists(self.path):
            return {"version": 1}, []
        with open(self.path, "r", encoding="utf-8") as f:
            meta = json.load(f)
        try:
            data = _fernet(self._key(meta)).decrypt(meta["token"].encode())
        except VaultError:
            raise
        except Exception:
            raise VaultError("wrong VAULT_PASSWORD or damaged vault file")
        return meta, json.loads(data)

    def _save(self, meta, accounts):
        meta = dict(meta)
        key = self._key(meta)
        meta["token"] = _fernet(key).encrypt(json.dumps(accounts).encode()).decode()
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(meta, f)
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    # ---- public API ---------------------------------------------------------------
    def list_accounts(self):
        """Masked view, safe to send to the web page."""
        with self.lock:
            _, accts = self._load()
        out = []
        for a in accts:
            shown = {k: (mask(v) if k in SECRET_FIELDS or k == "apiKey" else v)
                     for k, v in a["creds"].items()}
            out.append({"id": a["id"], "exchange": a["exchange"], "label": a["label"],
                        "testnet": a.get("testnet", False), "fields": shown,
                        "added_at": a["added_at"], "last_test": a.get("last_test")})
        return out

    def add_account(self, exchange, label, creds, testnet=False):
        info = get_exchange_info(exchange)
        if info is None:
            raise VaultError(f"unknown exchange '{exchange}'")
        if not info["connectable"]:
            raise VaultError(info["not_connectable_reason"] or "this exchange can't be connected")
        creds = {k: str(v).strip() for k, v in (creds or {}).items() if str(v or "").strip()}
        bad = set(creds) & FORBIDDEN_FIELDS
        if bad:
            raise VaultError(f"{', '.join(sorted(bad))} is never stored by this app")
        unknown = set(creds) - set(info["fields"])
        if unknown:
            raise VaultError(f"{exchange} does not use: {', '.join(sorted(unknown))}")
        missing = [f for f in info["fields"] if f not in creds]
        if missing:
            raise VaultError(f"missing: {', '.join(missing)}")
        acct = {"id": secrets.token_hex(4), "exchange": exchange,
                "label": (label or info["name"]).strip()[:60], "creds": creds,
                "testnet": bool(testnet), "added_at": time.strftime("%Y-%m-%d %H:%M"),
                "last_test": None}
        with self.lock:
            meta, accts = self._load()
            accts.append(acct)
            self._save(meta, accts)
        return acct["id"]

    def remove_account(self, acct_id):
        with self.lock:
            meta, accts = self._load()
            left = [a for a in accts if a["id"] != acct_id]
            if len(left) == len(accts):
                raise VaultError("no such account")
            self._save(meta, left)

    def _get(self, acct_id):
        with self.lock:
            _, accts = self._load()
        for a in accts:
            if a["id"] == acct_id:
                return a
        raise VaultError("no such account")

    def _set_test(self, acct_id, result):
        with self.lock:
            meta, accts = self._load()
            for a in accts:
                if a["id"] == acct_id:
                    a["last_test"] = result
            self._save(meta, accts)

    def client(self, acct_id):
        """ccxt client logged in to this account. For reading balances only."""
        from .exchanges import make_exchange
        a = self._get(acct_id)
        ex = make_exchange(a["exchange"], a["creds"])
        if a.get("testnet") and hasattr(ex, "set_sandbox_mode"):
            ex.set_sandbox_mode(True)
        return ex

    def balance(self, acct_id, account_currency="USDT", ex=None):
        """Balances of one account, valued in the account currency. Records the test result."""
        ex = ex or self.client(acct_id)
        try:
            bal = ex.fetch_balance()
            totals = {c: float(v) for c, v in (bal.get("total") or {}).items() if v and float(v) > 0}
            rows, total_value = value_holdings(ex, totals, account_currency)
            res = {"ok": True, "at": time.strftime("%Y-%m-%d %H:%M"),
                   "summary": f"{len(totals)} coins, about {total_value:,.2f} {account_currency}",
                   "value": total_value}
            self._set_test(acct_id, res)
            return {"ok": True, "holdings": rows, "total": total_value, "currency": account_currency}
        except Exception as e:
            msg = clean_error(e)
            self._set_test(acct_id, {"ok": False, "at": time.strftime("%Y-%m-%d %H:%M"),
                                     "summary": msg})
            return {"ok": False, "error": msg}


def clean_error(e):
    """Short error text without request addresses (they can carry signed query strings)."""
    import re
    text = re.sub(r"https?://\S+", "[request]", str(e))
    text = re.sub(r"(signature|apikey|api_key|secret)=\S+", r"\1=[hidden]", text, flags=re.I)
    return f"{type(e).__name__}: {text[:160]}"


def value_holdings(ex, totals, account_currency="USDT"):
    """Value each coin in the account currency using the exchange's own prices."""
    rows, total = [], 0.0
    pairs = {}
    try:
        markets = ex.load_markets()
    except Exception:
        markets = {}
    for coin in totals:
        for q in (account_currency, "USDT", "USDC", "USD"):
            if f"{coin}/{q}" in markets:
                pairs[coin] = f"{coin}/{q}"
                break
    prices = {}
    if pairs:
        try:
            from .exchanges import fetch_tickers_safe
            t = fetch_tickers_safe(ex, list(set(pairs.values())))
            prices = {c: float(t[p]["last"]) for c, p in pairs.items() if p in t and t[p].get("last")}
        except Exception:
            pass
    for coin, amt in sorted(totals.items()):
        if coin == account_currency or coin in STABLES:
            px = 1.0
        else:
            px = prices.get(coin)
        val = amt * px if px is not None else None
        total += val or 0.0
        rows.append({"coin": coin, "amount": amt, "price": px, "value": val})
    rows.sort(key=lambda r: -(r["value"] or 0))
    return rows, total
