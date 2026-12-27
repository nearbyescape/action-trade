"""Validation gate 2, done fairly: does the breakout add anything over entering at random in the same trend?
A random entry may use any allowed 30m (or 1h) moment when the higher-timeframe trends agree, as known at that moment.
It uses the stop size of the last real trade on that timeframe, the same 1:2 target and the same costs. Usage: entry_value.py DATA_DIR"""
import json, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import backtest as B, improve as I
from action_trade import strategy as st

T = lambda x: pd.Timestamp(x, tz="UTC")
CASES = [("Gold, last 3 years (PAXG)", "PAXG_30m", "2023-12-27", "2027-01-01", 1.5, .005), ("Gold, Oct 2020 to Dec 2023 (PAXG)", "PAXG_30m", "2020-10-01", "2023-12-27", 1.5, .005),
         ("COMEX gold since 2024", "GC_1h", "2024-01-01", "2027-01-01", 1.5, .005), ("COMEX silver since 2024", "SI_1h", "2024-01-01", "2027-01-01", 5, .01), ("Delta gold 2026", "XAUTUSD_30m", "2026-04-17", "2027-01-01", 1.5, .005)]


def case(a):
    name, file, lo, hi, cost, fund = a; root = sys.argv[1]; news, fomc, day = I.context(root); events = B.event_times(news, fomc); rng = np.random.default_rng(1)
    raw = B.load(f"{root}/{file}.json"); base = B.open_only(raw); o, h, l = (raw[k].values for k in ("open", "high", "low")); step = (raw.index[1] - raw.index[0]).total_seconds()
    blocked = B.excluded(raw.index + pd.Timedelta(seconds=step), int(step), news, fomc); out, pools, real = [], [], {1: [], 2: []}
    for tf in ("1h", "4h"):
        p = I.prepare(base, tf, news, fomc)
        for n in (1, 2):
            t = I.run(p, raw, blocked, cost, fund, stack=n); real[n].append(t[(t.time >= T(lo)) & (t.time < T(hi))].assign(tf=tf))
        t = B.trades(base, raw, tf, cost, news, fomc, flat_funding=fund); trend = [st.trend_at(base, k, raw.index) for k in st.HIGHER[tf]]
        side = np.where(np.all([x == trend[0] for x in trend], axis=0), trend[0], 0)
        ok = np.flatnonzero((side != 0) & ~np.any(list(B.exclusions(raw.index, B.RULE[tf][1], events).values()), axis=0) & (raw.index >= T(lo)) & (raw.index < T(hi)))
        ok = rng.choice(ok, min(len(ok), 6000), replace=False); last = t.entry_time.searchsorted(raw.index[ok], side="right") - 1; ok, last = ok[last >= 0], last[last >= 0]; risk = t.risk_pct.values[last] / 100; R = []
        for q, r in zip(ok, risk):
            s, e = side[q], o[q]; stop, target, n = e * (1 - s * r), e * (1 + 2 * s * r), 300
            while True:
                hs = (l[q:q + n] <= stop) if s > 0 else (h[q:q + n] >= stop); hit = hs | ((h[q:q + n] >= target) if s > 0 else (l[q:q + n] <= target))
                if hit.any() or q + n >= len(o): break
                n *= 6
            if hit.any(): k = int(hit.argmax()); R.append((-1 if hs[k] else 2) - (2 * cost + s * fund * 100 * k * step / 28800) / 1e4 / r)
        pools.append(np.array(R))
    one, two = (pd.concat(real[n]) for n in (1, 2)); counts = [len(x) for x in real[1]]
    sims = np.array([np.concatenate([rng.choice(P, c) for P, c in zip(pools, counts)]).mean() for _ in range(5000)]); extra = two.merge(one[["time", "tf"]], on=["time", "tf"], how="left", indicator=True).query("_merge == 'left_only'")
    row = lambda t: dict(trades=len(t), win=round((t.net_R > 0).mean() * 100), avg=round(t.net_R.mean(), 3), total=round(t.net_R.sum(), 1))
    return dict(case=name, **row(one), random_avg=round(sims.mean(), 3), random_high=round(np.percentile(sims, 97.5), 3), beats_random_pct=round((sims < one.net_R.mean()).mean() * 100, 1), **{f"two_{k}": v for k, v in row(two).items()}, **{f"extra_{k}": v for k, v in row(extra).items()})


if __name__ == "__main__":
    with ProcessPoolExecutor(4) as p: R = pd.DataFrame(p.map(case, CASES))
    R.to_csv("results/entry_value.csv", index=False); print(R.T.to_string(header=False))
