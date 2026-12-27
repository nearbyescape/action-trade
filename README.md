# Action Trade

Price-action signals for gold and silver on Delta Exchange India, with a fixed 1:2 risk to reward. There is a web version and an Android app that needs no server. Both use the same rule and track every signal as a paper trade. It places no orders and needs no Delta key.

## Web version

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

## Android app

The phone does everything itself: it reads public prices from Delta, runs the rule, keeps the paper record and sends the alerts. There is no server and no account.

| Alert | When | How often it was right |
|---|---|---|
| Get ready | Gold only. The price is clearly past the trigger level and the candle is about to close (last 30 minutes on 1h, last 2 hours on 4h) | About 8 in 10 became a trade |
| Trade | The candle closed and the rule gives a trade. Shows entry, stop, target and size | This is the signal itself |

Not every trade gets a warning first: on Delta in 2026, 73% of 1h trades and 85% of 4h trades did. The study is in `research/ready.py`.

It keeps running when closed through a foreground service, exact alarms at each candle close, a restart after reboot, and a check every 15 minutes that brings it back. Android shows a small permanent note while it runs. After a restart it works before the phone is unlocked.

- **Time** comes from Delta's replies, so a wrong clock on the phone or computer does not move or stop a signal.
- **Gold does not depend on silver.** If silver prices fail, only silver goes on hold.
- **The record does not change afterwards.** A skipped signal stays skipped. A trade keeps the stop and target it was announced with until one is hit, even if Delta corrects a candle later.
- **Missed alerts are not hidden.** If a candle you were warned about gave a trade while the phone could not check, the app says so.

The web version follows the same rules, except the last one. Two things can still stop it: "Force stop" in Android settings, and phone makers' battery savers. The Settings screen lists what to allow.

Build it with JDK 17 or newer and the Android SDK (platform 35):

```
cd android
./gradlew :app:testDebugUnitTest :app:assembleDebug
```

`LiveTest` compares the phone with a running web version on live prices when `WEB_APP` is set to its address. `assembleTrial` makes the release code with one addition: it can read a replay of old prices, for emulator tests.

For a release, set `ACTION_TRADE_KEYSTORE` (path) and `ACTION_TRADE_KEY_PASSWORD`, then run `./gradlew :app:assembleRelease`. Updates install over the old app only if they are signed with the same key. Raise `versionCode` each time. Never commit the key.

The rule exists twice, in `strategy.py` and in Kotlin. `ParityTest` fails if they ever give different trades. After changing the rule, run `python android/tools/fixture.py android/app/src/test/resources/engine.json.gz` and then the Android tests.

## Yearly job

Release dates are in `action_trade/calendar.json` and run to the end of 2027. After that date both versions stop giving new signals until the file is updated, and the Android app has to be rebuilt. COMEX holidays are computed by rule in `strategy.py`; check them against the CME calendar each year, because the CME site could not be read automatically.

## Code

| File | Job |
|---|---|
| `action_trade/strategy.py` | The trading rule, used by both the backtests and the app |
| `action_trade/store.py` | Delta prices in SQLite |
| `action_trade/service.py` | Runs the rule, keeps the paper record, sends alerts |
| `action_trade/web/` | Dashboard, also used by the Android app |
| `android/` | Android app. `engine/` is the rule and record in Kotlin, `Wake.kt` keeps it running, `Notifier.kt` sends the alerts |
| `research/` | Backtests and results; the plan is in `docs/PLAN.md` |

Tests: `pip install pytest httpx`, then `python -m pytest`.
