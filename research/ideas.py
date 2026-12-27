"""Four price-action ideas, written down before seeing any result. Usage: ideas.py DATA_DIR
Pass mark: a higher average R than the current rule on gold before August 2024 AND on most of the seven other
markets. Only then is an idea judged on the last three years. The rule, the 1:2 target and the exclusions stay fixed.

room      skip if an unbroken daily swing lies between entry and target
confirm   wait for a second candle to close beyond the level before entering
reentry   after a stop-out, enter once more if price closes back beyond the level within 20 candles
pause     after two straight losses, wait for a new daily break before trading again"""
import json, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import backtest as B
from action_trade import strategy as st

IDEAS = ("current", "room", "confirm", "reentry", "pause")
CUT, START = pd.Timestamp("2024-08-05", tz="UTC"), pd.Timestamp("2023-12-27", tz="UTC")


def daily_levels(base):
    """After each daily close: unbroken swing highs, unbroken swing lows. Also the times of daily breaks."""
    d = B.resample(base, "1d"); h, l, c = (d[k].values for k in ("high", "low", "close")); n = st.SWING; ups, dns, hi, lo = [], [], [], []
    for i in range(len(d)):
        if i >= 2 * n:
            if h[i - n] == h[i - 2 * n:i + 1].max(): hi.append(h[i - n])
            if l[i - n] == l[i - 2 * n:i + 1].min(): lo.append(l[i - n])
        hi, lo = [x for x in hi if x > c[i]], [x for x in lo if x < c[i]]
        ups.append(np.array(hi)); dns.append(np.array(lo))
    end = d.index + pd.Timedelta(days=1)
    return end, ups, dns, end[[i for i, *_ in B.structure(d)[1]]]


def run(idea, base, path, tf, cost, events, funding):
    sec = B.RULE[tf][1]; d = B.resample(base, tf); close = d.index + pd.Timedelta(seconds=sec); c = d["close"].values
    _, breaks, atr = B.structure(d); bad = np.any(list(B.exclusions(close, sec, events).values()), axis=0)
    trends = [st.trend_at(base, k, close) for k in st.HIGHER[tf]]; o, h, l = (path[k].values for k in ("open", "high", "low"))
    start = path.index.searchsorted(close); dend, ups, dns, dbreak = daily_levels(base) if idea in ("room", "pause") else (None,) * 4
    todo = [(i, s, stop, None) for i, s, stop in breaks]; busy, losses, last_loss, out = -1, 0, None, []
    # the broken level: the last swing known before the breaking candle
    H, L = d["high"].values, d["low"].values; w = 2 * st.SWING + 1
    top, bot = pd.Series(H).rolling(w).max().values, pd.Series(L).rolling(w).min().values; back = np.r_[np.full(st.SWING, np.nan), H[:-st.SWING]], np.r_[np.full(st.SWING, np.nan), L[:-st.SWING]]
    SH = pd.Series(np.where(back[0] == top, top, np.nan)).ffill().shift(1).values; SL = pd.Series(np.where(back[1] == bot, bot, np.nan)).ffill().shift(1).values
    while todo:
        i, s, stop, again = todo.pop(0); level = again or (SH[i] if s > 0 else SL[i])
        if any(t[i] != s for t in trends): continue
        if idea == "confirm":
            i += 1
            if i >= len(c) or (c[i] - level) * s <= 0: continue
        a = start[i]
        if bad[i] or a >= len(o) or a <= busy: continue
        entry = o[a]; risk = max((entry - stop) * s, .3 * atr[i])
        if risk > st.MAX_RISK * atr[i]: continue
        stop, target = entry - s * risk, entry + s * st.REWARD * risk
        if idea == "room":
            k = dend.searchsorted(close[i], side="right") - 1
            if k >= 0 and (((ups[k] > entry) & (ups[k] < target)).any() if s > 0 else ((dns[k] < entry) & (dns[k] > target)).any()): continue
        if idea == "pause" and losses >= 2:
            k = dbreak.searchsorted(close[i], side="right") - 1
            if k < 0 or dbreak[k] <= last_loss: continue
            losses = 0
        hs = (l[a:] <= stop) if s > 0 else (h[a:] >= stop); hit = hs | ((h[a:] >= target) if s > 0 else (l[a:] <= target))
        if not hit.any(): break
        j = int(hit.argmax()); b = a + j; lost = bool(hs[j]); ex = (min(o[b], stop) if s > 0 else max(o[b], stop)) if lost else target
        hours = (path.index[b] - path.index[a]).total_seconds() / 3600
        out.append((path.index[a], s, (s * (ex - entry) - entry * (2 * cost + s * funding * 100 * hours / 8) / 1e4) / risk)); busy = b
        losses, last_loss = (losses + 1, path.index[b]) if lost else (0, last_loss)
        if idea == "reentry" and lost and again is None:
            m = close.searchsorted(path.index[b], side="right"); k = next((q for q in range(m, min(m + 20, len(c))) if (c[q] - level) * s > 0), None)
            if k is not None:
                far = L[i + 1:k + 1].min() if s > 0 else H[i + 1:k + 1].max(); todo.append((k, s, far, level)); todo.sort(key=lambda x: x[0])
    return pd.DataFrame(out, columns=["time", "side", "R"]).assign(tf=tf)


def job(a):
    root, name, cost, fund, idea = a
    dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text()); events = B.event_times(B.morning_news(dates["bea"]), set(dates["fomc"]))
    raw = B.load(f"{root}/{name}.json"); base = B.open_only(raw)
    return pd.concat([run(idea, base, raw, tf, cost, events, fund) for tf in ("1h", "4h")]).assign(market=name.split("_")[0], idea=idea)


def table(t):
    g = t.sort_values("time").groupby("idea").R; dip = lambda r: (r.cumsum().cummax().clip(lower=0) - r.cumsum()).max()
    return pd.DataFrame(dict(trades=g.size(), win=(g.apply(lambda r: (r > 0).mean()) * 100).round(), avg=g.mean().round(3), total=g.sum().round(1), dip=g.apply(dip).round(1))).reindex(IDEAS)


if __name__ == "__main__":
    M = [("PAXG_30m", 1.5, .005), ("EURUSD_1h", 1, 0), ("GBPUSD_1h", 1, 0), ("JPY_1h", 1, 0), ("AUDUSD_1h", 1.5, 0), ("PL_1h", 3, 0), ("HG_1h", 2, 0), ("CL_1h", 2.5, 0), ("SI_1h", 5, .01), ("GC_1h", 1.5, .005), ("XAUTUSD_30m", 1.5, .005)]
    with ProcessPoolExecutor(4) as p: T = pd.concat(p.map(job, [(sys.argv[1], *m, k) for m in M for k in IDEAS]))
    gold, other = T[T.market == "PAXG"], T[T.market.isin(["EURUSD", "GBPUSD", "JPY", "AUDUSD", "PL", "HG", "CL"])]
    first = table(gold[gold.time < CUT]); by = other.pivot_table(index="idea", columns="market", values="R", aggfunc="mean").reindex(IDEAS)
    first["other_markets_better"] = (by > by.loc["current"]).sum(axis=1); first["other_avg"] = other.groupby("idea").R.mean().round(3)
    first["pass"] = (first.avg > first.avg["current"]) & (first.other_markets_better >= 4)
    print("STAGE 1: gold before Aug 2024, and seven other markets\n", first.to_string())
    for n, t in (("gold, last 3 years (PAXG)", gold[gold.time >= START]), ("gold since Aug 2024 (unseen part)", gold[gold.time >= CUT]), ("COMEX gold", T[T.market == "GC"]), ("COMEX silver", T[T.market == "SI"]), ("Delta gold", T[T.market == "XAUTUSD"])): print("\nSTAGE 2:", n, "\n", table(t).to_string())
    T.to_csv("results/idea_tests.csv", index=False)
