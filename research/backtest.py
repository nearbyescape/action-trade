"""Strict 1:2 backtest: every trade ends at its stop (-1R) or its target (+2R), then costs.

Signal: a candle closes beyond the last confirmed swing, in the higher-timeframe trend direction.
Entry:  first price after that candle closes. Exits are replayed on finer candles (1-minute on Delta).
"""
import datetime as dt, json, pathlib, sys
import numpy as np, pandas as pd

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from action_trade.strategy import HOLIDAYS, RULE, SWING, REWARD, event_times, exclusions, nth, open_only, resample, simulate, structure

COST = {"gold": 1.5, "silver": 5.0}  # bps per side: 1 bp fee plus spread and slippage


def load(path):
    d = pd.DataFrame(json.loads(pathlib.Path(path).read_text()))
    d.index = pd.to_datetime(d["time"], unit="s", utc=True)
    return d[["open", "high", "low", "close"]].astype(float).sort_index()


def morning_news(bea_dates):
    """08:30 New York releases. Jobs: first Friday (and the Thursday before if a holiday).
    CPI: exact past dates unavailable, so block 08:30 on every weekday from the 10th to the 15th."""
    out = set(bea_dates)
    for y in range(2020, 2028):
        for m in range(1, 13):
            f = nth(y, m, 4, 1)
            out |= {str(f)} | ({str(f - dt.timedelta(1))} if str(f) in HOLIDAYS else set())
            out |= {str(dt.date(y, m, k)) for k in range(10, 16)}
    return out


def excluded(close_utc, sec, news, fomc):
    return np.any(list(exclusions(close_utc, sec, event_times(news, fomc)).values()), axis=0)


def trades(base, path, tf, cost, news, fomc, funding=None, flat_funding=0.0, exclude=True):
    """Signals that were taken. Skipped ones are dropped here; the live app shows them."""
    t = simulate(base, path, tf, cost, event_times(news, fomc), funding, flat_funding, exclude)
    return t[~t["result"].isin(["skipped", "pending"])].reset_index(drop=True)


def summary(t):
    t = t[t["result"] != "open"] if len(t) else t
    if len(t) < 2: return dict(trades=len(t))
    r = t["net_R"]; eq = r.cumsum()
    streak = max((len(list(g)) for k, g in __import__("itertools").groupby(r < 0) if k), default=0)
    return dict(trades=len(t), wins=int((t.result == "win").sum()), win_pct=round((t.result == "win").mean() * 100, 1), avg_R=round(r.mean(), 3),
                total_R=round(r.sum(), 1), t=round(r.mean() / r.std() * len(r) ** .5, 2), max_dd_R=round((eq.cummax().clip(lower=0) - eq).max(), 1),
                lose_run=streak, long=f"{int((t.side > 0).sum())}/{r[t.side > 0].sum():+.1f}R", short=f"{int((t.side < 0).sum())}/{r[t.side < 0].sum():+.1f}R")


if __name__ == "__main__":
    job, data, dates, out = sys.argv[1:5]
    dates = json.loads(pathlib.Path(dates).read_text())
    news, fomc = morning_news(dates["bea"]), set(dates["fomc"])
    rows = []
    if job.startswith("delta:"):
        sym = job[6:]; metal = "silver" if sym.startswith("S") else "gold"
        base, path = load(f"{data}/{sym}_30m.json"), load(f"{data}/{sym}_1m.json")
        fund = load(f"{data}/FUNDING_{sym}_1h.json")["close"]
        for tf in RULE:
            for ex in (True, False):
                t = trades(open_only(base) if ex else base, path, tf, COST[metal], news, fomc, funding=fund, exclude=ex)
                rows.append(dict(data=f"Delta {sym}", tf=tf, exclusions=ex, **summary(t)))
                if ex and len(t): t.assign(symbol=sym, timeframe=tf).to_csv(f"{out}/trades_{sym}_{tf}.csv", index=False)
    else:
        name, file, metal, fr = job.split(":")
        base = load(f"{data}/{file}")
        for tf in RULE:
            if RULE[tf][1] < (base.index[1] - base.index[0]).total_seconds(): continue
            for ex in (True, False):
                t = trades(open_only(base) if ex else base, base, tf, COST[metal], news, fomc, flat_funding=float(fr), exclude=ex)
                rows.append(dict(data=name, tf=tf, exclusions=ex, **summary(t)))
                if ex and len(t): t.to_csv(f"{out}/long_{metal}_{tf}.csv", index=False)
    pd.DataFrame(rows).to_csv(f"{out}/summary_{job.split(':')[0 if not job.startswith('delta') else 1].replace(' ', '_')}.csv", index=False)
