"""Hourly and daily candles from Yahoo Finance (COMEX futures and cross-check markets). Usage: fetch_yahoo.py OUT_DIR"""
import json, pathlib, sys, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor

HOURLY = ["GC=F", "SI=F", "PL=F", "HG=F", "CL=F", "EURUSD=X", "GBPUSD=X", "JPY=X", "AUDUSD=X"]


def get(job):
    symbol, interval, period = job
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(symbol)}?interval={interval}&{period}"
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30) as r:
                x = json.load(r)["chart"]["result"][0]
            break
        except Exception as e:
            print("retry", symbol, e); time.sleep(2 * (attempt + 1))
    q = x["indicators"]["quote"][0]
    rows = [dict(time=t, open=o, high=h, low=l, close=c) for t, o, h, l, c in
            zip(x["timestamp"], q["open"], q["high"], q["low"], q["close"]) if None not in (o, h, l, c)]
    rows = rows[:-1]  # newest candle may still be forming
    name = f"{symbol.split('=')[0]}_{interval}.json"
    pathlib.Path(sys.argv[1], name).write_text(json.dumps(rows))
    print(name, len(rows), time.strftime("%F", time.gmtime(rows[0]["time"])))


if __name__ == "__main__":
    pathlib.Path(sys.argv[1]).mkdir(parents=True, exist_ok=True)
    jobs = [(s, "1h", "range=730d") for s in HOURLY]
    jobs += [(s, "1d", f"period1=1420070400&period2={int(time.time())}") for s in ("GC=F", "SI=F")]
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(get, jobs))
