"""SQLite journal: every trade, every blocked order, equity, and dashboard controls."""
import json
import os
import sqlite3
import threading
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (id INTEGER PRIMARY KEY, ts TEXT, mode TEXT, symbol TEXT,
  side TEXT, qty REAL, price REAL, fee REAL, pnl REAL, strategy TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS blocked (id INTEGER PRIMARY KEY, ts TEXT, symbol TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS equity (ts TEXT PRIMARY KEY, equity REAL);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS news_items (id TEXT PRIMARY KEY, ts TEXT, source TEXT, title TEXT,
  url TEXT, coins TEXT, mood TEXT, risk TEXT, flags TEXT);
CREATE INDEX IF NOT EXISTS news_ts ON news_items(ts);
"""


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class Journal:
    def __init__(self, path=":memory:"):
        if path != ":memory:":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        with self.lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def _exec(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            self.conn.commit()
            return cur

    def _rows(self, sql, args=()):
        with self.lock:
            cur = self.conn.execute(sql, args)
            cols = [c[0] for c in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def trade(self, ts, mode, fill, strategy, reason):
        self._exec("INSERT INTO trades(ts,mode,symbol,side,qty,price,fee,pnl,strategy,reason)"
                   " VALUES(?,?,?,?,?,?,?,?,?,?)",
                   (str(ts), mode, fill.symbol, fill.side, fill.qty, fill.price, fill.fee,
                    fill.pnl, strategy, reason))

    def block(self, ts, symbol, reason):
        self._exec("INSERT INTO blocked(ts,symbol,reason) VALUES(?,?,?)", (str(ts), symbol, reason))

    def equity(self, ts, value):
        self._exec("INSERT OR REPLACE INTO equity(ts,equity) VALUES(?,?)", (str(ts), value))

    def set(self, k, v):
        self._exec("INSERT OR REPLACE INTO kv(k,v) VALUES(?,?)", (k, json.dumps(v)))

    def get(self, k, default=None):
        r = self._rows("SELECT v FROM kv WHERE k=?", (k,))
        return json.loads(r[0]["v"]) if r else default

    def trades(self, limit=200):
        return self._rows("SELECT * FROM trades ORDER BY id DESC LIMIT ?", (limit,))

    def blocked(self, limit=100):
        return self._rows("SELECT * FROM blocked ORDER BY id DESC LIMIT ?", (limit,))

    def equity_curve(self, limit=2000):
        rows = self._rows("SELECT ts, equity FROM equity ORDER BY ts DESC LIMIT ?", (limit,))
        return rows[::-1]

    def add_news(self, items, keep_days=14):
        with self.lock:
            self.conn.executemany(
                "INSERT OR IGNORE INTO news_items(id,ts,source,title,url,coins,mood,risk,flags)"
                " VALUES(?,?,?,?,?,?,?,?,?)",
                [(i["id"], i["ts"], i["source"], i["title"], i.get("url"), json.dumps(i["coins"]),
                  i["mood"], i["risk"], json.dumps(i.get("flags", []))) for i in items])
            self.conn.execute("DELETE FROM news_items WHERE ts < datetime('now', ?)",
                              (f"-{int(keep_days)} days",))
            self.conn.commit()

    def news(self, limit=200, coin=None, hours=None):
        sql, args = "SELECT * FROM news_items", []
        where = []
        if hours:
            where.append("ts >= datetime('now', ?)")
            args.append(f"-{int(hours)} hours")
        if coin:
            where.append("coins LIKE ?")
            args.append(f'%"{coin}"%')
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY ts DESC, id LIMIT ?"
        args.append(limit)
        rows = self._rows(sql, tuple(args))
        for r in rows:
            r["coins"] = json.loads(r["coins"] or "[]")
            r["flags"] = json.loads(r["flags"] or "[]")
        return rows

    def clear(self):
        for t in ("trades", "blocked", "equity", "kv", "news_items"):
            self._exec(f"DELETE FROM {t}")
