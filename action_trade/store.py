"""Delta Exchange India market data, kept in a local SQLite file. Public endpoints only; no API key, no orders."""
import email.utils
import json
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

API = "https://api.india.delta.exchange/v2"
SECONDS = {"1m": 60, "30m": 1800, "1h": 3600}
OFFSET = {"seconds": 0.0}  # how far this computer's clock is behind Delta's


def clock():
    """The true time. A wrong computer clock is corrected with the time in Delta's replies."""
    return time.time() + OFFSET["seconds"]


def learn(headers):
    if not headers.get("Date"): return
    gap = email.utils.parsedate_to_datetime(headers["Date"]).timestamp() + int(headers.get("Age") or 0) + 0.5 - time.time()
    OFFSET["seconds"] = gap if abs(gap) > 3 else 0.0


def get(path, **params):
    url = f"{API}/{path}" + ("?" + urllib.parse.urlencode(params) if params else "")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "action-trade"}), timeout=15) as r:
                answer = json.load(r)["result"]; learn(r.headers)
                return answer
        except Exception as e:
            error = e
            time.sleep(1 + attempt)
    raise ConnectionError(f"Delta request failed: {error}")


def closed(rows, seconds, now):
    """Drop candles that are still forming, the invented flat candles Delta returns for future times, and any without all prices."""
    return [c for c in rows or [] if c["time"] + seconds <= now and all(c.get(k) for k in ("open", "high", "low", "close"))]


class Store:
    def __init__(self, file):
        self.db = sqlite3.connect(file, check_same_thread=False)
        self.lock = threading.Lock()
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS candles(series TEXT, time INTEGER, open REAL, high REAL, low REAL, close REAL, PRIMARY KEY(series, time)) WITHOUT ROWID;
            CREATE TABLE IF NOT EXISTS signals(id TEXT PRIMARY KEY, first_seen INTEGER, on_time INTEGER, alerted INTEGER DEFAULT 0, body TEXT);
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);""")

    def meta(self, key, default=None):
        """Read a value, saving the default the first time."""
        with self.lock, self.db:
            if default is not None: self.db.execute("INSERT OR IGNORE INTO meta VALUES(?,?)", (key, str(default)))
            row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row and row[0]

    def set_meta(self, key, value):
        with self.lock, self.db: self.db.execute("INSERT OR REPLACE INTO meta VALUES(?,?)", (key, str(value)))

    def last(self, series):
        with self.lock:
            return self.db.execute("SELECT max(time) FROM candles WHERE series=?", (series,)).fetchone()[0]

    def sync(self, symbol, resolution, since, fetch=get, now=None):
        """Fetch what is missing. The last two hours are read again in case a candle was corrected."""
        now, sec = now or clock(), SECONDS[resolution]
        series, last = f"{symbol}_{resolution}", self.last(f"{symbol}_{resolution}")
        if last and last + sec > now + 60:  # saved while the clock was ahead
            with self.lock, self.db: self.db.execute("DELETE FROM candles WHERE series=? AND time>?", (series, now - sec))
            last = self.last(series)
        start = max(since, last - 7200) if last else since
        step = sec * 1900
        spans = [(a, min(a + step, int(now))) for a in range(int(start), int(now), step)]
        with ThreadPoolExecutor(4) as pool:
            parts = list(pool.map(lambda s: fetch("history/candles", symbol=symbol, resolution=resolution, start=s[0], end=s[1]), spans))
        rows = [(series, c["time"], c["open"], c["high"], c["low"], c["close"]) for p in parts for c in closed(p, sec, now)]
        with self.lock, self.db:
            self.db.executemany("INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?)", rows)
        return self.last(series)

    def frame(self, series):
        with self.lock:
            rows = self.db.execute("SELECT time, open, high, low, close FROM candles WHERE series=? ORDER BY time", (series,)).fetchall()
        d = pd.DataFrame(rows, columns=["time", "open", "high", "low", "close"])
        d.index = pd.to_datetime(d.pop("time"), unit="s", utc=True)
        return d.astype(float)

    def signals(self, symbol):
        """Every saved signal of one market, by id."""
        with self.lock:
            rows = self.db.execute("SELECT id, first_seen, on_time, alerted, body FROM signals WHERE id LIKE ?", (symbol + "|%",)).fetchall()
        return {r[0]: dict(first_seen=r[1], on_time=bool(r[2]), alerted=r[3], body=json.loads(r[4])) for r in rows}

    def save_signal(self, key, first_seen, on_time, body, alerted=0):
        """alerted: 0 nothing sent, 1 signal sent, 2 result sent."""
        with self.lock, self.db:
            self.db.execute("""INSERT INTO signals VALUES(?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                body=excluded.body, alerted=max(alerted, excluded.alerted)""", (key, first_seen, int(on_time), alerted, json.dumps(body)))
