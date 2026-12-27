"""How often does each version trade, and what does chasing one trade a day cost?
Usage: daily.py DATA_DIR MARKET OUT_DIR"""
import sys
import numpy as np, pandas as pd
import backtest as B, improve as I, indicators as X


def london(root, name):
    """Guaranteed daily trade: 08:00 UTC, in the 1d trend, stop beyond the last 24 open-market hours."""
    news, fomc, _ = I.context(root); file, fine, cost, fund, lo, hi = X.MARKETS[name]
    base = X.load(f"{root}/{file}.json"); base = base[base.index < hi] if hi is not None else base
    clean = B.open_only(base); d = B.resample(clean, "1h"); close = d.index + pd.Timedelta("1h"); x = B.resample(clean, "1d")
    way = pd.Series(B.structure(x)[0], x.index + pd.Timedelta("1D")).reindex(close, method="ffill").fillna(0).values
    ok = ~B.excluded(close, 3600, news, fomc) & (close.hour == 8) & ((close >= lo) if lo is not None else True)
    low, high, atr = d.low.rolling(24).min().values, d.high.rolling(24).max().values, (d.high - d.low).rolling(20).mean().values
    sig = [dict(i=i, s=way[i], stop=low[i] - .1 * atr[i] if way[i] > 0 else high[i] + .1 * atr[i], atr=atr[i]) for i in np.flatnonzero(ok) if way[i] and atr[i] > 0]
    return dict(sig=sig, close=close, sec=3600)


if __name__ == "__main__":
    root, name, out = sys.argv[1:4]
    res, path, cost, fund = X.setup(root, name); none = np.zeros(len(path), bool); rows = []
    for tf, m in res.items():
        for k in (1, 2):
            rows.append(I.run(dict(sig=m["base"], close=m["close"], sec=m["sec"]), path, none, cost, fund, stack=k).assign(tf=tf, limit=k))
    # wide stops are allowed here, and trades may overlap, so that every permitted day really gets its trade
    rows.append(I.run(london(root, name), path, none, cost, fund, stack=99, max_risk=99).assign(tf="daily", limit=99))
    pd.concat(rows).assign(market=name).to_csv(f"{out}/{name}.csv", index=False)
