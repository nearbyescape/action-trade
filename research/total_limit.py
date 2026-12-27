"""What if the limit counts all open gold trades together, not each timeframe? Usage: total_limit.py DATA_DIR"""
import json, pathlib, sys
import pandas as pd
import backtest as B
from action_trade import strategy as st

START = pd.Timestamp("2023-12-27", tz="UTC")
if __name__ == "__main__":
    n = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text()); events = B.event_times(B.morning_news(n["bea"]), set(n["fomc"]))
    raw = B.load(f"{sys.argv[1]}/PAXG_30m.json"); base = B.open_only(raw); o, h, l = (raw[k].values for k in ("open", "high", "low")); every = []
    for tf in ("1h", "4h"):
        d = B.resample(base, tf); atr = pd.Series(B.structure(d)[2], index=d.index + pd.Timedelta(seconds=B.RULE[tf][1]))
        t = B.simulate(base, raw, tf, 1.5, events, flat_funding=.005); t = t[t.result.isin(["win", "loss", "open"]) | (t.reason == "trade already open")]
        for x in t.itertuples():  # play out every signal, whether or not a trade was open
            if abs(x.entry - x.stop) > st.MAX_RISK * atr[x.signal_time]: continue
            a = raw.index.get_loc(x.entry_time); s = x.side; hs = (l[a:] <= x.stop) if s > 0 else (h[a:] >= x.stop); hit = hs | ((h[a:] >= x.target) if s > 0 else (l[a:] <= x.target)); risk = abs(x.entry - x.stop)
            if not hit.any(): every.append((x.entry_time, raw.index[-1] + pd.Timedelta("1D"), tf, None)); continue
            j = int(hit.argmax()); b = a + j; out = (min(o[b], x.stop) if s > 0 else max(o[b], x.stop)) if hs[j] else x.target; hours = (raw.index[b] - raw.index[a]).total_seconds() / 3600
            every.append((x.entry_time, raw.index[b], tf, (s * (out - x.entry) - x.entry * (3 + s * .5 * hours / 8) / 1e4) / risk))
    every.sort(key=lambda t: (t[0], t[2] != "4h"))  # the 4h signal goes first if both come together
    for name, each, total in (("Focused: 1 per timeframe", 1, 9), ("Active: 2 per timeframe, up to 4", 2, 9), ("2 in total", 2, 2), ("3 in total", 2, 3)):
        live, R = [], []
        for t in every:
            live = [x for x in live if x[1] >= t[0]]
            if len(live) >= total or sum(x[2] == t[2] for x in live) >= each: continue
            live.append(t)
            if t[3] is not None and t[0] >= START: R.append(t[3])
        r = pd.Series(R); c = r.cumsum(); print(f"{name:34} trades {len(r)} per month {len(r) / 36:.1f} win {(r > 0).mean():.0%} total {r.sum():+.1f}R dip {(c.cummax().clip(lower=0) - c).max():.1f}R")
