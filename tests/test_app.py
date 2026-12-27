import logging

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from action_trade import service as sv
from action_trade.__main__ import create_app
from action_trade.store import Store, closed
from test_strategy import walk

START = pd.Timestamp("2026-06-01", tz="UTC")


class Exchange:
    """Stands in for Delta: only shows candles that exist at `now`, plus the invented future ones Delta returns."""
    def __init__(self, days=40):
        self.one, self.now, self.down = walk(days, 5, "1min"), 0, False
        self.one[["open", "high", "low", "close"]] = self.one / 1.0

    def __call__(self, path, **p):
        if self.down: raise ConnectionError("down")
        if path.startswith("tickers/"): return dict(close=3500.0, quotes=dict(best_bid="3499.9", best_ask="3500.1"), ltp_change_24h="0.5")
        if p["symbol"].startswith("FUNDING"): return [dict(time=t, open=.01, high=.01, low=.01, close=.01) for t in range(p["start"] // 3600 * 3600, p["end"], 3600)]
        sec = {"1m": 60, "30m": 1800}[p["resolution"]]
        d = self.one.loc[pd.Timestamp(p["start"], unit="s", tz="UTC"):pd.Timestamp(min(p["end"], self.now), unit="s", tz="UTC")]
        d = d[d.index < pd.Timestamp(self.now, unit="s", tz="UTC")]
        if d.empty: return []
        d = d.resample(f"{sec}s").agg(dict(open="first", high="max", low="min", close="last")).dropna()
        rows = [dict(time=int(t.timestamp()), open=r.open, high=r.high, low=r.low, close=r.close) for t, r in d.iterrows()]
        return rows[::-1] + [dict(time=rows[-1]["time"] + sec, open=1, high=1, low=1, close=1)]


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(sv, "MARKETS", {k: {**v, "listed": int(START.timestamp())} for k, v in sv.MARKETS.items() if k == "XAUTUSD"})
    for k in ("TELEGRAM_TOKEN", "TELEGRAM_CHAT"): monkeypatch.delenv(k, raising=False)
    ex = Exchange()
    s = sv.Service(tmp_path / "t.db", ex)
    monkeypatch.setattr("action_trade.store.time.time", lambda: ex.now)
    def at(t): ex.now = int(t); s.tick(ex.now); return s.view
    s.at, s.ex, s.start = at, ex, int(START.timestamp())
    return s


FOUND = {}


def first_signal(app, after_days=25):
    """The first 30m signal taken after `after_days`, from a full run. The prices are fixed, so it is worked out once."""
    if not FOUND:
        trades = app.at(app.start + 39 * 86400)["trades"]
        app.store.db.executescript("DELETE FROM candles; DELETE FROM signals;"); app.computed.clear()
        FOUND.update(next(t for t in trades[::-1] if t["tf"] == "30m" and t["result"] in ("win", "loss") and t["signal"] > app.start + after_days * 86400))
    return dict(FOUND)


def find(view, key): return next((t for t in view["trades"] if t["id"] == key), None)


def test_unfinished_and_future_candles_are_dropped():
    assert closed([dict(time=0), dict(time=60), dict(time=120)], 60, 125) == [dict(time=0), dict(time=60)]


def test_store_replaces_corrected_candles(tmp_path):
    s, price = Store(tmp_path / "s.db"), [1.0]
    fetch = lambda path, **p: [dict(time=0, open=1, high=1, low=1, close=price[0])]
    s.sync("X", "1m", 0, fetch, 300); price[0] = 2.0; s.sync("X", "1m", 0, fetch, 300)
    assert s.frame("X_1m")["close"].tolist() == [2.0]


def test_live_signal_matches_backtest_and_is_logged_once(app):
    want = first_signal(app); app.live_since = want["signal"] - 86400
    assert find(app.at(want["signal"] - 60), want["id"]) is None
    seen = find(app.at(want["signal"] + 5), want["id"])
    assert seen["result"] == "pending" and seen["source"] == "live"
    after = find(app.at(want["signal"] + 65), want["id"])
    assert {k: after[k] for k in ("side", "entry", "stop", "target")} == {k: want[k] for k in ("side", "entry", "stop", "target")}
    done = find(app.at(want["exit_time"] + 120), want["id"])
    assert (done["result"], done["R"], done["source"]) == (want["result"], want["R"], "live")
    assert app.store.db.execute("SELECT count(*) FROM signals WHERE id=?", (want["id"],)).fetchone()[0] == 1


def test_late_signal_is_not_counted_as_live(app):
    want = first_signal(app); app.live_since = want["signal"] - 86400
    assert find(app.at(want["signal"] + sv.ON_TIME + 60), want["id"])["source"] == "missed"


def test_old_prices_hold_new_signals_but_keep_the_record(app):
    want = first_signal(app); app.live_since = want["signal"] - 86400
    app.at(want["signal"] + 5)
    app.tick(want["signal"] + 5 + 3600)  # an hour passes with no new candles
    assert not app.view["healthy"] and find(app.view, want["id"])["source"] == "live"


def test_alert_is_retried_then_sent_once_without_leaking_the_token(app, monkeypatch, caplog):
    want = first_signal(app); app.live_since = want["signal"] - 86400
    monkeypatch.setenv("TELEGRAM_TOKEN", "SECRET"); monkeypatch.setenv("TELEGRAM_CHAT", "1")
    sent, broken = [], [True]
    class Reply:
        def read(self): return b"{}"
    def urlopen(url, body=None, timeout=0):
        if broken[0]: raise OSError(url)
        sent.append(body.decode()); return Reply()
    monkeypatch.setattr(sv.urllib.request, "urlopen", urlopen)
    with caplog.at_level(logging.INFO): app.at(want["signal"] + 5)
    assert not sent and "SECRET" not in caplog.text and "failed" in caplog.text
    broken[0] = False
    app.at(want["signal"] + 65); app.at(want["signal"] + 125)
    assert len([m for m in sent if "30m" in m]) == 1 and "Target" in sent[0]


def test_plan_names_the_level_that_triggers(app):
    want = first_signal(app); step = next(s for s in app.at(want["signal"] - 60)["markets"][0]["steps"] if s["tf"] == "30m")
    last = app.at(want["signal"] + 5) and app.candles("XAUTUSD", "30m")[-1]["close"]
    assert step["state"] == "ready" and step["side"] == want["side"] and step["next_close"] == want["signal"]
    assert last > step["price"] if want["side"] == "BUY" else last < step["price"]


def test_web_api(app):
    c = TestClient(create_app(app, "pw", start=False))
    assert c.get("/api/state").status_code == 401 and c.get("/").status_code == 401
    c.auth = ("admin", "pw")
    assert c.get("/api/state").status_code == 503
    app.at(app.start + 30 * 86400)
    state = c.get("/api/state").json()
    assert state["healthy"] and state["markets"][0]["trend"].keys() == {"30m", "1h", "4h", "1d"}
    assert c.get("/health").status_code == 200 and len(c.get("/api/candles/XAUTUSD/1h").json()) > 100
    assert c.get("/api/candles/NOPE/1h").status_code == 404 and "Action Trade" in c.get("/").text
