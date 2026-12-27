"""Make test data for the phone engine from the Python rule. Usage: fixture.py OUT.json.gz [DELTA_DATA_DIR SYMBOL]
Without a data folder the prices are random but fixed, so the file can be kept with the code."""
import gzip, json, pathlib, sys
import numpy as np, pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[2]; sys.path[:0] = [str(ROOT), str(ROOT / "tests"), str(ROOT / "research")]
from action_trade import calendars, strategy as st
from action_trade.service import MARKETS, Service

out, args = sys.argv[1], sys.argv[2:]
if args:
    import backtest as B
    symbol = args[1]; raw, fine, funding = (B.load(f"{args[0]}/{f}.json") for f in (f"{symbol}_30m", f"{symbol}_1m", f"FUNDING_{symbol}_1h"))
else:
    from test_strategy import walk
    symbol = "XAUTUSD"; one = walk(170, 11, "1min", "2026-07-10"); one = one.iloc[:-17]
    one[["open", "high", "low", "close"]] = ((one - 3500) / 5 + 3500).round(2)
    raw = one.resample("30min").agg({"open": "first", "high": "max", "low": "min", "close": "last"}); raw = raw[raw.index + pd.Timedelta("30min") <= one.index[-1] + pd.Timedelta("1min")]
    i = pd.date_range(one.index[0], one.index[-1], freq="1h"); r = np.random.default_rng(3).normal(.005, .003, len(i)).round(5); funding = pd.DataFrame(dict(open=r, high=r, low=r, close=r), index=i); fine = one
end30, end1 = raw.index[-1] + pd.Timedelta("30min"), fine.index[-1] + pd.Timedelta("1min"); now = end1 if end1.floor("30min") <= end30 else end30
split = (now - pd.Timedelta("36h")).ceil("30min"); fine = fine[fine.index >= split]  # the phone keeps one-minute prices only for recent days
path = pd.concat([raw[raw.index < split], fine[fine.index < now]]); base = st.open_only(raw[raw.index < now]); m = MARKETS[symbol]
events = pd.DatetimeIndex([t for t, _ in calendars.events()]); rows, frames = [], {}
svc = Service.__new__(Service); svc.event_index = events
for tf in st.RULE:
    t = st.simulate(base, path, tf, m["cost"], events, funding["close"], m["funding"], now=now, second=tf in m["second"]); frames[tf] = st.resample(base, tf, now); rows += [svc.row(symbol, tf, x) for x in t.to_dict("records")]
pack = lambda d: [[int(t.timestamp()), *map(float, r)] for t, r in zip(d.index, d[["open", "high", "low", "close"]].values)]
hours = pd.date_range("2026-01-01", "2027-12-31", freq="30min", tz="UTC"); why = {}
for tf in ("30m", "1h", "4h", "1d"):
    x = st.exclusions(hours, st.RULE[tf][1], events); why[tf] = "".join(next((k[0] for k, v in x.items() if v[i]), ".") for i in range(len(hours)))
shut = st.open_only(pd.DataFrame(index=hours)).index
data = dict(symbol=symbol, raw=pack(raw), fine=pack(fine), funding=pack(funding), now=int(now.timestamp()), trades=rows, plan=svc.plan(symbol, frames, rows, now), blocked=dict(start=int(hours[0].timestamp()), why=why),
            opens=[int(t.timestamp()) for t in shut[:2000]], swings=len(st.swings(frames["1h"])))
with gzip.GzipFile(out, "wb", mtime=0) as f: f.write(json.dumps(data).encode())
print(symbol, len(raw), "half hours,", len(rows), "signals,", sum(r["result"] in ("win", "loss", "open") for r in rows), "trades,", pathlib.Path(out).stat().st_size // 1024, "KB")
