"""Download PAXG/USDT 30m candles since Aug 2020 from Binance's public data API (long gold history)."""
import json, pathlib, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

URL = "https://data-api.binance.vision/api/v3/klines?symbol=PAXGUSDT&interval=30m&limit=1000&startTime={}&endTime={}"
STEP = 1800 * 1000 * 1000


def call(start):
    for attempt in range(5):
        try:
            with urllib.request.urlopen(URL.format(start, start + STEP - 1), timeout=30) as r:
                return json.load(r)
        except Exception as e:
            error = e
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(error)


if __name__ == "__main__":
    now = int(time.time() * 1000)
    with ThreadPoolExecutor(4) as pool:
        parts = list(pool.map(call, range(1598400000000, now, STEP)))
    rows = [dict(time=c[0] // 1000, open=float(c[1]), high=float(c[2]), low=float(c[3]), close=float(c[4]))
            for p in parts for c in p if c[6] < now]
    pathlib.Path(sys.argv[1]).write_text(json.dumps(rows))
    print(len(rows), "candles")
