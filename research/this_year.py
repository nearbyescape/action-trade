"""Current rule, 2026 entries only. Earlier candles only warm up swings and trend.
Usage: this_year.py DATA_DIR"""
import json, pathlib, sys
import pandas as pd
import backtest as B

START = pd.Timestamp("2026-01-01", tz="Asia/Kolkata")
SETS = {"Delta gold (XAUTUSD)": ("XAUTUSD_30m", "XAUTUSD_1m", 1.5, "FUNDING_XAUTUSD_1h", .005),
        "Delta silver (SLVONUSD)": ("SLVONUSD_30m", "SLVONUSD_1m", 5, "FUNDING_SLVONUSD_1h", .01),
        "Full-year gold (PAXG)": ("PAXG_30m", None, 1.5, None, .005),
        "Full-year silver (COMEX)": ("SI_1h", None, 5, None, .01)}

if __name__ == "__main__":
    root = sys.argv[1]; dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text())
    news, fomc = B.morning_news(dates["bea"]), set(dates["fomc"]); every = []
    for name, (file, fine, cost, fund, flat) in SETS.items():
        base = B.load(f"{root}/{file}.json"); path = B.load(f"{root}/{fine}.json") if fine else base
        rates = B.load(f"{root}/{fund}.json")["close"] if fund else None
        for tf in B.RULE:
            if tf == "30m" and "30m" not in file: continue
            t = B.trades(B.open_only(base), path, tf, cost, news, fomc, funding=rates, flat_funding=flat)
            every.append(t[t.entry_time >= START].assign(market=name, tf=tf))
    T = pd.concat(every); done = T[T.result != "open"].sort_values("entry_time"); rows = []
    groups = {"30m": ["30m"], "1h": ["1h"], "4h": ["4h"], "1d": ["1d"], "1h+4h": ["1h", "4h"], "all": list(B.RULE)}
    for name in SETS:
        for g, tfs in groups.items():
            x = done[(done.market == name) & done.tf.isin(tfs)]
            if len(x) and not (g == "30m" and "COMEX" in name): rows.append(dict(market=name, tf=g, **B.summary(x)))
    R = pd.DataFrame(rows).drop(columns="t"); pd.set_option("display.width", 220); print(R.to_string(index=False)); R.to_csv("results/2026_summary.csv", index=False)
    k = done[done.tf.isin(["1h", "4h"])]; month = k.entry_time.dt.tz_convert("Asia/Kolkata").dt.strftime("%m")
    M = k.groupby([month, "market"]).agg(n=("net_R", "size"), wins=("result", lambda s: (s == "win").sum()), R=("net_R", "sum")).round(1).unstack(fill_value=0)
    print("\n1h+4h by month"); print(M.to_string()); print("still open", T[T.result == "open"][["market", "tf"]].values.tolist())
    for c in ("entry_time", "exit_time"): T[c.replace("time", "IST")] = pd.to_datetime(T[c], utc=True).dt.tz_convert("Asia/Kolkata").dt.strftime("%Y-%m-%d %H:%M")
    T["side"] = T.side.map({1: "BUY", -1: "SELL"})
    T = T[["market", "tf", "entry_IST", "side", "entry", "stop", "target", "exit_IST", "exit", "result", "net_R"]].rename(columns={"tf": "timeframe"}).round(2)
    T.sort_values(["market", "entry_IST"]).to_csv("results/2026_trades.csv", index=False)
