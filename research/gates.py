"""The plan's validation gates 1 to 4 for gold 1h + 4h over the last three years. Usage: gates.py DATA_DIR"""
import json, math, pathlib, sys
from concurrent.futures import ProcessPoolExecutor
from statistics import NormalDist
import numpy as np, pandas as pd
import backtest as B
from action_trade import strategy as st

START = pd.Timestamp("2023-12-27", tz="UTC"); ROOT = sys.argv[1] if len(sys.argv) > 1 else "."
def setup():
    dates = json.loads(pathlib.Path(__file__).with_name("news_dates.json").read_text()); news, fomc = B.morning_news(dates["bea"]), set(dates["fomc"])
    raw = B.load(f"{ROOT}/PAXG_30m.json"); return raw, B.open_only(raw), news, fomc


def rule(a):
    swing, reward, cost = a; raw, base, news, fomc = setup(); st.SWING, st.REWARD = swing, reward
    t = pd.concat([B.trades(base, raw, tf, cost, news, fomc, flat_funding=.005).assign(tf=tf) for tf in ("1h", "4h")])
    return a, t[(t.entry_time >= START) & (t.result != "open")].sort_values("entry_time")


def randoms(a):
    """Same trades, same side and stop size, but entered at a random allowed moment within 15 days."""
    seed, runs = a; raw, base, news, fomc = setup(); rng = np.random.default_rng(seed); t = rule((3, 2.0, 1.5))[1]; o, h, l = (raw[k].values for k in ("open", "high", "low")); means = []
    ok = {tf: np.flatnonzero(~B.excluded(raw.index, B.RULE[tf][1], news, fomc)) for tf in ("1h", "4h")}; at = raw.index.searchsorted(t.entry_time)
    for _ in range(runs):
        R = []
        for p, s, risk, tf in zip(at, t.side, t.risk_pct / 100, t.tf):
            x = ok[tf]; i, j = x.searchsorted([p - 720, p + 720]); a = x[rng.integers(i, j)]; e = o[a]; stop, target = e * (1 - s * risk), e * (1 + 2 * s * risk)
            n = 500
            while True:
                hs = (l[a:a + n] <= stop) if s > 0 else (h[a:a + n] >= stop); hit = hs | ((h[a:a + n] >= target) if s > 0 else (l[a:a + n] <= target))
                if hit.any() or a + n >= len(o): break
                n *= 6
            if not hit.any(): continue
            k = int(hit.argmax()); R.append((-1 if hs[k] else 2) - (3 + s * .5 * k / 16) / 1e4 / risk)
        means.append(np.mean(R))
    return means


def deflated(r, sharpes, n):
    """Chance that the true Sharpe is above what the best of n lucky tries would show (Bailey and Lopez de Prado)."""
    N, g = NormalDist(), .5772156649; sr = r.mean() / r.std(); z = (r - r.mean()) / r.std(); sd = np.std(sharpes, ddof=1)
    best = sd * ((1 - g) * N.inv_cdf(1 - 1 / n) + g * N.inv_cdf(1 - 1 / (n * math.e)))
    return sr, best, N.cdf((sr - best) * math.sqrt(len(r) - 1) / math.sqrt(1 - (z ** 3).mean() * sr + ((z ** 4).mean() - 1) / 4 * sr ** 2))


def trial(a):
    import improve as I
    name, kw = a; news, fomc, day = I.context(ROOT); raw = B.load(f"{ROOT}/PAXG_30m.json"); base = B.open_only(raw); blocked = B.excluded(raw.index + pd.Timedelta(seconds=1800), 1800, news, fomc)
    t = pd.concat([I.run(I.prepare(base, tf, news, fomc, day["SI"]), raw, blocked, 1.5, .005, **kw) for tf in ("1h", "4h")]); t = t[t.time >= START]; return name, len(t), t.net_R.mean(), t.net_R.mean() / t.net_R.std()


if __name__ == "__main__":
    import improve as I
    grid = [(3, 2.0, 1.5), (3, 2.0, 3.0)] + [(k, 2.0, 1.5) for k in (2, 4, 5)] + [(3, r, 1.5) for r in (1.5, 2.5, 3.0)]
    with ProcessPoolExecutor(4) as p:
        near, rand, tries = p.map(rule, grid), p.map(randoms, [(s, 40) for s in range(8)]), p.map(trial, I.VARIANTS.items())
        rows = [dict(swing=a[0], target=a[1], cost_bps=a[2], trades=len(t), win=round((t.net_R > 0).mean() * 100), avg=round(t.net_R.mean(), 3), total=round(t.net_R.sum(), 1), dip=round((t.net_R.cumsum().cummax().clip(lower=0) - t.net_R.cumsum()).max(), 1)) for a, t in near]
        rand = np.concatenate(list(rand)); tries = pd.DataFrame(tries, columns=["variant", "trades", "avg", "sharpe"])
    G = pd.DataFrame(rows); print("GATES 1 and 3: double cost, nearby settings\n", G.to_string(index=False)); G.to_csv("results/gates.csv", index=False)
    r = rule((3, 2.0, 1.5))[1].net_R.values
    print(f"\nGATE 2: rule {r.mean():+.3f}R, random entries {rand.mean():+.3f}R (middle 95%: {np.percentile(rand, 2.5):+.3f} to {np.percentile(rand, 97.5):+.3f}); random did as well in {(rand >= r.mean()).mean() * 100:.1f}% of {len(rand)} runs")
    for n in (20, 50): sr, best, p = deflated(r, tries.sharpe, n); print(f"GATE 4 with {n} tries: Sharpe per trade {sr:.3f}, luck alone could show {best:.3f}, confidence {p * 100:.0f}%")
