"""Old and new rule over the last three years. Earlier candles only warm up swings and trend.
Usage: three_years.py DATA_DIR"""
import json, pathlib, sys
import numpy as np, pandas as pd
import backtest as B

START = pd.Timestamp("2023-12-27", tz="UTC")
if __name__ == "__main__":
    root = sys.argv[1]
    dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text())
    news, fomc = B.morning_news(dates["bea"]), set(dates["fomc"])
    rng, rows, keep = np.random.default_rng(0), [], []
    for metal, file, cost, fund, tfs in (("gold", "PAXG_30m.json", 1.5, .005, ("30m", "1h", "4h", "1d")), ("silver", "SI_1h.json", 5, .01, ("1h", "4h", "1d"))):
        base = B.load(f"{root}/{file}")
        for rule, b in (("old", base), ("new", B.open_only(base))):
            got = {}
            for tf in tfs:
                t = B.trades(b, base, tf, cost, news, fomc, flat_funding=fund)
                got[tf] = t[(t.entry_time >= START) & (t.result != "open")].assign(tf=tf)
            got["1h+4h"] = pd.concat([got["1h"], got["4h"]]).sort_values("entry_time")
            for tf, t in got.items():
                r = t.net_R.values
                ci = np.percentile([rng.choice(r, len(r)).mean() for _ in range(4000)], [2.5, 97.5]).round(2)
                months = (base.index[-1] - max(START, base.index[0])).days / 30.44
                rows.append(dict(metal=metal, rule=rule, tf=tf, per_month=round(len(t) / months, 1), low=ci[0], high=ci[1], **B.summary(t)))
            keep.append(got["1h+4h"].assign(metal=metal, rule=rule))
    pathlib.Path("results").mkdir(exist_ok=True)
    R = pd.DataFrame(rows); R.to_csv("results/three_years.csv", index=False)
    pd.set_option("display.width", 230); print(R.to_string(index=False))
    K = pd.concat(keep); print(K.groupby(["metal", "rule", K.entry_time.dt.year]).net_R.agg(["size", "sum"]).round(1).to_string())
