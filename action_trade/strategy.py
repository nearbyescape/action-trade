"""The trading rule. Backtests and the live app both run this file, so their results cannot drift apart.

Signal: a candle closes beyond the last confirmed swing, in the direction of the higher-timeframe trend.
Trade:  stop at the opposite swing, target exactly twice the risk (1:2). One open trade per timeframe.
Candles come from open-market prices only: no weekends, daily break or COMEX holidays.
"""
import datetime as dt

import numpy as np
import pandas as pd

SWING, REWARD, MAX_RISK = 3, 2.0, 4.0
RULE = {"30m": ("30min", 1800), "1h": ("1h", 3600), "4h": ("4h", 14400), "1d": ("1D", 86400)}
HIGHER = {"30m": ("4h", "1d"), "1h": ("4h", "1d"), "4h": ("1d",), "1d": ()}
NEW_YORK = "America/New_York"


# ---------- calendar ----------

def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    return dt.date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def nth(y, m, weekday, n):
    d = dt.date(y, m, 1)
    return d + dt.timedelta((weekday - d.weekday()) % 7 + 7 * (n - 1))


def named_holidays(y):
    """COMEX closures and shortened days, all treated as closed."""
    last_mon = max(d for d in (dt.date(y, 5, k) for k in range(25, 32)) if d.weekday() == 0)
    thanks = nth(y, 11, 3, 4)
    out = {}
    fixed = [(dt.date(y, 1, 1), "New Year's Day"), (dt.date(y, 7, 4), "Independence Day"), (dt.date(y, 12, 25), "Christmas Day")]
    if y >= 2022: fixed.append((dt.date(y, 6, 19), "Juneteenth"))
    for d, name in fixed:
        out[d] = name
        moved = d + dt.timedelta({5: -1, 6: 1}.get(d.weekday(), 0))
        out.setdefault(moved, f"{name} (observed)")
    out.update({nth(y, 1, 0, 3): "Martin Luther King Jr. Day", nth(y, 2, 0, 3): "Presidents' Day",
                easter(y) - dt.timedelta(2): "Good Friday", last_mon: "Memorial Day", nth(y, 9, 0, 1): "Labor Day",
                thanks: "Thanksgiving", thanks + dt.timedelta(1): "Day after Thanksgiving"})
    out.setdefault(dt.date(y, 12, 24), "Christmas Eve")
    return {str(k): v for k, v in out.items()}


HOLIDAY_NAMES = {d: n for y in range(2020, 2029) for d, n in named_holidays(y).items()}
HOLIDAYS = set(HOLIDAY_NAMES)


def is_shut(t):
    """Weekend closure in New York time: Friday 17:00 to Sunday 18:00."""
    h, w = t.hour + t.minute / 60, t.dayofweek
    return (w == 5) | ((w == 4) & (h >= 17)) | ((w == 6) & (h < 18))


def open_only(d):
    """Candles from the open market only. Swings and trend must not be shaped by weekend or holiday prices."""
    e = d.index.tz_convert(NEW_YORK)
    h = e.hour + e.minute / 60
    session = (e + pd.Timedelta(hours=6)).strftime("%Y-%m-%d")  # a session starts at 18:00 the evening before
    return d[~(is_shut(e) | ((h >= 17) & (h < 18)) | session.isin(HOLIDAYS))]


def event_times(news, fomc):
    """UTC times of scheduled releases: 08:30 New York for data, 14:00 for the Fed."""
    t = pd.DatetimeIndex([pd.Timestamp(f"{d} 08:30") for d in news] + [pd.Timestamp(f"{d} 14:00") for d in fomc])
    return t.tz_localize(NEW_YORK).tz_convert("UTC").sort_values()


def exclusions(close, sec, events):
    """Why a signal on each candle must be ignored. A signal is dropped if its own candle touches a closed market
    or holiday, or if a release falls between 1h before the candle and one full candle (min 2h) after it."""
    one, size = pd.Timedelta(seconds=1), pd.Timedelta(seconds=sec)
    e, s = close.tz_convert(NEW_YORK), (close - size).tz_convert(NEW_YORK)
    h, w, no = e.hour + e.minute / 60, e.dayofweek, np.zeros(len(close), bool)
    if sec == 86400:  # daily: a release happens almost every day, so only closed days are dropped
        return {"weekend": np.isin(w, [5, 6]), "holiday": np.asarray(e.strftime("%Y-%m-%d").isin(HOLIDAYS)), "daily break": no, "news": no}
    first = events.searchsorted(close - size - pd.Timedelta(hours=1))
    last = events.searchsorted(close + pd.Timedelta(seconds=max(7200, sec)), side="right")
    return {"weekend": np.asarray(is_shut(s) | is_shut(e - one) | ((w == 4) & (h >= 15)) | ((w == 6) & (h < 19))),
            "holiday": np.asarray((e - one).strftime("%Y-%m-%d").isin(HOLIDAYS) | s.strftime("%Y-%m-%d").isin(HOLIDAYS)),
            "daily break": np.asarray((h >= 17) & (h < 18)), "news": np.asarray(last > first)}


# ---------- price structure ----------

def end_of(d):
    """When the newest candle closed. The usual step is used, because the last gap may span a weekend."""
    return d.index[-1] + pd.Series(d.index[-50:]).diff().median()


def resample(d, tf, now=None):
    """Closed candles only. `now` is the time up to which prices are known."""
    rule, sec = RULE[tf]
    r = d.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    return r[r.index + pd.Timedelta(seconds=sec) <= (end_of(d) if now is None else now)]


def structure(d, levels=False):
    """Walk candles once. Returns the trend at each close, the breaks (index, side, stop) and the average range.
    With levels=True, also returns the swing high and low now, and whether each is still unbroken."""
    h, l, c = d["high"].values, d["low"].values, d["close"].values
    prev = np.r_[c[:1], c[:-1]]
    atr = pd.Series(np.maximum(h - l, np.maximum(abs(h - prev), abs(l - prev)))).rolling(20).mean().values
    win = 2 * SWING + 1
    top, bot = pd.Series(h).rolling(win).max().values, pd.Series(l).rolling(win).min().values
    hi = lo = np.nan
    used_hi = used_lo = True
    state, trend, breaks = 0, np.zeros(len(c)), []
    for i in range(len(c)):
        if c[i] > hi:
            state = 1
            if not used_hi and atr[i] > 0:
                breaks.append((i, 1, lo if lo < c[i] else c[i] - 1.5 * atr[i]))
            used_hi = True
        elif c[i] < lo:
            state = -1
            if not used_lo and atr[i] > 0:
                breaks.append((i, -1, hi if hi > c[i] else c[i] + 1.5 * atr[i]))
            used_lo = True
        trend[i] = state
        if i >= win - 1:  # a swing SWING bars back is only known now, so signals never repaint
            if h[i - SWING] == top[i]: hi, used_hi = h[i - SWING], c[i] > h[i - SWING]
            if l[i - SWING] == bot[i]: lo, used_lo = l[i - SWING], c[i] < l[i - SWING]
    if levels:
        return trend, breaks, atr, dict(high=hi, low=lo, high_unbroken=not used_hi, low_unbroken=not used_lo)
    return trend, breaks, atr


def swings(d):
    """Confirmed swings: (time, 1 for a high or -1 for a low, price)."""
    n = 2 * SWING + 1
    top, bot = d["high"].rolling(n).max().shift(-SWING), d["low"].rolling(n).min().shift(-SWING)
    return sorted([(t, 1, p) for t, p in d["high"][d["high"] == top].items()] + [(t, -1, p) for t, p in d["low"][d["low"] == bot].items()])


def trend_at(base, tf, close, now=None):
    """Trend of a higher timeframe as known at each time in `close`."""
    x = resample(base, tf, now)
    t = pd.Series(structure(x)[0], index=x.index + pd.Timedelta(seconds=RULE[tf][1]))
    return t.reindex(close, method="ffill").fillna(0).values


# ---------- trades ----------

def follow(path, a, s, entry, stop, target, risk, cost, funding=None, flat_funding=0.0):
    """How a trade entered at candle a of path ended, or None while it is still open."""
    o, h, l = (path[k].values for k in ("open", "high", "low"))
    hit_stop = (l[a:] <= stop) if s > 0 else (h[a:] >= stop)
    any_hit = hit_stop | ((h[a:] >= target) if s > 0 else (l[a:] <= target))
    if not any_hit.any(): return None
    j = int(any_hit.argmax()); b = a + j; lost = bool(hit_stop[j])  # stop first if both fall in one candle
    exit_ = (min(o[b], stop) if s > 0 else max(o[b], stop)) if lost else target
    hours = (path.index[b] - path.index[a]).total_seconds() / 3600
    rate = funding[path.index[a]:path.index[b]].mean() if funding is not None else flat_funding
    rate = 0.0 if rate != rate else rate
    net = (s * (exit_ - entry) - entry * (2 * cost + s * rate * 100 * hours / 8) / 1e4) / risk
    return dict(result="loss" if lost else "win", at=b, exit=exit_, hours=hours, net_R=net)


def simulate(base, path, tf, cost, events, funding=None, flat_funding=0.0, exclude=True, now=None, second=False):
    """Every signal in the trend direction, in order, with what happened to it.

    base: candles that form signals. path: finer candles that fill entries and exits.
    second: also take one more signal while a trade is open. Those rows have extra=True; the others do not change.
    result: win, loss, open, pending (candle just closed, no price after it yet) or skipped (see reason)."""
    sec = RULE[tf][1]
    now = end_of(path) if now is None else now
    d = resample(base, tf, now)
    close = d.index + pd.Timedelta(seconds=sec)
    _, breaks, atr = structure(d)
    why = exclusions(close, sec, events) if exclude else {}
    trends = [trend_at(base, k, close, now) for k in HIGHER[tf]]
    o = path["open"].values
    start, busy, out = path.index.searchsorted(close), {False: -1, True: -1}, []  # busy: when the main and the extra trade end
    for i, s, stop in breaks:
        if any(t[i] != s for t in trends): continue
        a, pending = start[i], start[i] >= len(o)
        entry = d["close"].values[i] if pending else o[a]
        risk = max((entry - stop) * s, 0.3 * atr[i])
        row = dict(signal_time=close[i], entry_time=close[i] if pending else path.index[a], side=s, entry=entry,
                   stop=entry - s * risk, target=entry + s * REWARD * risk, risk_pct=risk / entry * 100, reason="")
        reason = next((k for k, v in why.items() if v[i]), None)
        taken = {k: b >= len(o) if pending else a <= b for k, b in busy.items()}
        extra = second and taken[False] and not taken[True]
        if reason is None and taken[False] and not extra: reason = "trade already open"
        if reason is None and risk > MAX_RISK * atr[i]: reason = "stop too wide"
        row["extra"] = extra and reason is None
        if reason or pending:
            out.append({**row, "result": "skipped" if reason else "pending", "reason": reason or ""}); continue
        stop, target = row["stop"], row["target"]
        end = follow(path, a, s, entry, stop, target, risk, cost, funding, flat_funding)
        if end is None:
            out.append({**row, "result": "open"}); busy[extra] = len(o); continue
        b = end.pop("at"); busy[extra] = b
        out.append({**row, **end, "exit_time": path.index[b]})
    columns = ["signal_time", "entry_time", "side", "entry", "stop", "target", "result", "reason", "exit_time", "exit", "hours", "risk_pct", "net_R", "extra"]
    return pd.DataFrame(out).reindex(columns=columns)
