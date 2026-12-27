"""Take new signals while earlier trades are still open (1, 2 or 3 at once per timeframe).
Usage: stack.py DATA_DIR MARKET OUT_DIR"""
import sys
import numpy as np, pandas as pd
import improve as I, indicators as X

if __name__ == "__main__":
    root, name, out = sys.argv[1:4]
    res, path, cost, fund = X.setup(root, name); rows = []
    for tf, m in res.items():
        for k in (1, 2, 3):
            rows.append(I.run(dict(sig=m["base"], close=m["close"], sec=m["sec"]), path, np.zeros(len(path), bool), cost, fund, stack=k).assign(tf=tf, stack=k, market=name))
    pd.concat(rows).to_csv(f"{out}/{name}.csv", index=False)
