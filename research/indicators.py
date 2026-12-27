"""Standard indicators (textbook settings only) as filters on the current rule, and as extra entries in its trend.
Usage: indicators.py DATA_DIR MARKET OUT_DIR"""
import json, pathlib, sys
import numpy as np, pandas as pd
import backtest as B, improve as I

#          candles, replay path, cost, funding, from, to
MARKETS = {"dev_gold": ("PAXG_30m", None, 1.5, .005, None, I.CUT), "gold": ("PAXG_30m", None, 1.5, .005, I.CUT, None),
           "comex_gold": ("GC_1h", None, 1.5, .005, None, None), "silver": ("SI_1h", None, 5, .01, None, None),
           "delta_gold": ("XAUTUSD_30m", "XAUTUSD_1m", 1.5, .005, None, None), "delta_silver": ("SLVONUSD_30m", "SLVONUSD_1m", 5, .01, None, None),
           **{f"other_{k}": (f"{k}_1h", None, c, 0, None, None) for k, c in dict(PL=3, HG=2, CL=2.5, EURUSD=1, GBPUSD=1, JPY=1, AUDUSD=1.5).items()}}
ema = lambda x, n: x.ewm(span=n, adjust=False).mean()
wilder = lambda x, n: x.ewm(alpha=1 / n, adjust=False).mean()


def load(path):
    d = pd.DataFrame(json.loads(pathlib.Path(path).read_text()))
    d.index = pd.to_datetime(d["time"], unit="s", utc=True)
    if "volume" not in d: d["volume"] = 0.0
    return d[["open", "high", "low", "close", "volume"]].astype(float).sort_index()


def table(d):
    """All indicators, each using only candles up to and including the signal candle."""
    o, h, l, c, v = (d[k] for k in ("open", "high", "low", "close", "volume"))
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    up, dn = h.diff(), -l.diff()
    a14 = wilder(tr, 14)
    pdi = 100 * wilder(pd.Series(np.where((up > dn) & (up > 0), up, 0.0), d.index), 14) / a14
    mdi = 100 * wilder(pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), d.index), 14) / a14
    delta = c.diff()
    macd = ema(c, 12) - ema(c, 26)
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    width = 4 * sd / mid
    week = (d.index.tz_convert("America/New_York") + pd.Timedelta(hours=6)).strftime("%G-%V")
    cumv = v.groupby(week).cumsum()
    a10 = wilder(tr, 10).values; hl = ((h + l) / 2).values; cv = c.values
    ub, lb = hl + 3 * a10, hl - 3 * a10; st = np.ones(len(d)); line = lb.copy()
    for i in range(1, len(d)):
        ub[i] = min(ub[i], ub[i - 1]) if cv[i - 1] <= ub[i - 1] else ub[i]
        lb[i] = max(lb[i], lb[i - 1]) if cv[i - 1] >= lb[i - 1] else lb[i]
        st[i] = 1 if cv[i] > ub[i - 1] else -1 if cv[i] < lb[i - 1] else st[i - 1]
        line[i] = lb[i] if st[i] > 0 else ub[i]
    return pd.DataFrame(dict(o=o, h=h, l=l, c=c, e20=ema(c, 20), e50=ema(c, 50), e200=ema(c, 200), adx=wilder(100 * (pdi - mdi).abs() / (pdi + mdi), 14),
                             rsi=100 - 100 / (1 + wilder(delta.clip(lower=0), 14) / wilder(-delta.clip(upper=0), 14)), hist=macd - ema(macd, 9),
                             up=mid + 2 * sd, lo=mid - 2 * sd, squeeze=(width.shift(1) <= width.shift(1).rolling(100).quantile(.25)), st=st, line=line,
                             vr=v / v.rolling(20).mean().shift(1), vwap=(((h + l + c) / 3 * v).groupby(week).cumsum() / cumv.where(cumv > 0)),
                             hi20=h.rolling(20).max().shift(1), lo20=l.rolling(20).min().shift(1), lo5=l.rolling(5).min(), hi5=h.rolling(5).max(),
                             a=tr.rolling(20).mean()), index=d.index)


def filters(t, dxy):
    """name -> (allowed for buys, allowed for sells)"""
    f = {"EMA200 side": (t.c > t.e200, t.c < t.e200), "EMA50 vs EMA200": (t.e50 > t.e200, t.e50 < t.e200),
         "ADX above 20": (t.adx > 20,) * 2, "ADX above 25": (t.adx > 25,) * 2,
         "RSI not stretched": (t.rsi < 70, t.rsi > 30), "RSI strong (60/40)": (t.rsi > 60, t.rsi < 40),
         "MACD momentum": (t["hist"] > 0, t["hist"] < 0), "Supertrend agrees": (t.st > 0, t.st < 0),
         "Bollinger squeeze first": (t["squeeze"],) * 2, "Volume above 1.5x": (t.vr > 1.5,) * 2,
         "Weekly VWAP side": (t.c > t.vwap, t.c < t.vwap)}
    if dxy is not None: f["Dollar index agrees"] = (dxy < 0, dxy > 0)
    return {k: (a.values, b.values) for k, (a, b) in f.items()}


def entries(t):
    """name -> list of (index, side, stop); the caller keeps only those in the trend direction."""
    p = t.shift(1); up, dn = t.c > t.o, t.c < t.o; out = {}
    sl, ss = t.lo5 - .1 * t.a, t.hi5 + .1 * t.a
    def add(name, buy, sell, sb=sl, sx=ss):
        out[name] = [(i, 1, sb.iloc[i]) for i in np.flatnonzero(buy)] + [(i, -1, sx.iloc[i]) for i in np.flatnonzero(sell)]
    add("EMA20 pullback", (t.l <= t.e20) & (t.c > t.e20) & up & (p.c > p.e20), (t.h >= t.e20) & (t.c < t.e20) & dn & (p.c < p.e20))
    add("EMA50 pullback", (t.l <= t.e50) & (t.c > t.e50) & up & (p.c > p.e50), (t.h >= t.e50) & (t.c < t.e50) & dn & (p.c < p.e50))
    add("RSI pullback (40/60)", (p.rsi < 40) & (t.rsi >= 40), (p.rsi > 60) & (t.rsi <= 60))
    add("MACD cross", (p["hist"] <= 0) & (t["hist"] > 0), (p["hist"] >= 0) & (t["hist"] < 0))
    line = pd.Series(t.line.values, t.index)
    add("Supertrend flip", (p.st < 0) & (t.st > 0), (p.st > 0) & (t.st < 0), line, line)
    add("Bollinger band reclaim", (p.c < p.lo) & (t.c > t.lo), (p.c > p.up) & (t.c < t.up))
    add("Donchian 20 breakout", (t.c > t.hi20) & (p.c <= p.hi20), (t.c < t.lo20) & (p.c >= p.lo20), t.c - 2 * t.a, t.c + 2 * t.a)
    add("Weekly VWAP reclaim", (p.c < p.vwap) & (t.c > t.vwap), (p.c > p.vwap) & (t.c < t.vwap))
    return out


def setup(root, name):
    news, fomc, _ = I.context(root) if pathlib.Path(root, "GC_1d.json").exists() else (None,) * 3
    file, fine, cost, fund, lo, hi = MARKETS[name]
    base = load(f"{root}/{file}.json")
    if hi is not None: base = base[base.index < hi]
    path = load(f"{root}/{fine}.json") if fine else base
    clean = B.open_only(base); dx = load(f"{root}/DXY_1d.json"); dx.index = dx.index.normalize()
    dstate = pd.Series(np.sign(dx.close - ema(dx.close, 50)).values, dx.index + pd.Timedelta(days=1)); res = {}
    trend = {}
    for tf in ("4h", "1d"):
        x = B.resample(clean, tf); trend[tf] = pd.Series(B.structure(x)[0], x.index + pd.Timedelta(seconds=B.RULE[tf][1]))
    for tf in ("30m", "1h", "4h"):
        if tf == "30m" and "30m" not in file: continue
        rule, sec = B.RULE[tf]; d = B.resample(clean, tf)
        d["volume"] = clean.volume.resample(rule).sum().reindex(d.index)
        close = d.index + pd.Timedelta(seconds=sec); ok = ~B.excluded(close, sec, news, fomc)
        if lo is not None: ok &= close >= lo
        way = [trend[k].reindex(close, method="ffill").fillna(0).values for k in (("1d",) if tf == "4h" else ("4h", "1d"))]
        way = np.where(np.all([w == way[0] for w in way], axis=0), way[0], 0)
        _, br, atr = B.structure(d); t = table(d)
        good = lambda sig: [dict(i=i, s=s, stop=x, atr=atr[i]) for i, s, x in sorted(sig, key=lambda z: z[0]) if ok[i] and way[i] == s and atr[i] > 0 and (x - d.close.values[i]) * s < 0 and x == x]
        dxy = None if name.startswith("other_") and name[6:] not in ("PL", "HG", "CL") else dstate.reindex(close, method="ffill")
        dxy = None if dxy is None else dxy.set_axis(d.index)
        res[tf] = dict(close=close, sec=sec, base=good(br), filt=filters(t, dxy), new={k: good(v) for k, v in entries(t).items()})
    return res, path, cost, fund


def play(m, sig, path, cost, fund):
    return I.run(dict(sig=sig, close=m["close"], sec=m["sec"]), path, np.zeros(len(path), bool), cost, fund)


def merge(*lists):
    seen = {}
    for L in lists:
        for x in L: seen.setdefault(x["i"], x)
    return [seen[i] for i in sorted(seen)]


if __name__ == "__main__":
    root, name, out = sys.argv[1:4]
    res, path, cost, fund = setup(root, name); rows = []
    for tf, m in res.items():
        keep = lambda k, sig: [x for x in sig if m["filt"][k][0 if x["s"] > 0 else 1][x["i"]]]
        jobs = {("current rule", "base"): m["base"], **{(k, "filter"): keep(k, m["base"]) for k in m["filt"]},
                **{(k, "alone"): v for k, v in m["new"].items()}, **{(k, "added"): merge(m["base"], v) for k, v in m["new"].items()}}
        rows += [play(m, sig, path, cost, fund).assign(name=k, kind=kind, tf=tf, market=name) for (k, kind), sig in jobs.items()]
    pd.concat(rows).to_csv(f"{out}/{name}.csv", index=False)
