"""Keeps data current, runs the rule, logs paper trades and sends alerts."""
import logging
import os
import threading
import time
import urllib.parse
import urllib.request

import pandas as pd

from . import calendars, strategy as st
from .store import Store, get

log = logging.getLogger("action_trade")
IST = "Asia/Kolkata"
MARKETS = {
    "XAUTUSD": dict(name="Gold", contract=0.001, unit="oz", listed=1776422700, cost=1.5, funding=0.005, core=("1h", "4h")),
    "SLVONUSD": dict(name="Silver", contract=0.1, unit="SLV token", listed=1772109205, cost=5.0, funding=0.01, core=()),
}
TIMEFRAMES = ("30m", "1h", "4h", "1d")
ON_TIME = 600  # a signal first seen later than this is shown, but never counted as a live paper trade
STALE = 300


def secs(t): return None if t is None or t != t else int(pd.Timestamp(t).timestamp())
def num(x, n=4): return None if x is None or x != x else round(float(x), n)


class Service:
    def __init__(self, file, fetch=get):
        self.store, self.fetch, self.view, self.error = Store(file), fetch, {}, None
        self.events = calendars.events()
        self.event_index = pd.DatetimeIndex([t for t, _ in self.events])
        self.live_since = int(self.store.meta("live_since", int(time.time())))
        self.stop = threading.Event()
        self.computed = {}

    # ----- data -----
    def update(self, symbol):
        m = MARKETS[symbol]
        for r in ("30m", "1m"): self.store.sync(symbol, r, m["listed"] - 3600, self.fetch)
        self.store.sync(f"FUNDING:{symbol}", "1h", m["listed"] - 3600, self.fetch)

    def ticker(self, symbol):
        t = self.fetch(f"tickers/{symbol}"); q = t.get("quotes") or {}
        return dict(price=num(t.get("close")), bid=num(q.get("best_bid")), ask=num(q.get("best_ask")), change=num(t.get("ltp_change_24h"), 2))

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
            t = st.simulate(base, path, tf, m["cost"], self.event_index, funding, m["funding"], now=now)
            frames[tf] = st.resample(base, tf, now)
            trades += [self.row(symbol, tf, x) for x in t.to_dict("records")]
        return dict(now=now, trades=trades, frames=frames, plan=self.plan(symbol, frames, trades, now))

    def row(self, symbol, tf, x):
        return dict(id=f"{symbol}|{tf}|{secs(x['signal_time'])}", symbol=symbol, metal=MARKETS[symbol]["name"], tf=tf, core=tf in MARKETS[symbol]["core"],
                    signal=secs(x["signal_time"]), time=secs(x["entry_time"]), side="BUY" if x["side"] > 0 else "SELL", entry=num(x["entry"]), stop=num(x["stop"]),
                    target=num(x["target"]), result=x["result"], reason=x["reason"], exit_time=secs(x["exit_time"]), exit=num(x["exit"]), R=num(x["net_R"], 3), risk_pct=num(x["risk_pct"], 2))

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
            busy = any(x["tf"] == tf and x["result"] == "open" for x in trades)
            state = "no trend" if not side else "trade open" if busy else "waiting for swing" if not fresh else "blocked" if why else "ready"
            out.append(dict(tf=tf, side={1: "BUY", -1: "SELL", 0: None}[side], price=num(price), stop=num(stop), state=state, blocked=why, next_close=secs(due), core=tf in MARKETS[symbol]["core"]))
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
    def record(self, trades, wall, held=False):
        """Freeze a signal's side, stop and target when first seen; only its outcome may change afterwards.
        Returns signals still to be alerted. While held (old prices or calendar), nothing new is logged."""
        due = []
        for t in trades:
            if t["signal"] < self.live_since: t["source"] = "backtest"; continue
            seen = self.store.signal(t["id"])
            if seen is None and held: t["source"] = "missed"; continue
            if seen is None:
                on_time = wall - t["signal"] <= ON_TIME
                self.store.save_signal(t["id"], int(wall), on_time, t)
            else:
                on_time, old = seen["on_time"], seen["body"]
                if old["result"] not in ("pending", "skipped"): t.update({k: old[k] for k in ("side", "entry", "stop", "target", "time")})
                if old != t and old["result"] != "skipped": self.store.save_signal(t["id"], seen["first_seen"], on_time, t)
            t["source"] = "live" if on_time else "missed"
            alerted = seen is not None and seen["alerted"]
            if on_time and not alerted and not held and t["result"] in ("pending", "open") and wall - t["signal"] <= ON_TIME: due.append(t)
        return due

    def alert(self, t):
        token, chat = os.getenv("TELEGRAM_TOKEN"), os.getenv("TELEGRAM_CHAT")
        if not (token and chat): return False
        when = pd.Timestamp(t["signal"], unit="s", tz="UTC").tz_convert(IST).strftime("%d %b %H:%M IST")
        text = (f"PAPER {'signal' if t['core'] else 'test signal'}: {t['side']} {t['metal']} ({t['symbol']}) {t['tf']}\n"
                f"Entry about {t['entry']:.2f}\nStop {t['stop']:.2f}\nTarget {t['target']:.2f} (1:2)\n{when}")
        body = urllib.parse.urlencode(dict(chat_id=chat, text=text)).encode()
        base = os.getenv("TELEGRAM_API", "https://api.telegram.org")
        try:
            urllib.request.urlopen(f"{base}/bot{token}/sendMessage", body, timeout=10).read()
        except Exception as e:
            log.warning("Telegram alert failed: %s", type(e).__name__)  # never log the URL: it contains the token
            return False
        self.store.save_signal(t["id"], int(time.time()), True, {k: v for k, v in t.items() if k != "source"}, alerted=True)
        return True

    # ----- loop -----
    def tick(self, wall=None):
        wall = wall or time.time()
        for symbol in MARKETS:
            self.update(symbol)
            key = (self.store.last(f"{symbol}_1m"), self.store.last(f"{symbol}_30m"))
            if self.computed.get(symbol, (None,))[0] != key: self.computed[symbol] = (key, self.analyse(symbol))
        result = {s: c[1] for s, c in self.computed.items()}
        now = min(r["now"] for r in result.values())
        held = wall - now.timestamp() > STALE or pd.Timestamp(wall, unit="s", tz="UTC") > calendars.coverage_end()
        trades = [dict(t) for r in result.values() for t in r["trades"]]
        due = self.record(trades, wall, held)
        clock = pd.Timestamp(wall, unit="s", tz="UTC")
        ahead = [dict(time=secs(t), name=n, kind="news") for t, n in self.events if clock <= t <= clock + pd.Timedelta("45D")]
        ahead += [dict(time=secs(pd.Timestamp(d, tz=st.NEW_YORK)), name=n, kind="holiday") for d, n in st.HOLIDAY_NAMES.items()
                  if clock - pd.Timedelta("1D") <= pd.Timestamp(d, tz=st.NEW_YORK) <= clock + pd.Timedelta("45D")]
        self.view = dict(updated=int(wall), data_until=secs(now), healthy=not held, live_since=self.live_since, status=self.market_status(clock),
                         calendar_until=calendars.DATA["covered_until"], alerts=bool(os.getenv("TELEGRAM_TOKEN") and os.getenv("TELEGRAM_CHAT")),
                         markets=[dict(symbol=s, name=m["name"], contract=m["contract"], unit=m["unit"], **self.ticker(s), **result[s]["plan"]) for s, m in MARKETS.items()],
                         events=sorted(ahead, key=lambda e: e["time"]), trades=sorted(trades, key=lambda t: -t["signal"]))
        for t in due: self.alert(t)

    def candles(self, symbol, tf, count=500):
        f = self.computed[symbol][1]["frames"][tf].tail(count)
        return [dict(time=int(t.timestamp()), open=r[0], high=r[1], low=r[2], close=r[3]) for t, r in zip(f.index, f[["open", "high", "low", "close"]].values.tolist())]

    def run(self):
        while not self.stop.is_set():
            try:
                self.tick(); self.error = None
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"; log.exception("update failed")
                if self.view: self.view = {**self.view, "healthy": False}
            self.stop.wait(15 - time.time() % 15 + 3)  # a few seconds after each quarter minute, so new candles are ready
