"""Write the three-year trade list shown in the app. Usage: history.py DATA_DIR
Gold is PAXG, which trades all day like Delta. Silver is COMEX, which starts in August 2024."""
import json, pathlib, sys
import pandas as pd
import backtest as B

START = pd.Timestamp("2023-12-27", tz="UTC"); HERE = pathlib.Path(__file__).resolve()
if __name__ == "__main__":
    dates = json.loads(HERE.with_name("news_dates.json").read_text()); events = B.event_times(B.morning_news(dates["bea"]), set(dates["fomc"])); out, end = [], START
    for metal, file, cost, fund in (("Gold", "PAXG_30m", 1.5, .005), ("Silver", "SI_1h", 5, .01)):
        raw = B.load(f"{sys.argv[1]}/{file}.json"); base = B.open_only(raw); end = max(end, raw.index[-1])
        for tf in ("1h", "4h"):
            t = B.simulate(base, raw, tf, cost, events, flat_funding=fund, second=metal == "Gold"); t = t[t.result.isin(["win", "loss"]) & (t.entry_time >= START)]
            out += [dict(time=int(x.entry_time.timestamp()), metal=metal, tf=tf, side="BUY" if x.side > 0 else "SELL", extra=bool(x.extra), core=metal == "Gold", result=x.result, R=round(x.net_R, 3)) for x in t.itertuples()]
    out.sort(key=lambda t: t["time"]); (HERE.parents[1] / "action_trade/history.json").write_text(json.dumps(dict(start=int(START.timestamp()), end=int(end.timestamp()), trades=out), separators=(",", ":")))
    T = pd.DataFrame(out); dip = lambda r: round((r.cumsum().cummax().clip(lower=0) - r.cumsum()).max(), 1)
    for n, t in (("gold focused", T[T.core & ~T.extra]), ("gold active", T[T.core]), ("gold 4h", T[T.core & ~T.extra & (T.tf == "4h")]), ("silver", T[~T.core])): print(n, len(t), f"{(t.R > 0).mean():.0%}", round(t.R.sum(), 1), "dip", dip(t.R))
