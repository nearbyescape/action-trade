"""Keeps data current, runs the rule, logs paper trades and sends alerts."""
import json
import logging
import os
import threading
import time
import urllib.parse
import urllib.request

import pandas as pd

from . import calendars, strategy as st
from .store import Store, clock, get

log = logging.getLogger("action_trade")
IST = "Asia/Kolkata"
MARKETS = {
    "XAUTUSD": dict(name="Gold", contract=0.001, unit="oz", listed=1776422700, cost=1.5, funding=0.005, core=("1h", "4h"), second=("1h", "4h")),
    "SLVONUSD": dict(name="Silver", contract=0.1, unit="SLV token", listed=1772109205, cost=5.0, funding=0.01, core=(), second=()),
}
TIMEFRAMES = ("30m", "1h", "4h", "1d")
ON_TIME = 600  # a signal first seen later than this is shown, but never counted as a live paper trade
STALE = 300
ALARM = 900  # tell the phone when prices have been missing this long
DEFAULTS = dict(mode="active", risk=1000.0, rate=85.0, tests=True)


def secs(t): return None if t is None or t != t else int(pd.Timestamp(t).timestamp())
def num(x, n=4): return None if x is None or x != x else round(float(x), n)


class Service:
    def __init__(self, file, fetch=get):
        self.store, self.fetch, self.view, self.error = Store(file), fetch, {}, None
        self.events = calendars.events()
        self.event_index = pd.DatetimeIndex([t for t, _ in self.events])
        self.live_since = self.store.meta("live_since")  # set at the first full check, when the true time is known
        self.live_since = self.live_since and int(self.live_since)
        self.stop = threading.Event()
        self.computed = {}
        self.settings = {**DEFAULTS, **json.loads(self.store.meta("settings", "{}"))}
        self.quotes, self.quoted, self.quote_lock = {}, 0, threading.Lock()
        self.bad_since, self.alarmed = None, False

    # ----- data -----
    def update(self, symbol):
        m = MARKETS[symbol]
        for r in ("30m", "1m"): self.store.sync(symbol, r, m["listed"] - 3600, self.fetch)
        self.store.sync(f"FUNDING:{symbol}", "1h", m["listed"] - 3600, self.fetch)

    def ticker(self, symbol):
        """The latest price, or None when Delta does not give one."""
        try:
            t = self.fetch(f"tickers/{symbol}"); q = t.get("quotes") or {}; float(t["close"])
        except Exception as e:
            log.warning("no latest price for %s: %s", symbol, e); return None
        return dict(price=num(t.get("close")), bid=num(q.get("best_bid")), ask=num(q.get("best_ask")), change=num(t.get("ltp_change_24h"), 2))

    def prices(self):
        """Latest prices, asked for at most every 4 seconds however many screens are open."""
        if time.time() - self.quoted > 4 and self.quote_lock.acquire(blocking=False):
            try:
                new = {s: q for s in MARKETS if (q := self.ticker(s))}
                if new: self.quotes, self.quoted = new, time.time()
            finally:
                self.quote_lock.release()
        return dict(time=int(self.quoted + clock() - time.time()), prices=self.quotes)

    def change_settings(self, new):
        s = {**self.settings, **{k: v for k, v in new.items() if k in DEFAULTS}}
        if s["mode"] not in ("focused", "active") or not isinstance(s["tests"], bool): raise ValueError("Unknown setting")
        s["risk"], s["rate"] = float(s["risk"]), float(s["rate"])
        if not (0 < s["risk"] <= 1e8 and 0 < s["rate"] <= 1e4): raise ValueError("Risk and rate must be above zero")
        self.store.set_meta("settings", json.dumps(s)); self.settings = s
        return s

    # ----- rule -----
    def analyse(self, symbol):
        m = MARKETS[symbol]
        raw, path = self.store.frame(f"{symbol}_30m"), self.store.frame(f"{symbol}_1m")
        end30, end1 = raw.index[-1] + pd.Timedelta("30min"), path.index[-1] + pd.Timedelta("1min")
        now = end1 if end1.floor("30min") <= end30 else end30  # never judge a candle before all of it has arrived
        path = path[path.index < now]
        base = st.open_only(raw[raw.index < now])
        funding = self.store.frame(f"FUNDING:{symbol}_1h")["close"]
        trades, frames = [], {}
        for tf in TIMEFRAMES:
            t = st.simulate(base, path, tf, m["cost"], self.event_index, funding, m["funding"], now=now, second=tf in m["second"])
            frames[tf] = st.resample(base, tf, now)
            trades += [self.row(symbol, tf, x) for x in t.to_dict("records")]
        return dict(now=now, trades=trades, frames=frames, path=path, funding=funding, plan=self.plan(symbol, frames, trades, now))

    def row(self, symbol, tf, x):
        return dict(id=f"{symbol}|{tf}|{secs(x['signal_time'])}", symbol=symbol, metal=MARKETS[symbol]["name"], tf=tf, core=tf in MARKETS[symbol]["core"],
                    signal=secs(x["signal_time"]), time=secs(x["entry_time"]), side="BUY" if x["side"] > 0 else "SELL", entry=num(x["entry"]), stop=num(x["stop"]),
                    target=num(x["target"]), result=x["result"], reason=x["reason"], exit_time=secs(x["exit_time"]), exit=num(x["exit"]), R=num(x["net_R"], 3), extra=bool(x["extra"]), risk_pct=num(x["risk_pct"], 2))

    def plan(self, symbol, frames, trades, now):
        """What would trigger the next signal on each timeframe, or why nothing can."""
        trend, level, out = {}, {}, []
        for tf in TIMEFRAMES:
            t, _, _, level[tf] = st.structure(frames[tf], levels=True)
            trend[tf] = int(t[-1]) if len(t) else 0
        for tf in TIMEFRAMES:
            sec, need, lv = st.RULE[tf][1], [trend[k] for k in st.HIGHER[tf]], level[tf]
            due = now.floor(st.RULE[tf][0]) + pd.Timedelta(seconds=sec)
            why = next((k for k, v in st.exclusions(pd.DatetimeIndex([due]), sec, self.event_index).items() if v[0]), None)
            side = (need[0] if len(set(need)) == 1 else 0) if need else trend[tf]
            price, stop = (lv["high"], lv["low"]) if side > 0 else (lv["low"], lv["high"]) if side < 0 else (None, None)
            fresh = lv["high_unbroken"] if side > 0 else lv["low_unbroken"] if side < 0 else False
            live = [x["extra"] for x in trades if x["tf"] == tf and x["result"] == "open"]
            busy, second = False in live, tf in MARKETS[symbol]["second"] and True not in live
            can = "no trend" if not side else "waiting for swing" if not fresh else "blocked" if why else "ready"
            state = "trade open" if busy else can
            out.append(dict(tf=tf, side={1: "BUY", -1: "SELL", 0: None}[side], price=num(price), stop=num(stop), state=state, second=can if busy and second else None, blocked=why, next_close=secs(due), core=tf in MARKETS[symbol]["core"]))
        return dict(trend={k: {1: "up", -1: "down", 0: "none"}[v] for k, v in trend.items()}, steps=out)

    def market_status(self, now):
        """Whether 1h signals are allowed now, and when that next changes."""
        hours = pd.date_range(now.floor("1h") + pd.Timedelta("1h"), periods=24 * 8, freq="1h")
        why = st.exclusions(hours, 3600, self.event_index)
        reason = [next((k for k, v in why.items() if v[i]), None) for i in range(len(hours))]
        change = next((i for i, r in enumerate(reason) if (r is None) != (reason[0] is None)), None)
        name = reason[0]
        if name == "holiday":
            day = (hours[0].tz_convert(st.NEW_YORK) - pd.Timedelta(seconds=1)).strftime("%Y-%m-%d"); name = st.HOLIDAY_NAMES.get(day, "Holiday")
        return dict(open=reason[0] is None, reason=name, changes=secs(hours[change]) if change is not None else None)

    # ----- paper log and alerts -----
    def record(self, symbol, found, wall, held=False):
        """The paper record of one market: its rows, and those still to be alerted.
        What was decided when a signal was first seen stays: a skipped signal stays skipped, and a trade keeps its stop and target and is
        followed to its end, even if Delta corrects a candle afterwards. While held (old prices or calendar), nothing new is logged."""
        known, rows, due = self.store.signals(symbol), [], []
        now = {t["id"]: dict(t) for t in found["trades"]}
        for key in [*now, *(k for k, s in known.items() if k not in now and s["body"]["result"] != "skipped")]:
            new, seen = now.get(key), known.get(key)
            if not seen and (new["signal"] < self.live_since or held):
                rows.append({**new, "source": "backtest" if new["signal"] < self.live_since else "missed"}); continue
            if not seen: t, on_time = new, -120 <= wall - new["signal"] <= ON_TIME and not new["exit_time"]
            else:
                t, on_time, was = seen["body"], seen["on_time"], seen["body"]["result"]
                if was == "pending" and new and new["result"] != "skipped": t = new
                elif was in ("pending", "open"): t = self.follow(symbol, t, found)
            if not seen or t["result"] != was: self.store.save_signal(key, int(wall), on_time, t)
            alerted = seen["alerted"] if seen else 0
            t = {**t, "source": "live" if on_time else "missed"}; rows.append(t)
            if on_time and not alerted and not held and t["result"] in ("pending", "open") and wall - t["signal"] <= ON_TIME: due.append(t)
            if alerted == 1 and t["result"] in ("win", "loss") and wall - t["exit_time"] < 86400: due.append(t)
        return rows, due

    def follow(self, symbol, t, found):
        """Where a saved trade stands now, by the stop and target it was announced with."""
        m, path = MARKETS[symbol], found["path"]
        a = path.index.searchsorted(pd.Timestamp(t["time"], unit="s", tz="UTC"))
        if a >= len(path): return t
        end = st.follow(path, a, 1 if t["side"] == "BUY" else -1, t["entry"], t["stop"], t["target"], abs(t["entry"] - t["stop"]), m["cost"], found["funding"], m["funding"])
        if end is None: return {**t, "result": "open"}
        return {**t, "result": end["result"], "exit_time": secs(path.index[end["at"]]), "exit": num(end["exit"]), "R": num(end["net_R"], 3)}

    def send(self, text):
        token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT")
        if not (token and chat): return False
        body = urllib.parse.urlencode(dict(chat_id=chat, text=text)).encode()
        base = os.getenv("TELEGRAM_API", "https://api.telegram.org")
        try:
            urllib.request.urlopen(f"{base}/bot{token}/sendMessage", body, timeout=10).read()
        except Exception as e:
            log.warning("Telegram alert failed: %s", type(e).__name__)  # never log the URL: it contains the token
            return False
        return True

    def alert(self, t):
        if (t["extra"] and self.settings["mode"] != "active") or (not t["core"] and not self.settings["tests"]): return False
        done = t["result"] in ("win", "loss")
        when = pd.Timestamp(t["exit_time"] if done else t["signal"], unit="s", tz="UTC").tz_convert(IST).strftime("%d %b %H:%M IST")
        head = f"PAPER {'signal' if t['core'] else 'test signal'}: {t['side']} {t['metal']} ({t['symbol']}) {t['tf']}{', second trade' if t['extra'] else ''}"
        body = (f"{'Target' if t['result'] == 'win' else 'Stop'} hit at {t['exit']:.2f}: {t['R']:+.2f}R" if done
                else f"Entry about {t['entry']:.2f}\nStop {t['stop']:.2f}\nTarget {t['target']:.2f} (1:2)")
        if not self.send(f"{head}\n{body}\n{when}"): return False
        self.store.save_signal(t["id"], int(time.time()), True, {k: v for k, v in t.items() if k != "source"}, alerted=2 if done else 1)
        return True

    def watch(self, wall):
        """One message when prices stop for a while, and one when they are back."""
        if self.view.get("healthy") and not self.error:
            if self.alarmed and self.send("Action Trade: prices are back. Signals are on again."): self.alarmed = False
            if not self.alarmed: self.bad_since = None
            return
        self.bad_since = self.bad_since or wall
        if not self.alarmed and wall - self.bad_since >= ALARM:
            self.alarmed = self.send("Action Trade: no new prices for 15 minutes. New signals are on hold until they return.")

    # ----- loop -----
    def tick(self, wall=None):
        """One full check. A problem with silver, which is only a test market, never stops gold."""
        rows, due = [], []
        expired = lambda: pd.Timestamp(wall, unit="s", tz="UTC") > calendars.coverage_end()
        stale = lambda symbol: wall - self.computed[symbol][1]["now"].timestamp() > STALE
        given = wall; wall = given or clock()
        for symbol, m in MARKETS.items():
            try:
                self.update(symbol)
                wall = given or clock()  # the first reply corrects a wrong clock
                key = (self.store.last(f"{symbol}_1m"), self.store.last(f"{symbol}_30m"))
                if self.computed.get(symbol, (None,))[0] != key: self.computed[symbol] = (key, self.analyse(symbol))
                if self.live_since is None: self.live_since = int(self.store.meta("live_since", int(wall)))
                new, tell = self.record(symbol, self.computed[symbol][1], wall, stale(symbol) or expired())
                rows += new; due += tell
            except Exception:
                if m["core"]: raise
                log.exception("%s failed", symbol)
                rows += [t for t in self.view.get("trades", []) if t["symbol"] == symbol]
        ready = [s for s in MARKETS if s in self.computed]; main = [s for s in ready if MARKETS[s]["core"]]
        now = pd.Timestamp(wall, unit="s", tz="UTC")
        ahead = [dict(time=secs(t), name=n, kind="news") for t, n in self.events if now <= t <= now + pd.Timedelta("45D")]
        ahead += [dict(time=secs(pd.Timestamp(d, tz=st.NEW_YORK)), name=n, kind="holiday") for d, n in st.HOLIDAY_NAMES.items()
                  if now - pd.Timedelta("1D") <= pd.Timestamp(d, tz=st.NEW_YORK) <= now + pd.Timedelta("45D")]
        rows.sort(key=lambda t: -t["signal"])
        price = lambda s: self.ticker(s) or dict(price=num(self.computed[s][1]["path"]["close"].iloc[-1]), change=None)
        self.view = dict(rev=f"{abs(hash(json.dumps(rows))):x}", settings=self.settings, updated=int(wall), data_until=min(secs(self.computed[s][1]["now"]) for s in main),
                         healthy=not any(stale(s) for s in main), expired=bool(expired()), live_since=self.live_since, status=self.market_status(now),
                         calendar_until=calendars.DATA["covered_until"], alerts=bool(os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT")),
                         markets=[dict(symbol=s, name=MARKETS[s]["name"], contract=MARKETS[s]["contract"], unit=MARKETS[s]["unit"], stale=bool(stale(s)), **price(s), **self.computed[s][1]["plan"]) for s in ready],
                         events=sorted(ahead, key=lambda e: e["time"]), trades=rows)
        for t in due: self.alert(t)

    def candles(self, symbol, tf, count=500):
        f = self.computed[symbol][1]["frames"][tf].tail(count)
        return dict(swings=[dict(time=int(t.timestamp()), side=s, price=p) for t, s, p in st.swings(f)], bars=[dict(time=int(t.timestamp()), open=r[0], high=r[1], low=r[2], close=r[3]) for t, r in zip(f.index, f[["open", "high", "low", "close"]].values.tolist())])

    def run(self):
        while not self.stop.is_set():
            try:
                self.tick(); self.error = None
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"; log.exception("update failed")
                if self.view: self.view = {**self.view, "healthy": False}
            self.watch(clock())
            self.stop.wait(15 - clock() % 15 + 3)  # a few seconds after each quarter minute, so new candles are ready
