"""When is a gold trade likely enough to warn about before the candle closes?
Looks at every 5 minutes inside every 1h and 4h candle and asks: given what was known then, did a trade follow at the close?
Usage: ready.py CANDLES_30M CANDLES_FINE START [END]"""
import json, pathlib, sys
import numpy as np, pandas as pd
import backtest as B
from action_trade import strategy as st


def states(d):
    """After each candle closes: swing high, swing low, whether each is unbroken, average range."""
    h, l, c = (d[k].values for k in ("high", "low", "close")); n = st.SWING; w = 2 * n + 1; atr = B.structure(d)[2]; hi = lo = np.nan; fh = fl = False; out = []
    top, bot = pd.Series(h).rolling(w).max().values, pd.Series(l).rolling(w).min().values
    for i in range(len(c)):
        if c[i] > hi: fh = False
        elif c[i] < lo: fl = False
        if i >= w - 1:
            if h[i - n] == top[i]: hi, fh = h[i - n], not c[i] > h[i - n]
            if l[i - n] == bot[i]: lo, fl = l[i - n], not c[i] < l[i - n]
        out.append((hi, lo, fh, fl, atr[i]))
    return np.array(out, float)


def samples(f30, fine, start, end):
    dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text()); events = B.event_times(B.morning_news(dates["bea"]), set(dates["fomc"]))
    raw, m = B.load(f30), B.load(fine); base = B.open_only(raw); step = pd.Series(m.index[:200]).diff().median(); rows = []
    for tf in ("1h", "4h"):
        sec = B.RULE[tf][1]; size = pd.Timedelta(seconds=sec); d = B.resample(base, tf); s = states(d); t = B.simulate(base, raw, tf, 1.5, events, flat_funding=.005, second=True)
        t = t[t.result.isin(["win", "loss", "open"])]; hit = set(t.signal_time); ends = d.index + size; trend = [st.trend_at(base, k, ends) for k in st.HIGHER[tf]]; bad = np.any(list(B.exclusions(ends + size, sec, events).values()), axis=0)
        en, ex = t.entry_time.values, t.exit_time.fillna(raw.index[-1] + size).values
        for i in range(30, len(d) - 1):
            due = ends[i] + size
            if due < start or due > end or bad[i] or d.index[i + 1] != ends[i]: continue
            side = trend[0][i] if all(x[i] == trend[0][i] for x in trend) else 0
            if side == 0: continue
            level, stop, fresh = (s[i, 0], s[i, 1], s[i, 2]) if side > 0 else (s[i, 1], s[i, 0], s[i, 3])
            if not fresh or ((en < ends[i].to_datetime64()) & (ex >= ends[i].to_datetime64())).sum() >= 2: continue
            a = m.index.searchsorted(ends[i]); b = m.index.searchsorted(due)
            for k in range(a, b - 1):
                p = m["close"].values[k]
                if (p - stop) * side > st.MAX_RISK * s[i, 4]: continue
                rows.append((tf, due, int((due - m.index[k] - step).total_seconds() // 60), side * (p - level) / s[i, 4], due in hit))
    return pd.DataFrame(rows, columns=["tf", "due", "left", "x", "y"])


if __name__ == "__main__":
    T = lambda x: pd.Timestamp(x, tz="UTC"); d = samples(sys.argv[1], sys.argv[2], T(sys.argv[3]), T(sys.argv[4])); d.to_pickle(sys.argv[5]); print(len(d), "moments;", d[d.y].groupby("tf").due.nunique().to_dict(), "trades")
