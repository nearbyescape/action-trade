"""One-time judgement of the chosen versions on data not used to choose them. Usage: holdout.py DATA_DIR MARKET OUT_DIR"""
import sys
import numpy as np, pandas as pd
import backtest as B, improve as I

VERSIONS = {"baseline": {}, "A": dict(max_leg=2, hours=(7, 20)), "B": dict(max_leg=2, hours=(7, 20), weekly=True)}
#          signal candles      replay path        daily file for weekly trend, cost, funding, signals from
MARKETS = {
    "dev gold (used to choose)": ("PAXG_30m.json", None, None, 1.5, .005, None),
    "PAXG gold 2024-26": ("PAXG_30m.json", None, None, 1.5, .005, I.CUT),
    "COMEX gold 2024-26": ("GC_1h.json", None, "GC", 1.5, .005, None),
    "COMEX silver 2024-26": ("SI_1h.json", None, "SI", 5, .01, None),
    "Delta XAUTUSD": ("XAUTUSD_30m.json", "XAUTUSD_1m.json", "GC", 1.5, .005, None),
    "Delta PAXGUSD": ("PAXGUSD_30m.json", "PAXGUSD_1m.json", "GC", 1.5, .005, None),
    "Delta SLVONUSD": ("SLVONUSD_30m.json", "SLVONUSD_1m.json", "SI", 5, .01, None),
}

if __name__ == "__main__":
    root, name, out = sys.argv[1:4]
    news, fomc, day = I.context(root)
    file, fine, metal, cost, fund, since = MARKETS[name]
    base = B.load(f"{root}/{file}")
    if name.startswith("dev"): base = base[base.index < I.CUT]
    path = B.load(f"{root}/{fine}") if fine else base
    rows = []
    for tf in ("1h", "4h"):
        p = I.prepare(base, tf, news, fomc, weekly=day[metal] if metal else None)
        if since is not None: p["sig"] = [x for x in p["sig"] if p["close"][x["i"]] >= since]
        for v, kw in VERSIONS.items():
            for mult in (1, 2):
                rows.append(I.run(p, path, np.zeros(len(path), bool), cost * mult, fund, **kw).assign(market=name, tf=tf, version=v, cost=mult))
    pd.concat(rows).to_csv(f"{out}/{name.replace(' ', '_')}.csv", index=False)
