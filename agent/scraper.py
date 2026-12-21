"""News and social data collector: more data for the agent, gathered politely.

Sources (all public, no login):
- rss:        any RSS/Atom feed (crypto news sites)
- reddit:     a subreddit's public JSON listing (hot posts)
- google_news: Google News RSS search, one query per coin on today's watchlist
- trending:   CoinGecko's public "trending coins" list
- html:       any web page plus a CSS selector for its headlines (needs beautifulsoup4);
              robots.txt is checked first and pages that disallow it are skipped

Every request waits at least `min_delay` seconds per site, uses a short timeout and a plain
user agent, and one failing source never stops the others. Headlines are stored in the journal
(table news_items) and tagged with the coins they mention.

What the agent does with it: a coin with a high-risk headline (hack, delisting, exploit...) in
the last `block_hours` cannot be bought. News can only make the agent more careful, never less.
Headlines are untrusted text: they are shown and scored, never followed as instructions.
"""
import hashlib
import json
import re
import time
import urllib.parse
import urllib.request
import urllib.robotparser
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

from .news import BEARISH_WORDS, BULLISH_WORDS, risk_flags

COIN_EVENTS = {"hack", "exploit", "delisting"}

UA = "Mozilla/5.0 (compatible; crypto-agent/7; personal research bot)"

COIN_NAMES = {
    "BTC": ["bitcoin"], "ETH": ["ethereum", "ether"], "SOL": ["solana"], "XRP": ["xrp", "ripple"],
    "BNB": ["bnb", "binance coin"], "DOGE": ["dogecoin"], "ADA": ["cardano"], "TRX": ["tron"],
    "AVAX": ["avalanche"], "LINK": ["chainlink"], "DOT": ["polkadot"], "TON": ["toncoin"],
    "SHIB": ["shiba inu"], "LTC": ["litecoin"], "BCH": ["bitcoin cash"], "NEAR": ["near protocol"],
    "UNI": ["uniswap"], "APT": ["aptos"], "SUI": ["sui network"], "ARB": ["arbitrum"],
    "OP": ["optimism"], "ATOM": ["cosmos"], "XLM": ["stellar"], "ETC": ["ethereum classic"],
    "FIL": ["filecoin"], "PEPE": ["pepe coin", "pepecoin"], "INJ": ["injective"],
    "HBAR": ["hedera"], "ICP": ["internet computer"], "AAVE": ["aave"], "XMR": ["monero"],
    "USDT": ["tether"], "USDC": ["usd coin", "circle"], "TAO": ["bittensor"], "RENDER": ["render network"],
    "SEI": ["sei network"], "TIA": ["celestia"], "WLD": ["worldcoin"], "HYPE": ["hyperliquid"],
}
# tickers that are also ordinary English words are only matched as $TICKER
AMBIGUOUS = {"OP", "ONE", "NEAR", "SUI", "SEI", "TIA", "HYPE", "TON", "LINK", "DOT", "UNI",
             "ATOM", "ICP", "FIL", "APT", "ARB", "INJ", "TAO", "WLD", "GAS", "ID", "MAGIC"}

DEFAULT_SOURCES = [
    {"type": "rss", "name": "CoinDesk", "url": "https://www.coindesk.com/arc/outboundfeeds/rss/"},
    {"type": "rss", "name": "Cointelegraph", "url": "https://cointelegraph.com/rss"},
    {"type": "rss", "name": "Decrypt", "url": "https://decrypt.co/feed"},
    {"type": "rss", "name": "Bitcoin Magazine", "url": "https://bitcoinmagazine.com/.rss/full/"},
    {"type": "rss", "name": "CryptoSlate", "url": "https://cryptoslate.com/feed/"},
    {"type": "reddit", "name": "r/CryptoCurrency", "subreddit": "CryptoCurrency"},
    {"type": "reddit", "name": "r/Bitcoin", "subreddit": "Bitcoin"},
    {"type": "google_news", "name": "Google News"},
    {"type": "trending", "name": "CoinGecko trending"},
]


def score_headline(title):
    t = (title or "").lower()
    severe, other = risk_flags(title)
    # only events that hit one coin directly; "crash", "ban", "fraud" and "collapse" in a headline
    # are usually about the market or something else ("bank collapse fears ... bitcoin")
    high = severe + [f for f in other if f in COIN_EVENTS]
    bull = sum(t.count(w) for w in BULLISH_WORDS)
    bear = sum(t.count(w) for w in BEARISH_WORDS)
    mood = "bullish" if bull > bear else "bearish" if bear > bull else "neutral"
    return {"mood": mood, "risk": "high" if high else "low", "flags": high}


def tag_coins(title, extra=None):
    """Coins a headline is about: by name ('solana'), by $TICKER, or by a clear TICKER."""
    names = dict(COIN_NAMES)
    for sym, nm in (extra or {}).items():
        names.setdefault(sym, [])
        if nm and nm.lower() not in names[sym]:
            names[sym] = names[sym] + [nm.lower()]
    text = title or ""
    low = text.lower()
    found = set()
    for sym, words in names.items():
        if any(re.search(r"(?<![a-z0-9])" + re.escape(w) + r"(?![a-z0-9])", low) for w in words):
            found.add(sym)
        elif re.search(r"\$" + re.escape(sym) + r"\b", text):
            found.add(sym)
        elif len(sym) >= 3 and sym not in AMBIGUOUS and re.search(r"(?<![A-Za-z0-9$])" + re.escape(sym) + r"(?![A-Za-z0-9])", text):
            found.add(sym)
    if "BCH" in found or "ETC" in found:      # "bitcoin cash" also contains "bitcoin"
        if not re.search(r"(?<![a-z])bitcoin(?! cash)", low):
            found.discard("BTC")
        if "ETC" in found and not re.search(r"ethereum(?! classic)", low):
            found.discard("ETH")
    return sorted(found)


def _now():
    return datetime.now(timezone.utc)


class Scraper:
    def __init__(self, config, journal=None, fetch=None):
        self.cfg = config["news"].get("scraper", {})
        self.journal = journal
        self._fetch = fetch or self._http_get
        self.last_hit = {}
        self.robots = {}
        self.status = {}          # source name -> {"ok", "items", "at", "error"}

    # ---- polite HTTP -------------------------------------------------------------
    def _wait(self, url):
        host = urllib.parse.urlparse(url).netloc
        gap = self.cfg.get("min_delay", 2.0) - (time.time() - self.last_hit.get(host, 0))
        if gap > 0:
            time.sleep(gap)
        self.last_hit[host] = time.time()

    def _http_get(self, url, timeout=12):
        self._wait(url)
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(2_000_000)

    def allowed(self, url):
        p = urllib.parse.urlparse(url)
        base = f"{p.scheme}://{p.netloc}"
        if base not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                rp.parse(self._fetch(base + "/robots.txt").decode("utf-8", "ignore").splitlines())
            except Exception:
                rp = None                       # no robots.txt reachable: treat as allowed
            self.robots[base] = rp
        rp = self.robots[base]
        return True if rp is None else rp.can_fetch(UA, url)

    # ---- source readers ------------------------------------------------------------
    def read_rss(self, url, limit=25):
        root = ET.fromstring(self._fetch(url))
        out = []
        for it in list(root.iter("item"))[:limit]:
            out.append({"title": it.findtext("title"), "url": it.findtext("link"),
                        "published": it.findtext("pubDate")})
        ns = "{http://www.w3.org/2005/Atom}"
        for it in list(root.iter(ns + "entry"))[:limit]:
            link = it.find(ns + "link")
            out.append({"title": it.findtext(ns + "title"),
                        "url": link.get("href") if link is not None else None,
                        "published": it.findtext(ns + "updated")})
        return out

    def read_reddit(self, sub, limit=30):
        data = json.loads(self._fetch(f"https://www.reddit.com/r/{sub}/hot.json?limit={limit}"))
        out = []
        for c in data.get("data", {}).get("children", []):
            d = c.get("data", {})
            if d.get("stickied"):
                continue
            out.append({"title": d.get("title"), "url": "https://www.reddit.com" + d.get("permalink", ""),
                        "score": d.get("score")})
        return out

    def read_google_news(self, coins, limit=8):
        out = []
        for sym in coins[: self.cfg.get("google_news_max_coins", 8)]:
            name = (COIN_NAMES.get(sym) or [sym])[0]
            q = urllib.parse.quote(f"{name} crypto")
            for it in self.read_rss(f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en",
                                    limit):
                it["coins"] = [sym]
                out.append(it)
        return out

    def read_trending(self):
        data = json.loads(self._fetch("https://api.coingecko.com/api/v3/search/trending"))
        out = []
        for i, c in enumerate(data.get("coins", [])[:15]):
            item = c.get("item", {})
            sym = str(item.get("symbol", "")).upper()
            out.append({"title": f"Trending #{i + 1} on CoinGecko: {item.get('name')} ({sym})",
                        "url": None, "coins": [sym] if sym else [], "trending": True})
        return out

    def read_html(self, url, selector, limit=25):
        if not self.allowed(url):
            raise PermissionError("robots.txt disallows this page")
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(self._fetch(url), "html.parser")
        out = []
        for el in soup.select(selector)[:limit]:
            a = el if el.name == "a" else el.find("a")
            href = urllib.parse.urljoin(url, a.get("href")) if a is not None and a.get("href") else None
            out.append({"title": el.get_text(" ", strip=True), "url": href})
        return out

    # ---- one collection pass ------------------------------------------------------
    def collect(self, coins=(), extra_names=None):
        sources = self.cfg.get("sources") or DEFAULT_SOURCES
        items = []
        for s in sources:
            if s.get("enabled") is False:
                continue
            name = s.get("name") or s.get("url") or s["type"]
            try:
                t = s["type"]
                if t == "rss":
                    got = self.read_rss(s["url"])
                elif t == "reddit":
                    got = self.read_reddit(s["subreddit"])
                elif t == "google_news":
                    got = self.read_google_news(list(coins))
                elif t == "trending":
                    got = self.read_trending()
                elif t == "html":
                    got = self.read_html(s["url"], s["selector"])
                else:
                    raise ValueError(f"unknown source type {t}")
                got = [g for g in got if g.get("title")]
                for g in got:
                    g["source"] = name
                items += got
                self.status[name] = {"ok": True, "items": len(got), "at": _now().strftime("%H:%M"),
                                     "type": t}
            except Exception as e:
                self.status[name] = {"ok": False, "items": 0, "at": _now().strftime("%H:%M"),
                                     "type": s.get("type"), "error": f"{type(e).__name__}: {str(e)[:120]}"}
        stored = []
        ts = _now().strftime("%Y-%m-%d %H:%M:%S")
        for g in items:
            title = re.sub(r"\s+", " ", str(g["title"])).strip()[:300]
            url = g.get("url") if str(g.get("url") or "").startswith(("https://", "http://")) else None
            coins_ = sorted(set(g.get("coins") or []) | set(tag_coins(title, extra_names)))
            sc = score_headline(title)
            if g.get("trending"):
                sc = {"mood": "neutral", "risk": "low", "flags": []}
            rec = {"id": hashlib.sha1((g["source"] + title).encode()).hexdigest()[:16], "ts": ts,
                   "source": g["source"], "title": title, "url": url, "coins": coins_,
                   "mood": sc["mood"], "risk": sc["risk"], "flags": sc["flags"]}
            stored.append(rec)
        if self.journal is not None:
            self.journal.add_news(stored)
            self.journal.set("scraper_status", self.status)
        return stored


def coin_views(items, hours=24, now=None):
    """Per-coin summary of recent headlines: mentions, mood and any high-risk headline."""
    now = now or _now()
    cutoff = (now - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    out = {}
    for it in items:
        if it["ts"] < cutoff:
            continue
        for c in it["coins"]:
            v = out.setdefault(c, {"coin": c, "mentions": 0, "bullish": 0, "bearish": 0,
                                   "risk": "low", "risk_headline": None})
            v["mentions"] += 1
            if it["source"].startswith("CoinGecko") or it["title"].startswith("Trending #"):
                sc = {"mood": "neutral", "risk": "low"}
            else:
                sc = score_headline(it["title"])      # re-score: rules may be newer than the item
            if sc["mood"] == "bullish":
                v["bullish"] += 1
            elif sc["mood"] == "bearish":
                v["bearish"] += 1
            if sc["risk"] == "high" and v["risk"] != "high":
                v["risk"], v["risk_headline"] = "high", it["title"]
    for v in out.values():
        d = v["bullish"] - v["bearish"]
        v["mood"] = "bullish" if d >= 2 else "bearish" if d <= -2 else "neutral"
    return dict(sorted(out.items(), key=lambda kv: -kv[1]["mentions"]))
