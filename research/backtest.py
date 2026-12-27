"""Strict 1:2 backtest: every trade ends at its stop (-1R) or its target (+2R), then costs.

Signal: a candle closes beyond the last confirmed swing, in the higher-timeframe trend direction.
Entry:  first price after that candle closes. Exits are replayed on finer candles (1-minute on Delta).
"""
import datetime as dt, json, pathlib, sys
import numpy as np, pandas as pd

SWING, REWARD = 3, 2.0
RULE = {"30m": ("30min", 1800), "1h": ("1h", 3600), "4h": ("4h", 14400), "1d": ("1D", 86400)}
COST = {"gold": 1.5, "silver": 5.0}  # bps per side: 1 bp fee plus spread and slippage


def load(path):
    d = pd.DataFrame(json.loads(pathlib.Path(path).read_text()))
    d.index = pd.to_datetime(d["time"], unit="s", utc=True)
    return d[["open", "high", "low", "close"]].astype(float).sort_index()


def resample(d, tf):
    rule, sec = RULE[tf]
    r = d.resample(rule).agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    return r[r.index + pd.Timedelta(seconds=sec) <= d.index[-1] + (d.index[-1] - d.index[-2])]


def easter(y):
    a, b, c = y % 19, y // 100, y % 100
    h = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    l = (32 + 2 * (b % 4) + 2 * (c // 4) - h - c % 4) % 7
    m = (a + 11 * h + 22 * l) // 451
    return dt.date(y, (h + l - 7 * m + 114) // 31, (h + l - 7 * m + 114) % 31 + 1)


def nth(y, m, weekday, n):
    d = dt.date(y, m, 1)
    return d + dt.timedelta((weekday - d.weekday()) % 7 + 7 * (n - 1))


def comex_holidays(y):
    last_mon = max(d for d in (dt.date(y, 5, k) for k in range(25, 32)) if d.weekday() == 0)
    thanks = nth(y, 11, 3, 4)
    fixed = [dt.date(y, 1, 1), dt.date(y, 7, 4), dt.date(y, 12, 25)] + ([dt.date(y, 6, 19)] if y >= 2022 else [])
    fixed += [d + dt.timedelta({5: -1, 6: 1}.get(d.weekday(), 0)) for d in fixed]
    return set(fixed) | {nth(y, 1, 0, 3), nth(y, 2, 0, 3), easter(y) - dt.timedelta(2), last_mon, nth(y, 9, 0, 1),
                         thanks, thanks + dt.timedelta(1), dt.date(y, 12, 24)}


HOLIDAYS = {str(d) for y in range(2020, 2028) for d in comex_holidays(y)}


def morning_news(bea_dates):
    """08:30 New York releases. Jobs: first Friday (and the Thursday before if a holiday).
    CPI: exact past dates unavailable, so block 08:30 on every weekday from the 10th to the 15th."""
    out = set(bea_dates)
    for y in range(2020, 2028):
        for m in range(1, 13):
            f = nth(y, m, 4, 1)
            out |= {str(f)} | ({str(f - dt.timedelta(1))} if str(f) in HOLIDAYS else set())
            out |= {str(dt.date(y, m, k)) for k in range(10, 16)}
    return out


def open_only(d):
    """Candles from the open market only. Swings and trend must not be shaped by weekend or holiday prices."""
    e = d.index.tz_convert("America/New_York"); h, w = e.hour + e.minute / 60, e.dayofweek
    shut = (w == 5) | ((w == 4) & (h >= 17)) | ((w == 6) & (h < 18)) | ((h >= 17) & (h < 18))
    # a holiday session runs from 18:00 the evening before to 17:00 on the day
    session = (e + pd.Timedelta(hours=6)).strftime("%Y-%m-%d")
    return d[~(shut | session.isin(HOLIDAYS))]


def excluded(close_utc, sec, news, fomc):
    """True where a signal must be ignored. A signal is dropped if its own candle touches a closed market or
    holiday, or if a scheduled release falls between 1h before the candle and one full candle (min 2h) after it."""
    one = pd.Timedelta(seconds=1)
    e, s = close_utc.tz_convert("America/New_York"), (close_utc - pd.Timedelta(seconds=sec)).tz_convert("America/New_York")
    h, w = e.hour + e.minute / 60, e.dayofweek
    holiday = (e - one).strftime("%Y-%m-%d").isin(HOLIDAYS) | s.strftime("%Y-%m-%d").isin(HOLIDAYS)
    if sec == 86400:  # daily: drop weekend and holiday candles; a release happens almost every day
        return np.isin(w, [5, 6]) | e.strftime("%Y-%m-%d").isin(HOLIDAYS)

    def shut(t):
        x = t.hour + t.minute / 60
        return (t.dayofweek == 5) | ((t.dayofweek == 4) & (x >= 17)) | ((t.dayofweek == 6) & (x < 18))
    weekend = shut(s) | shut(e - one) | ((w == 4) & (h >= 15)) | ((w == 6) & (h < 19))
    events = pd.DatetimeIndex([pd.Timestamp(f"{d} 08:30") for d in news] + [pd.Timestamp(f"{d} 14:00") for d in fomc])
    events = events.tz_localize("America/New_York").tz_convert("UTC").sort_values()
    first = events.searchsorted(close_utc - pd.Timedelta(seconds=sec + 3600))
    last = events.searchsorted(close_utc + pd.Timedelta(seconds=max(7200, sec)), side="right")
    return weekend | holiday | ((h >= 17) & (h < 18)) | (last > first)


def structure(d):
    """Walk candles once. Returns trend state per close and the list of breaks (index, side, stop)."""
    h, l, c = d["high"].values, d["low"].values, d["close"].values
    prev = np.r_[c[0], c[:-1]]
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
        if i >= win - 1:  # a swing SWING bars back is only known now
            if h[i - SWING] == top[i]: hi, used_hi = h[i - SWING], c[i] > h[i - SWING]
            if l[i - SWING] == bot[i]: lo, used_lo = l[i - SWING], c[i] < l[i - SWING]
    return trend, breaks, atr


def trades(base, path, tf, cost, news, fomc, funding=None, flat_funding=0.0, exclude=True):
    sec = RULE[tf][1]
    d = resample(base, tf)
    close = d.index + pd.Timedelta(seconds=sec)
    _, breaks, atr = structure(d)
    ok = ~excluded(close, sec, news, fomc) if exclude else np.ones(len(d), bool)
    for higher in {"30m": ("4h", "1d"), "1h": ("4h", "1d"), "4h": ("1d",), "1d": ()}[tf]:
        x = resample(base, higher)
        t = pd.Series(structure(x)[0], index=x.index + pd.Timedelta(seconds=RULE[higher][1]))
        t = t.reindex(close, method="ffill").fillna(0).values
        side = np.zeros(len(d))
        for i, s, _ in breaks: side[i] = s
        ok &= t == side
    o, h, l = (path[k].values for k in ("open", "high", "low"))
    start, busy, out = path.index.searchsorted(close), -1, []
    for i, s, stop in breaks:
        a = start[i]
        if not ok[i] or a >= len(o) or a <= busy: continue
        entry = o[a]
        risk = max((entry - stop) * s, 0.3 * atr[i])
        if risk > 4 * atr[i]: continue
        stop, target = entry - s * risk, entry + s * REWARD * risk
        hit_stop = (l[a:] <= stop) if s > 0 else (h[a:] >= stop)
        hit_target = (h[a:] >= target) if s > 0 else (l[a:] <= target)
        any_hit = hit_stop | hit_target
        if not any_hit.any():
            out.append(dict(entry_time=path.index[a], side=s, entry=entry, stop=stop, target=target, result="open")); break
        j = int(any_hit.argmax()); b = a + j; lost = bool(hit_stop[j])  # stop first if both in one candle
        exit_ = (min(o[b], stop) if s > 0 else max(o[b], stop)) if lost else target
        hours = (path.index[b] - path.index[a]).total_seconds() / 3600
        rate = funding[path.index[a]:path.index[b]].mean() if funding is not None else flat_funding
        rate = 0.0 if rate != rate else rate
        fund_bps = s * rate * 100 * hours / 8
        net = (s * (exit_ - entry) - entry * (2 * cost + fund_bps) / 1e4) / risk
        out.append(dict(entry_time=path.index[a], side=s, entry=entry, stop=stop, target=target, result="loss" if lost else "win",
                        exit_time=path.index[b], exit=exit_, hours=hours, risk_pct=risk / entry * 100, net_R=net))
        busy = b
    return pd.DataFrame(out)


def summary(t):
    t = t[t["result"] != "open"] if len(t) else t
    if len(t) < 2: return dict(trades=len(t))
    r = t["net_R"]; eq = r.cumsum()
    streak = max((len(list(g)) for k, g in __import__("itertools").groupby(r < 0) if k), default=0)
    return dict(trades=len(t), wins=int((t.result == "win").sum()), win_pct=round((t.result == "win").mean() * 100, 1), avg_R=round(r.mean(), 3),
                total_R=round(r.sum(), 1), t=round(r.mean() / r.std() * len(r) ** .5, 2), max_dd_R=round((eq.cummax().clip(lower=0) - eq).max(), 1),
                lose_run=streak, long=f"{int((t.side > 0).sum())}/{r[t.side > 0].sum():+.1f}R", short=f"{int((t.side < 0).sum())}/{r[t.side < 0].sum():+.1f}R")


if __name__ == "__main__":
    job, data, dates, out = sys.argv[1:5]
    dates = json.loads(pathlib.Path(dates).read_text())
    news, fomc = morning_news(dates["bea"]), set(dates["fomc"])
    rows = []
    if job.startswith("delta:"):
        sym = job[6:]; metal = "silver" if sym.startswith("S") else "gold"
        base, path = load(f"{data}/{sym}_30m.json"), load(f"{data}/{sym}_1m.json")
        fund = load(f"{data}/FUNDING_{sym}_1h.json")["close"]
        for tf in RULE:
            for ex in (True, False):
                t = trades(open_only(base) if ex else base, path, tf, COST[metal], news, fomc, funding=fund, exclude=ex)
                rows.append(dict(data=f"Delta {sym}", tf=tf, exclusions=ex, **summary(t)))
                if ex and len(t): t.assign(symbol=sym, timeframe=tf).to_csv(f"{out}/trades_{sym}_{tf}.csv", index=False)
    else:
        name, file, metal, fr = job.split(":")
        base = load(f"{data}/{file}")
        for tf in RULE:
            if RULE[tf][1] < (base.index[1] - base.index[0]).total_seconds(): continue
            for ex in (True, False):
                t = trades(open_only(base) if ex else base, base, tf, COST[metal], news, fomc, flat_funding=float(fr), exclude=ex)
                rows.append(dict(data=name, tf=tf, exclusions=ex, **summary(t)))
                if ex and len(t): t.to_csv(f"{out}/long_{metal}_{tf}.csv", index=False)
    pd.DataFrame(rows).to_csv(f"{out}/summary_{job.split(':')[0 if not job.startswith('delta') else 1].replace(' ', '_')}.csv", index=False)
