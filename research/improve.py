"""Test one change at a time to the 1:2 breakout rule. All thresholds were written before seeing results."""
import json, pathlib, sys
import numpy as np, pandas as pd
import backtest as B

BASE = dict(cost_cap=None, close_loc=None, impulse=False, max_risk=4.0, min_risk=0.3, max_ext=None, max_leg=None,
            hours=None, squeeze=None, agree=False, entry="market", breakeven=False, stop="swing",
            trend60=False, day_level=False, week_level=False, month_level=False, vol_up=False, weekly=False, stack=1)  # stack = trades allowed open at once
VARIANTS = {
    "baseline": {},
    "F1 cost under 10% of risk": dict(cost_cap=0.10),
    "F2 strong close (outer 30%)": dict(close_loc=0.7),
    "F3 impulse candle": dict(impulse=True),
    "F4 stop under 2.5 ranges": dict(max_risk=2.5),
    "F5 stop over 1 range": dict(min_risk=1.0),
    "F6 not chasing (within 1 range)": dict(max_ext=1.0),
    "F7 first two breaks of a move": dict(max_leg=2),
    "F8 London and New York hours": dict(hours=(7, 20)),
    "F9 tight range before break": dict(squeeze=4.0),
    "F10 gold and silver 1d agree": dict(agree=True),
    "E1 enter on pullback to level": dict(entry="pullback"),
    "E2 stop to entry at +1R": dict(breakeven=True),
    "S1 stop under last 3 candles": dict(stop="recent"),
    # second round, written after round one on development data only
    "G1 60-day trend agrees": dict(trend60=True),
    "G2 breaks previous day's high/low": dict(day_level=True),
    "G3 breaks 5-day high/low": dict(week_level=True),
    "G4 breaks 20-day high/low": dict(month_level=True),
    "G5 volatility rising": dict(vol_up=True),
    "G6 first break of a move only": dict(max_leg=1),
    "G7 weekly trend agrees": dict(weekly=True),
}


def prepare(base, tf, news, fomc, partner=None, weekly=None):
    """Everything that does not depend on the variant."""
    sec = B.RULE[tf][1]
    d = B.resample(base, tf)
    close = d.index + pd.Timedelta(seconds=sec)
    _, breaks, atr = B.structure(d)
    ok = ~B.excluded(close, sec, news, fomc)
    side = np.zeros(len(d))
    for i, s, _ in breaks: side[i] = s
    for higher in {"30m": ("4h", "1d"), "1h": ("4h", "1d"), "4h": ("1d",)}[tf]:
        x = B.resample(base, higher)
        t = pd.Series(B.structure(x)[0], index=x.index + pd.Timedelta(seconds=B.RULE[higher][1]))
        ok &= t.reindex(close, method="ffill").fillna(0).values == side
    o, h, l, c = (d[k].values for k in ("open", "high", "low", "close"))
    hi10 = pd.Series(h).rolling(10).max().shift(1).values; lo10 = pd.Series(l).rolling(10).min().shift(1).values
    lo3 = pd.Series(l).rolling(3).min().values; hi3 = pd.Series(h).rolling(3).max().values
    other = np.zeros(len(d))
    if partner is not None:
        t = pd.Series(B.structure(partner)[0], index=partner.index + pd.Timedelta(days=1))
        other = t.reindex(close, method="ffill").fillna(0).values
    # daily context uses completed weekday candles only, so weekends do not create false levels
    day = B.resample(base, "1d"); day = day[day.index.dayofweek < 5]
    known = lambda x: x.set_axis(x.index + pd.Timedelta(days=1)).reindex(close, method="ffill").values
    c60 = known(np.sign(day["close"] - day["close"].shift(60)))
    ups = {k: known(day["high"].rolling(k).max()) for k in (1, 5, 20)}
    dns = {k: known(day["low"].rolling(k).min()) for k in (1, 5, 20)}
    wk = (base if weekly is None else weekly).resample("W-SUN").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    wk = pd.Series(B.structure(wk)[0], index=wk.index + pd.Timedelta(days=1)).reindex(close, method="ffill").fillna(0).values
    tr = pd.Series(h - l); vol = (tr.rolling(20).mean() > tr.rolling(100).mean()).values
    rows, leg, last = [], 0, 0
    # the broken level is the last confirmed swing, recomputed here exactly as in B.structure
    win = 2 * B.SWING + 1
    top, bot = pd.Series(h).rolling(win).max().values, pd.Series(l).rolling(win).min().values
    SH = pd.Series(np.where(np.r_[np.zeros(B.SWING), h[:-B.SWING]] == top, top, np.nan)).ffill().shift(1).values
    SL = pd.Series(np.where(np.r_[np.zeros(B.SWING), l[:-B.SWING]] == bot, bot, np.nan)).ffill().shift(1).values
    for i, s, stop in breaks:
        leg = leg + 1 if s == last else 1; last = s
        if not ok[i]: continue
        rng = max(h[i] - l[i], 1e-9); a = atr[i]; level = SH[i] if s > 0 else SL[i]
        rows.append(dict(i=i, s=s, stop=stop, atr=a, level=level, leg=leg, hour=close[i].hour,
                         loc=(c[i] - l[i]) / rng if s > 0 else (h[i] - c[i]) / rng, body=abs(c[i] - o[i]) / rng, rng=rng / a,
                         ext=s * (c[i] - level) / a, squeeze=(hi10[i] - lo10[i]) / a, agree=other[i] == s, trend60=c60[i] == s, vol_up=vol[i], weekly=wk[i] == s,
                         **{n: (c[i] > ups[k][i]) if s > 0 else (c[i] < dns[k][i])
                            for n, k in (("day_level", 1), ("week_level", 5), ("month_level", 20))},
                         recent=(lo3[i] - 0.1 * a) if s > 0 else (hi3[i] + 0.1 * a)))
    return dict(sig=rows, close=close, sec=sec)


def run(p, path, blocked, cost, funding, **kw):
    v = {**BASE, **kw}
    o, h, l = (path[k].values for k in ("open", "high", "low")); n = len(o)
    start = path.index.searchsorted(p["close"]); step = (path.index[1] - path.index[0]).total_seconds()
    wait = int(6 * p["sec"] / step); busy, out = [], []
    for x in p["sig"]:
        a, s, R = start[x["i"]], x["s"], x["atr"]
        busy = [b for b in busy if b >= a]
        if a >= n or len(busy) >= v["stack"]: continue
        if v["close_loc"] and x["loc"] < v["close_loc"]: continue
        if v["impulse"] and not (x["body"] >= 0.5 and x["rng"] >= 1): continue
        if v["max_ext"] and x["ext"] > v["max_ext"]: continue
        if v["max_leg"] and x["leg"] > v["max_leg"]: continue
        if v["hours"] and not v["hours"][0] <= x["hour"] <= v["hours"][1]: continue
        if v["squeeze"] and not x["squeeze"] <= v["squeeze"]: continue
        if any(v[k] and not x[k] for k in ("agree", "trend60", "day_level", "week_level", "month_level", "vol_up", "weekly")): continue
        entry = o[a]
        if v["entry"] == "pullback":  # resting order at the broken level, live for 6 signal candles, never filled in a blocked window
            e = min(n, a + wait); lim = x["level"] * (1 - s * 1e-4)
            touch = ((l[a:e] <= lim) if s > 0 else (h[a:e] >= lim)) & ~blocked[a:e]
            if not touch.any(): continue
            a = a + int(touch.argmax()); entry = min(o[a], x["level"]) if s > 0 else max(o[a], x["level"])
        stop = x["recent"] if v["stop"] == "recent" else x["stop"]
        risk = (entry - stop) * s
        if risk < v["min_risk"] * R:
            if v["min_risk"] > 0.3: continue
            risk = v["min_risk"] * R
        if risk > v["max_risk"] * R or (v["cost_cap"] and entry * 2 * cost / 1e4 > v["cost_cap"] * risk): continue
        stop, target = entry - s * risk, entry + s * B.REWARD * risk
        hs = (l[a:] <= stop) if s > 0 else (h[a:] >= stop); ht = (h[a:] >= target) if s > 0 else (l[a:] <= target)
        if v["entry"] == "pullback": ht[0] = False  # the high may have come before the fill
        hit = hs | ht
        j = int(hit.argmax()) if hit.any() else None
        if v["breakeven"]:
            one = (h[a:] >= entry + risk) if s > 0 else (l[a:] <= entry - risk)
            k = int(one.argmax()) if one.any() else None
            if k is not None and (j is None or k < j):
                back = (l[a + k + 1:] <= entry) if s > 0 else (h[a + k + 1:] >= entry)
                m = k + 1 + int(back.argmax()) if back.any() else None
                if m is not None and (j is None or m <= j):
                    f = s * funding * 100 * (m * step / 3600) / 8
                    out.append((path.index[a], s, "flat", -entry * (2 * cost + f) / 1e4 / risk)); busy.append(a + m); continue
        if j is None: busy.append(n); continue  # still open at the end of the data
        b = a + j; lost = bool(hs[j]); ex = (min(o[b], stop) if s > 0 else max(o[b], stop)) if lost else target
        if lost and j == 0 and v["entry"] == "pullback": ex = stop
        f = s * funding * 100 * (j * step / 3600) / 8
        out.append((path.index[a], s, "loss" if lost else "win", (s * (ex - entry) - entry * (2 * cost + f) / 1e4) / risk)); busy.append(b)
    return pd.DataFrame(out, columns=["time", "side", "result", "net_R"])


def context(root):
    dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text())
    news, fomc = B.morning_news(dates["bea"]), set(dates["fomc"])
    day = {k: B.load(f"{root}/{k}_1d.json") for k in ("GC", "SI")}
    for k in day: day[k].index = day[k].index.normalize()
    return news, fomc, day


def market(root, file, news, fomc, partner, lo=None, hi=None):
    base = B.load(f"{root}/{file}")
    base = base[(base.index >= (lo or base.index[0])) & (base.index < (hi or base.index[-1] + pd.Timedelta("1D")))]
    step = int((base.index[1:] - base.index[:-1]).min().total_seconds()) or 1800
    blocked = B.excluded(base.index + pd.Timedelta(seconds=1800), 1800, news, fomc)
    return base, blocked, {tf: prepare(base, tf, news, fomc, partner) for tf in ("1h", "4h")}


CUT = pd.Timestamp("2024-08-05", tz="UTC")
if __name__ == "__main__":
    root, group = sys.argv[1:3]
    news, fomc, day = context(root)
    sets = {"gold_dev": [("PAXG_30m.json", 1.5, .005, day["SI"], None, CUT)],
            "fx": [(f"{k}_1h.json", c, 0, None, None, None) for k, c in (("EURUSD", 1), ("GBPUSD", 1), ("JPY", 1), ("AUDUSD", 1.5))],
            "comm": [(f"{k}_1h.json", c, 0, None, None, None) for k, c in (("PL", 3), ("HG", 2), ("CL", 2.5))]}[group]
    res = {k: [] for k in VARIANTS}
    for file, cost, fund, partner, lo, hi in sets:
        base, blocked, prep = market(root, file, news, fomc, partner, lo, hi)
        for name, kw in VARIANTS.items():
            if name.startswith("F10") and partner is None: continue
            for tf in ("1h", "4h"):
                res[name].append(run(prep[tf], base, blocked, cost, fund, **kw).assign(tf=tf, market=file.split("_")[0]))
    pd.concat([pd.concat(v).assign(variant=k) for k, v in res.items() if v]).to_csv(f"{sys.argv[3]}/dev_{group}.csv", index=False)
