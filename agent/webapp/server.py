"""The web app server (standard library only).

One process does everything: serves the app, runs paper trading in a background thread when you
press Start, runs backtests and news collection as background jobs, and streams live updates to
the page (Server-Sent Events). Binds to 127.0.0.1 by default.

Safety:
- Every change (POST/DELETE) needs the page's one-time token, so other websites can't press
  buttons in your app; requests for other host names are refused (DNS rebinding).
- If you bind to anything but this computer, a DASHBOARD_PASSWORD is required.
- Account logins go into the encrypted vault and are never sent back to the page.
- Real money can't be switched on from here: that stays a manual step with three switches.
"""
import base64
import calendar
import ipaddress
import json
import mimetypes
import os
import secrets
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .. import __version__
from ..config import live_trading_allowed, load_config
from ..journal import Journal

STATIC = os.path.join(os.path.dirname(__file__), "static")
MAX_BODY = 256 * 1024


def _is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


# ---- background work --------------------------------------------------------------

class Jobs:
    def __init__(self):
        self.items, self.lock = {}, threading.Lock()

    def start(self, kind, fn):
        jid = secrets.token_hex(4)
        job = {"id": jid, "kind": kind, "status": "running", "progress": "starting",
               "started": time.strftime("%H:%M:%S"), "result": None, "error": None}
        with self.lock:
            self.items[jid] = job
            for old in sorted(self.items.values(), key=lambda j: j["started"])[:-30]:
                self.items.pop(old["id"], None)

        def run():
            try:
                job["result"] = fn(lambda msg: job.__setitem__("progress", str(msg)))
                job["status"] = "done"
            except Exception as e:
                job["status"], job["error"] = "failed", f"{type(e).__name__}: {e}"
                traceback.print_exc()
        threading.Thread(target=run, daemon=True, name=f"job-{kind}").start()
        return job

    def get(self, jid):
        return self.items.get(jid)

    def running(self, kind):
        return any(j["kind"] == kind and j["status"] == "running" for j in self.items.values())


class AgentRunner:
    """Runs multi-coin paper trading in a thread, started and stopped from the app."""

    def __init__(self, journal):
        self.journal = journal
        self.thread, self.stop_event, self.started_at, self.error = None, None, None, None
        self.engine = None
        self.stopped_at = 0.0

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self):
        if self.running:
            return False
        from ..paper import run_portfolio_feed
        cfg = load_config()
        self.stop_event = threading.Event()
        self.error = None

        def run():
            try:
                run_portfolio_feed(cfg, stop_event=self.stop_event, journal=self.journal,
                                   on_engine=lambda e: setattr(self, "engine", e))
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
                self.journal.set("last_error", self.error)
        self.thread = threading.Thread(target=run, daemon=True, name="paper-agent")
        self.started_at = time.strftime("%Y-%m-%d %H:%M")
        self.thread.start()
        return True

    def stop(self, wait=10):
        if not self.running:
            return False
        self.stop_event.set()
        self.thread.join(wait)
        self.stopped_at = time.time()
        return True

    def restart(self):
        was = self.running
        if was:
            self.stop()
            self.start()
        return was

    def status(self):
        hb = self.journal.get("heartbeat")
        elsewhere = False
        if not self.running and hb:
            try:
                t = calendar.timegm(time.strptime(hb, "%Y-%m-%d %H:%M:%S"))
                elsewhere = time.time() - t < 180 and t > self.stopped_at + 1
            except ValueError:
                pass
        return {"running": self.running, "started_at": self.started_at if self.running else None,
                "elsewhere": elsewhere, "heartbeat": hb, "error": self.error}


# ---- the app ------------------------------------------------------------------------

class App:
    def __init__(self, journal=None, vault=None):
        self.cfg = load_config()
        self.journal = journal or Journal(self.cfg["db_path"])
        self.runner = AgentRunner(self.journal)
        self.jobs = Jobs()
        self.csrf = secrets.token_urlsafe(24)
        if vault is None:
            from ..vault import Vault
            vault = Vault()
        self.vault = vault

    def reload(self):
        self.cfg = load_config()

    # GET -------------------------------------------------------------------------
    def overview(self):
        ok, why = live_trading_allowed(self.cfg)
        return {
            "version": __version__,
            "state": self.journal.get("state", {}) or {},
            "control": self.journal.get("control", {}) or {},
            "last_error": self.journal.get("last_error"),
            "agent": self.runner.status(),
            "live": {"on": ok, "reason": why},
            "fear_greed": self.journal.get("fear_greed"),
            "coin_news": (self.journal.get("coin_news") or [])[:12],
            "trade_count": len(self.journal.trades(limit=100000)),
            "exchanges": self.cfg["exchanges"],
            "currency": self.cfg["account_currency"],
            "server_time": time.strftime("%Y-%m-%d %H:%M:%S"),
        }

    def exchanges(self):
        from ..catalog import catalog_summary, exchange_catalog
        return {"summary": catalog_summary(), "selected": self.cfg["exchanges"],
                "items": exchange_catalog()}

    def news(self, q):
        coin = (q.get("coin") or [None])[0]
        hours = int((q.get("hours") or ["48"])[0])
        return {"items": self.journal.news(limit=300, coin=coin, hours=hours),
                "sources": self.journal.get("scraper_status", {}) or {},
                "coins": self.journal.get("coin_news") or [],
                "fear_greed": self.journal.get("fear_greed"),
                "collecting": self.jobs.running("news")}

    # actions ---------------------------------------------------------------------
    def scrape_now(self):
        from ..news import NewsService
        cfg = load_config()
        cfg["news"].setdefault("scraper", {})["enabled"] = True

        def work(say):
            say("collecting headlines")
            svc = NewsService(cfg, journal=self.journal)
            st = self.journal.get("state") or {}
            svc.coins = sorted({w.get("coin", "").split(":")[-1].split("/")[0]
                                for w in st.get("watchlist", []) if w.get("coin")}) or ["BTC", "ETH", "SOL"]
            items = svc.scrape()
            from ..news import fetch_fear_greed
            self.journal.set("fear_greed", fetch_fear_greed())
            return {"items": len(items)}
        return self.jobs.start("news", work)

    def backtest(self, body):
        from ..lab import run_lab
        src = body.get("source", "demo")
        if src not in ("demo", "real"):
            raise ValueError("source must be demo or real")
        days = max(30, min(int(body.get("days", 365)), 2000))
        top_n = max(1, min(int(body.get("top_n", 10)), 40))
        ov = {}
        if body.get("exchanges"):
            ov["exchanges"] = [str(x) for x in body["exchanges"]][:5]
        if body.get("top_k"):
            ov.setdefault("scan", {})["top_k"] = max(1, min(int(body["top_k"]), 20))
        if body.get("risk_per_trade"):
            ov.setdefault("risk", {})["risk_per_trade"] = max(0.001, min(float(body["risk_per_trade"]), 0.05))
        if "scan" in body:
            ov.setdefault("scan", {})["enabled"] = bool(body["scan"])
        cfg = load_config()
        return self.jobs.start("backtest", lambda say: run_lab(cfg, src, days, top_n,
                                                                int(body.get("seed", 7)), ov, say))

    def account_balance_all(self):
        def work(say):
            out, total = [], 0.0
            for a in self.vault.list_accounts():
                say(f"reading {a['label']}")
                r = self.vault.balance(a["id"], self.cfg["account_currency"])
                r.update(id=a["id"], label=a["label"], exchange=a["exchange"])
                out.append(r)
                total += r.get("total", 0.0) if r.get("ok") else 0.0
            return {"accounts": out, "total": total, "currency": self.cfg["account_currency"]}
        return self.jobs.start("balances", work)


def make_handler(app: App, password=""):
    allowed_hosts = None

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        # ---- plumbing -----------------------------------------------------------
        def _host_ok(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            ok = _is_loopback(host) or host == app.cfg["dashboard"]["host"] or bool(password)
            if not ok:
                self._send(403, {"error": "unknown host name"})
            return ok

        def _auth(self):
            if not password:
                return True
            hdr = self.headers.get("Authorization", "")
            if hdr.startswith("Basic "):
                try:
                    _, pw = base64.b64decode(hdr[6:]).decode().split(":", 1)
                    if secrets.compare_digest(pw, password):
                        return True
                except Exception:
                    pass
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="crypto-agent"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return False

        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, (bytes, str)):
                body = json.dumps(body, default=str)
            data = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            if ctype.startswith("text/html"):
                self.send_header("Content-Security-Policy",
                                 "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                 "script-src 'self'; connect-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("request too large")
            raw = self.rfile.read(n) if n else b"{}"
            return json.loads(raw or b"{}")

        def _guard(self):
            if not (self._host_ok() and self._auth()):
                return False
            if not secrets.compare_digest(self.headers.get("X-CSRF-Token", ""), app.csrf):
                self._send(403, {"error": "missing page token; reload the page"})
                return False
            return True

        # ---- GET ------------------------------------------------------------------
        def do_GET(self):
            if not (self._host_ok() and self._auth()):
                return
            from urllib.parse import parse_qs, urlparse
            u = urlparse(self.path)
            p, q = u.path, parse_qs(u.query)
            try:
                if p in ("/", "/index.html"):
                    with open(os.path.join(STATIC, "index.html"), "r", encoding="utf-8") as f:
                        html = f.read().replace("__CSRF__", app.csrf).replace("__VERSION__", __version__)
                    return self._send(200, html, "text/html; charset=utf-8")
                if p.startswith("/static/"):
                    name = os.path.basename(p)
                    fp = os.path.join(STATIC, name)
                    if not os.path.isfile(fp):
                        return self._send(404, {"error": "not found"})
                    with open(fp, "rb") as f:
                        ct = mimetypes.guess_type(name)[0] or "application/octet-stream"
                        if ct.startswith("text/") or ct.endswith("javascript"):
                            ct += "; charset=utf-8"
                        return self._send(200, f.read(), ct)
                if p == "/api/stream":
                    return self._stream()
                if p == "/api/overview":
                    return self._send(200, app.overview())
                if p == "/api/trades":
                    return self._send(200, app.journal.trades(limit=500))
                if p == "/api/blocked":
                    return self._send(200, app.journal.blocked(limit=300))
                if p == "/api/equity":
                    return self._send(200, app.journal.equity_curve())
                if p == "/api/exchanges":
                    return self._send(200, app.exchanges())
                if p == "/api/accounts":
                    return self._send(200, {"accounts": app.vault.list_accounts(),
                                            "vault_mode": "password" if os.environ.get("VAULT_PASSWORD") else "keyfile"})
                if p == "/api/news":
                    return self._send(200, app.news(q))
                if p == "/api/settings":
                    from ..settings import describe
                    app.reload()
                    return self._send(200, {"fields": describe(app.cfg)})
                if p.startswith("/api/jobs/"):
                    job = app.jobs.get(p.rsplit("/", 1)[-1])
                    return self._send(200 if job else 404, job or {"error": "no such job"})
                return self._send(404, {"error": "not found"})
            except Exception as e:
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def _stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            try:
                for _ in range(1800):            # about an hour, then the page reconnects
                    data = json.dumps(app.overview(), default=str)
                    self.wfile.write(f"event: overview\ndata: {data}\n\n".encode())
                    self.wfile.flush()
                    time.sleep(2)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        # ---- POST / DELETE --------------------------------------------------------
        def do_POST(self):
            if not self._guard():
                return
            p = self.path.split("?")[0]
            try:
                body = self._body()
                ctl = app.journal.get("control", {}) or {}
                if p in ("/api/kill", "/api/close_all", "/api/resume"):
                    if p == "/api/kill":
                        ctl["kill"] = True
                    elif p == "/api/close_all":
                        ctl["close_all"] = True
                    else:
                        ctl.update(resume=True, kill=False)
                    app.journal.set("control", ctl)
                    return self._send(200, {"ok": True, "control": ctl})
                if p == "/api/agent/start":
                    if app.runner.status()["elsewhere"]:
                        return self._send(409, {"error": "the agent is already running in another window"})
                    return self._send(200, {"ok": app.runner.start(), "agent": app.runner.status()})
                if p == "/api/agent/stop":
                    return self._send(200, {"ok": app.runner.stop(), "agent": app.runner.status()})
                if p == "/api/settings":
                    from ..settings import SettingsError, apply
                    try:
                        apply(body.get("changes", {}))
                    except SettingsError as e:
                        return self._send(400, {"error": str(e)})
                    app.reload()
                    restarted = app.runner.restart()
                    return self._send(200, {"ok": True, "restarted": restarted})
                if p == "/api/exchanges/select":
                    from ..settings import SettingsError, apply
                    try:
                        apply({"exchanges": body.get("exchanges", [])})
                    except SettingsError as e:
                        return self._send(400, {"error": str(e)})
                    app.reload()
                    return self._send(200, {"ok": True, "selected": app.cfg["exchanges"],
                                            "restarted": app.runner.restart()})
                if p == "/api/accounts":
                    from ..vault import VaultError
                    if not (_is_loopback(app.cfg["dashboard"]["host"]) or password):
                        return self._send(403, {"error": "set DASHBOARD_PASSWORD before adding accounts on a server"})
                    try:
                        aid = app.vault.add_account(body.get("exchange", ""), body.get("label", ""),
                                                    body.get("credentials", {}), bool(body.get("testnet")))
                    except VaultError as e:
                        return self._send(400, {"error": str(e)})
                    return self._send(200, {"ok": True, "id": aid})
                if p.startswith("/api/accounts/") and p.endswith("/test"):
                    aid = p.split("/")[3]
                    return self._send(200, app.vault.balance(aid, app.cfg["account_currency"]))
                if p == "/api/accounts/balances":
                    return self._send(200, app.account_balance_all())
                if p == "/api/news/refresh":
                    if app.jobs.running("news"):
                        return self._send(409, {"error": "already collecting"})
                    return self._send(200, app.scrape_now())
                if p == "/api/backtest":
                    if app.jobs.running("backtest"):
                        return self._send(409, {"error": "a backtest is already running"})
                    return self._send(200, app.backtest(body))
                return self._send(404, {"error": "not found"})
            except (ValueError, KeyError) as e:
                return self._send(400, {"error": str(e)})
            except Exception as e:
                return self._send(500, {"error": f"{type(e).__name__}: {e}"})

        def do_DELETE(self):
            if not self._guard():
                return
            p = self.path.split("?")[0]
            if p.startswith("/api/accounts/"):
                from ..vault import VaultError
                try:
                    app.vault.remove_account(p.rsplit("/", 1)[-1])
                except VaultError as e:
                    return self._send(404, {"error": str(e)})
                return self._send(200, {"ok": True})
            return self._send(404, {"error": "not found"})
    return H


def serve(config=None, journal=None, open_browser=False):
    app = App(journal=journal)
    d = app.cfg["dashboard"]
    pw = os.environ.get(d.get("password_env", "DASHBOARD_PASSWORD"), "")
    if not _is_loopback(d["host"]) and not pw:
        raise SystemExit(f"Refusing to serve on {d['host']} without DASHBOARD_PASSWORD set.")
    srv = ThreadingHTTPServer((d["host"], d["port"]), make_handler(app, pw))
    srv.daemon_threads = True
    url = f"http://{'127.0.0.1' if d['host'] in ('0.0.0.0', '::') else d['host']}:{d['port']}"
    print(f"[app] {url}  password {'on' if pw else 'OFF (fine on this computer only)'}")
    if app.cfg.get("app", {}).get("autostart_agent"):
        app.runner.start()
        print("[app] paper trading started")
    if open_browser:
        import webbrowser
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    finally:
        app.runner.stop()
