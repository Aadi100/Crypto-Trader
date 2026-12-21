"""Round 10: exchange catalog, account vault, news scraper, settings and the web app server."""
import json
import os
import threading
import urllib.error
import urllib.request

import pytest

from agent.catalog import catalog_summary, exchange_catalog, get_exchange_info
from agent.config import load_config
from agent.journal import Journal
from agent.scraper import Scraper, coin_views, score_headline, tag_coins
from agent.vault import Vault, VaultError, clean_error


def test_catalog_covers_every_ccxt_exchange():
    import ccxt
    s = catalog_summary()
    assert s["total"] >= len(ccxt.exchanges) - 2
    assert s["candles"] >= 60 and s["connectable"] >= 60
    b = get_exchange_info("binance")
    assert b["candles"] and b["connectable"] and b["fields"] == ["apiKey", "secret"]
    for e in exchange_catalog():
        assert "privateKey" not in e["fields"] and "twofa" not in e["fields"]


def test_vault_roundtrip_masks_and_refuses_private_keys(tmp_path):
    v = Vault(str(tmp_path / "a.vault"), str(tmp_path / "a.key"), environ={})
    aid = v.add_account("binance", "Main", {"apiKey": "AK123456789012", "secret": "S3cretValue99887766"})
    raw = open(tmp_path / "a.vault").read()
    assert "S3cretValue" not in raw and "AK1234" not in raw          # encrypted at rest
    listed = v.list_accounts()
    assert listed[0]["fields"]["secret"].endswith("7766") and "S3cret" not in json.dumps(listed)
    assert v._get(aid)["creds"]["secret"] == "S3cretValue99887766"
    with pytest.raises(VaultError):
        v.add_account("binance", "x", {"apiKey": "a"})                # secret missing
    with pytest.raises(VaultError):
        v.add_account("binance", "x", {"apiKey": "a", "secret": "b", "privateKey": "c"})
    bad = [e["id"] for e in exchange_catalog() if not e["connectable"]]
    if bad:
        with pytest.raises(VaultError):
            v.add_account(bad[0], "x", {"walletAddress": "0x1"})
    v.remove_account(aid)
    assert v.list_accounts() == []


def test_vault_password_mode(tmp_path):
    env = {"VAULT_PASSWORD": "correct horse"}
    v = Vault(str(tmp_path / "p.vault"), str(tmp_path / "p.key"), environ=env)
    v.add_account("kraken", "K", {"apiKey": "k" * 12, "secret": "s" * 12})
    assert not os.path.exists(tmp_path / "p.key")
    with pytest.raises(VaultError):
        Vault(str(tmp_path / "p.vault"), str(tmp_path / "p.key"), environ={"VAULT_PASSWORD": "wrong"}).list_accounts()
    assert len(Vault(str(tmp_path / "p.vault"), str(tmp_path / "p.key"), environ=env).list_accounts()) == 1


def test_vault_balance_values_holdings(tmp_path):
    class FakeEx:
        has = {"fetchTickers": True}
        def fetch_balance(self):
            return {"total": {"BTC": 0.5, "USDT": 100.0, "DUST": 0.0, "ABC": 3.0}}
        def load_markets(self):
            return {"BTC/USDT": {}, "ABC/USDT": {}}
        def fetch_tickers(self, syms):
            return {"BTC/USDT": {"last": 60000.0}, "ABC/USDT": {"last": 2.0}}
    v = Vault(str(tmp_path / "b.vault"), str(tmp_path / "b.key"), environ={})
    aid = v.add_account("binance", "M", {"apiKey": "a" * 10, "secret": "b" * 10})
    r = v.balance(aid, "USDT", ex=FakeEx())
    assert r["ok"] and r["total"] == pytest.approx(30106.0)
    assert v.list_accounts()[0]["last_test"]["ok"]


def test_clean_error_hides_signed_urls():
    e = Exception("binance GET https://api.binance.com/x?timestamp=1&signature=abcdef failed")
    out = clean_error(e)
    assert "signature=abc" not in out and "api.binance.com" not in out


def test_tagging_and_scoring():
    assert tag_coins("Solana and Ethereum ETF news") == ["ETH", "SOL"]
    assert tag_coins("Bitcoin Cash forks again") == ["BCH"]
    assert "BTC" in tag_coins("Bitcoin hits a record high")
    assert tag_coins("Near the top of the market") == []            # ambiguous ticker as a word
    assert tag_coins("$NEAR pumps") == ["NEAR"]
    assert score_headline("Exchange hacked, withdrawals halted")["risk"] == "high"
    assert score_headline("Bitcoin rally to all-time high")["mood"] == "bullish"


RSS = b"""<?xml version="1.0"?><rss><channel>
<item><title>Solana exchange hacked for $40m</title><link>https://n.example/a</link></item>
<item><title>Bitcoin rally continues</title><link>javascript:alert(1)</link></item>
</channel></rss>"""
REDDIT = json.dumps({"data": {"children": [{"data": {"title": "XRP looking bullish", "permalink": "/r/x/1", "score": 5}},
                                           {"data": {"title": "Daily thread", "stickied": True}}]}}).encode()


def _fake_fetch(url):
    if "robots.txt" in url:
        return b"User-agent: *\nDisallow: /private"
    if "reddit" in url:
        return REDDIT
    if url.endswith("/feed") or "rss" in url:
        return RSS
    if "/private" in url or "/page" in url:
        return b"<html><h3><a href='/a1'>Ethereum upgrade ships</a></h3></html>"
    raise OSError("offline")


def test_scraper_collects_tags_and_blocks(tmp_path):
    cfg = load_config()
    cfg["news"]["scraper"]["sources"] = [
        {"type": "rss", "name": "Feed", "url": "https://n.example/feed"},
        {"type": "reddit", "name": "r/x", "subreddit": "x"},
        {"type": "html", "name": "Page", "url": "https://n.example/page", "selector": "h3"},
        {"type": "html", "name": "Private", "url": "https://n.example/private", "selector": "h3"},
        {"type": "trending", "name": "Trending"},
    ]
    j = Journal(str(tmp_path / "j.db"))
    s = Scraper(cfg, j, fetch=_fake_fetch)
    items = s.collect(["BTC"])
    titles = {i["title"] for i in items}
    assert "Solana exchange hacked for $40m" in titles and "XRP looking bullish" in titles
    assert "Daily thread" not in titles
    assert "Ethereum upgrade ships" in titles
    assert not s.status["Private"]["ok"] and "robots" in s.status["Private"]["error"]
    assert not s.status["Trending"]["ok"]                     # offline source fails alone
    assert all(i["url"] is None or i["url"].startswith("http") for i in items)
    stored = j.news(hours=1)
    assert len(stored) == len(items)
    v = coin_views(stored)
    assert v["SOL"]["risk"] == "high" and v["XRP"]["mood"] == "neutral"
    assert j.news(coin="SOL", hours=1)[0]["coins"] == ["SOL"]


def test_per_coin_news_blocks_buy():
    from agent.portfolio import PortfolioEngine
    from agent.brain import Decision
    from agent.universe import Market
    cfg = load_config()
    cfg["scan"]["enabled"] = False
    cfg["portfolio"]["market_filter"] = False
    m = Market("demo", "SOL/USDT", "SOL", "USDT")
    eng = PortfolioEngine(cfg, [m])
    eng.coin_news = {"SOL": {"risk": "high", "risk_headline": "Solana exchange hacked"}}
    eng.last_close[m.key] = 100.0
    eng.pending[m.key] = Decision("buy", "trend", "test", stop=90.0)
    eng._execute_pending("2026-01-01", m.key, 100.0)
    assert not eng.broker.positions and "high-risk news for SOL" in eng.blocked[-1]["reason"]


def test_settings_validation(tmp_path):
    from agent.settings import SettingsError, apply, describe
    p = str(tmp_path / "c.json")
    with pytest.raises(SettingsError):
        apply({"live.enabled": True}, p)
    with pytest.raises(SettingsError):
        apply({"risk.risk_per_trade": 0.5}, p)
    with pytest.raises(SettingsError):
        apply({"exchanges": ["notanexchange"]}, p)
    with pytest.raises(SettingsError):
        apply({"news.scraper.sources": [{"type": "rss", "name": "x", "url": "ftp://x"}]}, p)
    cfg = apply({"risk.risk_per_trade": 0.01, "scan.edge_days": [90, 365], "exchanges": ["kraken"],
                 "universe.deny": "DOGE, PEPE"}, p)
    assert cfg["risk"]["risk_per_trade"] == 0.01 and cfg["universe"]["deny"] == ["DOGE", "PEPE"]
    assert json.load(open(p))["exchanges"] == ["kraken"]
    assert len(describe(cfg)) > 25


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    from http.server import ThreadingHTTPServer
    from agent.webapp.server import App, make_handler
    app = App(journal=Journal(str(tmp_path / "w.db")), vault=Vault("data/v.vault", "data/v.key", environ={}))
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(app))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield app, f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def _req(base, path, method="GET", body=None, token=None, host=None):
    r = urllib.request.Request(base + path, method=method,
                               data=json.dumps(body or {}).encode() if method != "GET" else None)
    if token:
        r.add_header("X-CSRF-Token", token)
    if host:
        r.add_header("Host", host)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            return f.status, json.loads(f.read() or b"null") if "json" in f.headers.get("Content-Type", "") else None
    except urllib.error.HTTPError as e:
        return e.code, None


def test_server_pages_and_guards(server):
    app, base = server
    with urllib.request.urlopen(base + "/") as f:
        html = f.read().decode()
    assert app.csrf in html and "Content-Security-Policy" in str(f.headers)
    for p in ("/api/overview", "/api/exchanges", "/api/accounts", "/api/news", "/api/settings", "/api/trades"):
        assert _req(base, p)[0] == 200
    assert _req(base, "/api/kill", "POST")[0] == 403                       # no page token
    assert _req(base, "/api/overview", host="evil.example")[0] == 403      # DNS rebinding
    assert _req(base, "/api/kill", "POST", token=app.csrf)[0] == 200
    assert app.journal.get("control")["kill"] is True
    code, body = _req(base, "/api/accounts", "POST", {"exchange": "binance", "label": "M",
                      "credentials": {"apiKey": "k" * 12, "secret": "SECRETSECRET99"}}, app.csrf)
    assert code == 200
    code, body = _req(base, "/api/accounts")
    assert "SECRETSECRET" not in json.dumps(body)
    assert _req(base, f"/api/accounts/{body['accounts'][0]['id']}", "DELETE", token=app.csrf)[0] == 200
    assert _req(base, "/api/settings", "POST", {"changes": {"live.enabled": True}}, app.csrf)[0] == 400


def test_server_demo_backtest_job(server):
    import time
    app, base = server
    code, job = _req(base, "/api/backtest", "POST", {"source": "demo", "days": 400}, app.csrf)
    assert code == 200
    for _ in range(120):
        _, j = _req(base, f"/api/jobs/{job['id']}")
        if j["status"] != "running":
            break
        time.sleep(0.5)
    assert j["status"] == "done", j["error"]
    assert j["result"]["curve"] and "total_return_pct" in j["result"]["metrics"]


def test_generic_scary_words_do_not_block_a_coin():
    # real headline seen 2026-12-21 that blocked BTC, ETH, XRP and SOL in v7.0.1
    t = "'I'm Scared To Death'—Leak Fuels Bank Collapse Fears After Warning Sparked Bitcoin Price Panic"
    assert score_headline(t)["risk"] == "low"
    assert score_headline("Bitcoin exchange hacked for $40m")["risk"] == "high"
    assert score_headline("Binance to delist three tokens")["risk"] == "high"
    items = [{"ts": "2999-01-01 00:00:00", "source": "Forbes", "title": t, "coins": ["BTC"],
              "mood": "neutral", "risk": "high", "flags": ["collapse"]}]       # stored by an older version
    assert coin_views(items)["BTC"]["risk"] == "low"
