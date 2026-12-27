import logging
from urllib.parse import parse_qs

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from action_trade import service as sv, store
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


def both(app, monkeypatch):
    """Add silver, on the same prices."""
    gold = sv.MARKETS["XAUTUSD"]
    monkeypatch.setattr(sv, "MARKETS", {"XAUTUSD": gold, "SLVONUSD": {**gold, "name": "Silver", "core": (), "second": ()}})


def failing(app, monkeypatch, bad):
    """Make requests for which bad(path, params) is true fail."""
    ex = app.fetch
    def fetch(path, **p):
        if bad(path, p): raise ConnectionError("no answer")
        return ex(path, **p)
    monkeypatch.setattr(app, "fetch", fetch)


def find(view, key): return next((t for t in view["trades"] if t["id"] == key), None)


def test_unfinished_and_future_candles_are_dropped():
    row = lambda t, **k: {**dict(time=t, open=1, high=1, low=1, close=1), **k}
    assert closed([row(0), row(60), row(120)], 60, 125) == [row(0), row(60)]
    assert closed([row(0, open=None), row(60)], 60, 125) == [row(60)] and closed(None, 60, 125) == []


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


def test_silver_trouble_does_not_stop_gold(app, monkeypatch):
    want = first_signal(app); both(app, monkeypatch); app.live_since = want["signal"] - 86400
    app.at(want["signal"] - 600); assert len(app.view["markets"]) == 2 and any(t["metal"] == "Silver" for t in app.view["trades"])
    failing(app, monkeypatch, lambda path, p: "SLVONUSD" in path + p.get("symbol", ""))
    view = app.at(want["signal"] + 305)
    assert view["healthy"] and find(view, want["id"])["source"] == "live" and [m["stale"] for m in view["markets"]] == [False, True]
    assert any(t["metal"] == "Silver" for t in view["trades"])  # the silver record stays on the screen


def test_silver_missing_from_the_start(app, monkeypatch):
    want = first_signal(app); both(app, monkeypatch); app.live_since = want["signal"] - 86400
    failing(app, monkeypatch, lambda path, p: "SLVONUSD" in path + p.get("symbol", ""))
    view = app.at(want["signal"] + 5); assert [m["name"] for m in view["markets"]] == ["Gold"] and find(view, want["id"])["source"] == "live"


def test_missing_latest_price_does_not_stop_trades(app, monkeypatch):
    want = first_signal(app); app.live_since = want["signal"] - 86400
    failing(app, monkeypatch, lambda path, p: path.startswith("tickers/"))
    view = app.at(want["signal"] + 65); assert find(view, want["id"])["source"] == "live" and view["markets"][0]["price"] > 0 and app.prices()["prices"] == {}


def test_invented_prices_from_a_fast_clock_are_removed(app, monkeypatch):
    want = first_signal(app); app.live_since = want["signal"] - 86400; now = want["signal"] - 3600
    app.at(now); app.store.db.executemany("INSERT OR REPLACE INTO candles VALUES('XAUTUSD_1m',?,1,1,1,1)", [(now + k * 60,) for k in range(300)])
    app.store.db.executemany("INSERT OR REPLACE INTO candles VALUES('XAUTUSD_30m',?,1,1,1,1)", [(now + k * 1800,) for k in range(10)])
    view = app.at(now + 60); assert view["data_until"] <= now + 60 and app.store.frame("XAUTUSD_1m")["low"].min() > 1 and app.store.frame("XAUTUSD_30m")["low"].min() > 1
    assert find(app.at(want["signal"] + 5), want["id"])["source"] == "live"


def test_a_wrong_computer_clock_is_corrected(monkeypatch):
    monkeypatch.setattr(store, "OFFSET", {"seconds": 0.0}); monkeypatch.setattr("action_trade.store.time.time", lambda: 1797411600.0 + 7200)
    store.learn({"Date": "Wed, 16 Dec 2026 09:00:00 GMT", "Age": "4"}); assert store.clock() == 1797411604.5
    monkeypatch.setattr("action_trade.store.time.time", lambda: 1797411601.0); store.learn({"Date": "Wed, 16 Dec 2026 09:00:00 GMT"}); assert store.clock() == 1797411601.0


def test_a_skipped_signal_never_turns_into_a_trade(app, telegram):
    want = first_signal(app); app.live_since = want["signal"] - 86400; app.at(want["signal"] - 60)
    app.store.save_signal(want["id"], want["signal"], True, {**want, "result": "skipped", "reason": "stop too wide", "exit": None, "exit_time": None, "R": None})
    assert find(app.at(want["signal"] + 65), want["id"])["result"] == "skipped" and not [m for m in telegram if " 30m" in m]


def test_an_announced_trade_is_followed_even_if_delta_corrects_the_candle(app, telegram):
    want = first_signal(app); app.live_since = want["signal"] - 86400; app.at(want["signal"] + 65)
    told = find(app.view, want["id"]); a, b = (pd.Timestamp(want["signal"] + k, unit="s", tz="UTC") for k in (-1800, -1))
    one, app.ex.one = app.ex.one, app.ex.one.copy(); app.ex.one.loc[a:b] = one["close"][:a].iloc[-2]
    view = app.at(want["signal"] + 125); assert want["id"] not in {t["id"] for t in app.computed["XAUTUSD"][1]["trades"]}
    assert {k: find(view, want["id"])[k] for k in ("side", "stop", "target", "result")} == {**{k: told[k] for k in ("side", "stop", "target")}, "result": "open"}
    done = find(app.at(want["exit_time"] + 120), want["id"]); assert (done["result"], done["R"]) == (want["result"], want["R"])
    assert len([m for m in telegram if " 30m" in m and "hit at" in m]) == 1


def test_an_ended_calendar_stops_signals_and_says_so(app, monkeypatch):
    want = first_signal(app); app.live_since = want["signal"] - 86400
    monkeypatch.setattr(sv.calendars, "coverage_end", lambda: pd.Timestamp(want["signal"] - 86400, unit="s", tz="UTC"))
    view = app.at(want["signal"] + 5); assert view["expired"] and view["healthy"] and find(view, want["id"])["source"] == "missed"
    assert TestClient(create_app(app, start=False)).get("/health").status_code == 503


def test_plan_names_the_level_that_triggers(app):
    want = first_signal(app); step = next(s for s in app.at(want["signal"] - 60)["markets"][0]["steps"] if s["tf"] == "30m")
    last = app.at(want["signal"] + 5) and app.candles("XAUTUSD", "30m")["bars"][-1]["close"]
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
    assert c.get("/health").status_code == 200 and len(c.get("/api/candles/XAUTUSD/1h").json()["bars"]) > 100
    assert c.get("/api/candles/NOPE/1h").status_code == 404 and "Action Trade" in c.get("/").text


@pytest.fixture
def telegram(monkeypatch):
    sent = []
    monkeypatch.setenv("TELEGRAM_TOKEN", "SECRET"); monkeypatch.setenv("TELEGRAM_CHAT", "1")
    class Reply:
        def read(self): return b"{}"
    monkeypatch.setattr(sv.urllib.request, "urlopen", lambda url, body=None, timeout=0: sent.append(parse_qs(body.decode())["text"][0]) or Reply())
    return sent


def test_result_is_sent_once(app, telegram):
    want = first_signal(app); app.live_since = want["signal"] - 86400
    app.at(want["signal"] + 5); app.at(want["exit_time"] + 120); app.at(want["exit_time"] + 180)
    done = [m for m in telegram if "hit at" in m and " 30m" in m]
    assert len(done) == 1 and f"{want['R']:+.2f}R" in done[0]


def test_alert_choices(app, telegram):
    t = dict(id="x", symbol="XAUTUSD", metal="Gold", tf="4h", core=True, extra=True, signal=0, side="BUY", entry=1.0, stop=.5, target=2.0, result="pending")
    assert app.settings["mode"] == "active" and app.alert(t) and "second trade" in telegram[0]
    app.change_settings(dict(mode="focused")); assert not app.alert(t) and len(telegram) == 1
    app.change_settings(dict(tests=False)); assert not app.alert({**t, "core": False, "extra": False})


def test_message_when_prices_stop_and_return(app, telegram):
    now = app.start + 30 * 86400
    app.at(now); app.watch(now); assert not telegram
    app.error = "down"
    for minute in range(0, 40, 5): app.watch(now + minute * 60)
    assert len(telegram) == 1 and "on hold" in telegram[0]
    app.error = None; app.watch(now + 3000); app.watch(now + 3060)
    assert len(telegram) == 2 and "back" in telegram[1]


def test_settings_are_checked_saved_and_closed_to_other_sites(app, tmp_path):
    c = TestClient(create_app(app, start=False)); ok = {"x-app": "action-trade"}
    assert c.post("/api/settings", json=dict(mode="active")).status_code == 403
    for bad in (dict(mode="all in"), dict(risk=-5), dict(rate="x"), dict(tests="yes"), [1]): assert c.post("/api/settings", json=bad, headers=ok).status_code == 422
    assert c.post("/api/settings", json=dict(mode="focused", risk=2500, other=1), headers=ok).json() == dict(mode="focused", risk=2500, rate=85, tests=True)
    assert sv.Service(tmp_path / "t.db", app.ex).settings == dict(mode="focused", risk=2500, rate=85, tests=True)


def test_page_downloads_trades_only_when_they_change(app):
    app.at(app.start + 30 * 86400); c = TestClient(create_app(app, start=False)); full = c.get("/api/state").json()
    assert full["trades"] and "trades" not in c.get("/api/state?rev=" + full["rev"]).json()
    assert len(c.get("/api/history").json()["trades"]) > 400 and c.get("/api/prices").json()["prices"]["XAUTUSD"]["price"] == 3500
