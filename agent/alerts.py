"""Phone alerts through your own Telegram bot. Off unless both environment variables are set:

  TELEGRAM_BOT_TOKEN   from @BotFather when you create a bot
  TELEGRAM_CHAT_ID     your chat with that bot (send it a message, then open
                       https://api.telegram.org/bot<TOKEN>/getUpdates and copy "chat":{"id":...})

Alerts go only to that one chat. Failures never stop trading.
"""
import json
import os
import threading
import urllib.parse
import urllib.request


class Alerts:
    def __init__(self, config=None, sender=None, environ=None):
        env = os.environ if environ is None else environ
        a = (config or {}).get("alerts", {})
        self.token = env.get(a.get("token_env", "TELEGRAM_BOT_TOKEN"), "")
        self.chat = env.get(a.get("chat_env", "TELEGRAM_CHAT_ID"), "")
        self.events = set(a.get("events", ["trade", "blocked_stop", "status", "error"]))
        self.enabled = bool(self.token and self.chat) or sender is not None
        self.sender = sender or self._telegram
        self.last_status = None
        self.sent = 0

    def _telegram(self, text):
        data = urllib.parse.urlencode({"chat_id": self.chat, "text": text[:3900]}).encode()
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=10).read()

    def send(self, kind, text):
        if not self.enabled or kind not in self.events:
            return False
        def go():
            try:
                self.sender(text)
            except Exception:
                pass
        if self.sender == self._telegram:
            threading.Thread(target=go, daemon=True).start()
        else:
            go()
        self.sent += 1
        return True

    # ---- formatted events ---------------------------------------------------
    def trade(self, mode, fill, strategy, reason):
        tag = "PAPER" if mode == "paper" else "LIVE"
        pnl = f"  P/L {fill.pnl:+.2f}" if fill.side == "sell" else ""
        return self.send("trade", f"[{tag}] {fill.side.upper()} {fill.symbol} {fill.qty:.6g} @ "
                                  f"{fill.price:.6g}{pnl}\n{strategy}: {reason[:300]}")

    def status(self, status, equity):
        if status == self.last_status:
            return False
        first = self.last_status is None
        self.last_status = status
        if first and status == "running":
            return False
        return self.send("status", f"Agent status: {status}\nAccount value {equity:.2f}")

    def error(self, text):
        return self.send("error", f"Agent error: {text[:500]}")
