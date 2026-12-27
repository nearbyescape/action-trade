"""Download Delta Exchange India candles and funding history (public API, no key)."""
import json, pathlib, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://api.india.delta.exchange/v2/history/candles"
SECONDS = {"1m": 60, "30m": 1800, "1h": 3600}
LISTED = {"XAUTUSD": 1776422700, "PAXGUSD": 1771507170, "SLVONUSD": 1772109205}


def call(symbol, resolution, start, end):
    url = API + "?" + urllib.parse.urlencode(dict(symbol=symbol, resolution=resolution, start=start, end=end))
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research"}), timeout=30) as r:
                return json.load(r)["result"] or []
        except Exception as e:
            error = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"{url}: {error}")


def fetch(symbol, resolution, out):
    step = SECONDS[resolution] * 1900
    starts = range(LISTED[symbol.split(":")[-1]] - 3600, int(time.time()), step)
    with ThreadPoolExecutor(4) as pool:
        parts = list(pool.map(lambda s: call(symbol, resolution, s, s + step), starts))
    # Delta pads requests that end in the future with invented flat candles, and
    # the newest candle is still forming. Keep closed candles only.
    cutoff = time.time() - SECONDS[resolution]
    rows = {c["time"]: c for p in parts for c in p if c["time"] <= cutoff}
    name = f"{symbol.replace(':', '_')}_{resolution}.json"
    pathlib.Path(out, name).write_text(json.dumps([rows[t] for t in sorted(rows)]))
    print(name, len(rows), flush=True)


if __name__ == "__main__":
    symbol, out = sys.argv[1], sys.argv[2]
    pathlib.Path(out).mkdir(parents=True, exist_ok=True)
    for s, r in ((symbol, "30m"), (f"FUNDING:{symbol}", "1h"), (symbol, "1m")):
        fetch(s, r, out)
