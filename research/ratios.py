"""The current rule with other targets: 1:1.5, 1:2 and 1:3. Entry, stop and costs do not change. Usage: ratios.py HISTORY_DIR DELTA_DIR
Focused is one trade per timeframe, Active up to two. Gold and silver on 1h + 4h."""
import json, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import backtest as B
from action_trade import strategy as st

day = lambda x: x and pd.Timestamp(x, tz="UTC"); START = "2023-12-27"; RATIOS = (1.5, 2.0, 3.0)
#        folder, signal candles, replay path, cost, flat funding, funding file
SETS = {"gold 2020-26": (1, "PAXG_30m", None, 1.5, .005, None), "gold 2020-26, double cost": (1, "PAXG_30m", None, 3.0, .005, None),
        "Delta gold 2026": (2, "XAUTUSD_30m", "XAUTUSD_1m", 1.5, .005, "FUNDING_XAUTUSD_1h"),
        "COMEX silver 2024-26": (1, "SI_1h", None, 5, .01, None), "Delta silver 2026": (2, "SLVONUSD_30m", "SLVONUSD_1m", 5, .01, "FUNDING_SLVONUSD_1h")}


def run(a):
    name, ratio, tf = a; folder, file, fine, cost, flat, fund = SETS[name]; root = sys.argv[folder]; st.REWARD = ratio
    dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text()); events = B.event_times(B.morning_news(dates["bea"]), set(dates["fomc"]))
    raw = B.load(f"{root}/{file}.json"); path = B.load(f"{root}/{fine}.json") if fine else raw; rates = B.load(f"{root}/{fund}.json")["close"] if fund else None
    t = B.simulate(B.open_only(raw), path, tf, cost, events, funding=rates, flat_funding=flat, second=True)
    return t[t.result.isin(["win", "loss", "open"])].assign(market=name, ratio=ratio, tf=tf)


def line(t):
    t = t[t.result != "open"].sort_values("exit_time"); r = t.net_R; run = worst = 0  # the running total moves when a trade closes
    for x in r: run = run + 1 if x < 0 else 0; worst = max(worst, run)
    eq = r.cumsum(); dip = (eq.cummax().clip(lower=0) - eq).max()
    return dict(trades=len(t), win=round((t.result == "win").mean() * 100, 1), avg_R=round(r.mean(), 3), total_R=round(r.sum(), 1), dip=round(dip, 1), R_per_dip=round(r.sum() / dip, 1),
                losing_run=worst, buys_R=round(r[t.side > 0].sum(), 1), sells_R=round(r[t.side < 0].sum(), 1), median_hours=round(t.hours.median(), 0))


PERIODS = {"gold 2020-26": {"3 years": (START, None), "Oct 2020 - Dec 2023": ("2020-10-01", START), "year 1": (START, "2024-12-27"), "year 2": ("2024-12-27", "2025-12-27"), "year 3": ("2025-12-27", None)},
           "gold 2020-26, double cost": {"3 years": (START, None)}}


def pick(T, name, ratio, mode, a=None, b=None):
    t = T[(T.market == name) & (T.ratio == ratio)]; t = t if mode == "Active" else t[~t.extra.astype(bool)]
    if a: t = t[t.entry_time >= day(a)]
    return t[t.entry_time < day(b)] if b else t


def random_entries(a):
    """Entering at random in the same trend, as entry_value.py does: side and stop size are only what was known at that moment. Returns R by timeframe."""
    file, ratio, tf, t, lo, hi = a; rng = np.random.default_rng(1); raw = B.load(f"{sys.argv[1]}/{file}.json"); base = B.open_only(raw); o, h, l = (raw[k].values for k in ("open", "high", "low"))
    dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text()); events = B.event_times(B.morning_news(dates["bea"]), set(dates["fomc"])); t = t[t.tf == tf].sort_values("entry_time")
    trend = [st.trend_at(base, k, raw.index) for k in st.HIGHER[tf]]; side = np.where(np.all([x == trend[0] for x in trend], axis=0), trend[0], 0); R = []
    ok = np.flatnonzero((side != 0) & ~np.any(list(B.exclusions(raw.index, B.RULE[tf][1], events).values()), axis=0) & (raw.index >= day(lo)) & (raw.index < day(hi)))
    ok = rng.choice(ok, min(len(ok), 6000), replace=False); last = t.entry_time.searchsorted(raw.index[ok], side="right") - 1; ok, last = ok[last >= 0], last[last >= 0]
    for q, risk in zip(ok, t.risk_pct.values[last] / 100):
        s, e, n = side[q], o[q], 300; stop, target = e * (1 - s * risk), e * (1 + ratio * s * risk)
        while True:
            hs = (l[q:q + n] <= stop) if s > 0 else (h[q:q + n] >= stop); hit = hs | ((h[q:q + n] >= target) if s > 0 else (l[q:q + n] <= target))
            if hit.any() or q + n >= len(o): break
            n *= 6
        if hit.any(): k = int(hit.argmax()); R.append((-1 if hs[k] else ratio) - (3 + s * .5 * k / 16) / 1e4 / risk)
    return np.array(R)


if __name__ == "__main__":
    jobs = [(n, r, tf) for n in SETS for r in RATIOS for tf in ("4h", "1h")]; rows = []; modes = ("Focused", "Active"); gold = "gold 2020-26"
    with ProcessPoolExecutor(4) as pool:
        T = pd.concat(pool.map(run, jobs))
        for name in SETS:
            for period, span in PERIODS.get(name, {"all": (None, None)}).items():
                rows += [dict(market=name, period=period, mode=m, target=f"1:{r:g}", **line(pick(T, name, r, m, *span)), still_open=int((pick(T, name, r, m, *span).result == "open").sum())) for m in modes for r in RATIOS]
        pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200)
        R = pd.DataFrame(rows); R.to_csv("results/ratios.csv", index=False); print(R[R.period.isin(["Oct 2020 - Dec 2023", "3 years", "all"])].to_string(index=False))
        print("\nAgainst random entries in the same trend, gold, Focused"); tests = [(p, r) for p in ("3 years", "Oct 2020 - Dec 2023") for r in RATIOS]
        full = {r: pick(T, gold, r, "Focused") for r in RATIOS}; ends = lambda p: (PERIODS[gold][p][0], PERIODS[gold][p][1] or "2027-01-01")
        got = list(pool.map(random_entries, [("PAXG_30m", r, tf, full[r], *ends(p)) for p, r in tests for tf in ("1h", "4h")])); rng = np.random.default_rng(1)
        for k, (p, r) in enumerate(tests):
            t = pick(T, gold, r, "Focused", *PERIODS[gold][p]); t = t[t.result != "open"]; counts = [(t.tf == tf).sum() for tf in ("1h", "4h")]; mine = t.net_R.mean()
            m = np.array([np.concatenate([rng.choice(P, c) for P, c in zip(got[2 * k:2 * k + 2], counts)]).mean() for _ in range(5000)])
            print(f"{p:20} 1:{r:g}  rule {mine:+.2f}R  random {m.mean():+.2f}R  the entry adds {mine - m.mean():+.2f}R  better than {(m < mine).mean():.0%} of runs")
    print("\nIs the difference from 1:2 real? Months drawn again at random, 10,000 times"); rng = np.random.default_rng(1)
    for name, span in ((gold, (START, None)), (gold, ("2020-10-01", None)), ("Delta gold 2026", (None, None))):
        for m in modes:
            q = pd.DataFrame({r: (lambda t: t.groupby(t.entry_time.dt.strftime("%Y-%m")).net_R.sum())(pick(T, name, r, m, *span)) for r in RATIOS}).fillna(0)
            for r in (1.5, 3.0):
                d = (q[r] - q[2.0]).values; x = d[rng.integers(0, len(d), (10000, len(d)))].sum(1); print(f"{name} from {span[0] or 'start'} {m}: 1:{r:g} minus 1:2 = {d.sum():+.1f}R, likely range {np.percentile(x, 5):+.0f} to {np.percentile(x, 95):+.0f}R, ahead in {(x > 0).mean():.0%}")
