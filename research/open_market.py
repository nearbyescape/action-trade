"""Version C: build candles, swings and trend from open-market prices only (no weekend, daily-break or holiday
candles). Exits still replay on every price, because an open trade lives through weekends.
Usage: open_market.py DATA_DIR MARKET OUT_DIR"""
import sys
import numpy as np, pandas as pd
import backtest as B, improve as I
from backtest import open_only
from holdout import MARKETS



if __name__ == "__main__":
    root, name, out = sys.argv[1:4]
    news, fomc, _ = I.context(root)
    file, fine, _, cost, fund, since = MARKETS[name]
    base = B.load(f"{root}/{file}")
    if name.startswith("dev"): base = base[base.index < I.CUT]
    path = B.load(f"{root}/{fine}") if fine else base
    rows = []
    for v, b in (("baseline", base), ("C", open_only(base))):
        for tf in ("30m", "1h", "4h"):
            if tf == "30m" and "30m" not in file: continue
            p = I.prepare(b, tf, news, fomc)
            if since is not None: p["sig"] = [x for x in p["sig"] if p["close"][x["i"]] >= since]
            for mult in (1, 2):
                rows.append(I.run(p, path, np.zeros(len(path), bool), cost * mult, fund).assign(market=name, tf=tf, version=v, cost=mult))
    pd.concat(rows).to_csv(f"{out}/{name.replace(' ', '_')}.csv", index=False)
