# Action Trade

Price-action signals for gold and silver on Delta Exchange India, with a fixed 1:2 risk to reward. The app tracks every signal as a paper trade. It places no orders and needs no Delta key.

## Run it

Python 3.12 or newer:

```
pip install -r requirements.txt
python -m action_trade
```

Open http://127.0.0.1:8000. The first start takes about a minute while price history downloads.

To keep it running on a server, copy `.env.example` to `.env`, set `APP_PASSWORD`, then run `docker compose up -d --build`. The user name is `admin`. The port is only open on the server itself, so put an HTTPS proxy such as Caddy in front of it before using it over the internet.

**The app must be running when a candle closes.** A signal first seen more than 10 minutes late is marked "Seen late" and is left out of the live record.

## Telegram alerts

Set `TELEGRAM_TOKEN` and `TELEGRAM_CHAT`. You get one message for each new signal, one when it hits its target or stop, and one if prices stop for 15 minutes. Use the button on the page to send a test message. Silver, 30m and 1d are marked as test signals and can be switched off.

## What is shown

| Part | Meaning |
|---|---|
| Market cards | Trend, open trades between stop and target, and the exact price that would trigger the next signal, or why none can come |
| Signal mode | Active, the default, takes up to two gold trades at a time on each timeframe, so four in all. Focused takes one: fewer signals and less R, but shallower losing runs |
| Signals | Open, closed and skipped, with the reason for each skip |
| 3 years | The same rule on three years of gold (PAXG) and silver (COMEX) prices, from `research/history.py` |
| Delta 2026 | The same rule on Delta history from before the app was first started |
| Live paper | Signals the app saw as they happened. This is the record to judge it by |

Main signals are gold on 1h and 4h. Everything else is there to be tested.

## Yearly job

Release dates are in `action_trade/calendar.json` and run to the end of 2027. After that date the app stops giving new signals until the file is updated. COMEX holidays are computed by rule in `strategy.py`; check them against the CME calendar each year, because the CME site could not be read automatically.

## Code

| File | Job |
|---|---|
| `action_trade/strategy.py` | The trading rule, used by both the backtests and the app |
| `action_trade/store.py` | Delta prices in SQLite |
| `action_trade/service.py` | Runs the rule, keeps the paper record, sends alerts |
| `action_trade/web/` | Dashboard |
| `research/` | Backtests and results; the plan is in `docs/PLAN.md` |

Tests: `pip install pytest httpx`, then `python -m pytest`.
