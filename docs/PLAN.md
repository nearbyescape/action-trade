# Gold and silver price-action signals: research and build plan

Research date: 27 December 2026. Data: Delta Exchange India public API, Binance PAXG (2020–26), COMEX futures via Yahoo Finance.

## 1. What the research says

1. **Only one setup is worth building first:** a gold break of structure on 1h and 4h, in the direction of the higher-timeframe trend, using open-market candles only. At a strict 1:2 it won 46% of 215 trades over the last three years and averaged +0.34R per trade after costs. That is promising, not proven.
2. **Silver has no tradable setup yet.** Nothing tested was reliably profitable. Launch silver with charts and levels, and switch signals on only if a rule passes the gates in section 6.
3. **30m should not produce standalone signals.** All five setups lost money on 30m over six years.
4. **Weekends and holidays must be removed from the candles, not just from entries.** This was the one improvement that held up on unseen data.
5. **Excluding news did not improve results.** Keep it as protection against slippage, not as an accuracy booster.

"R" is the amount risked on a trade: a trade risking $100 that makes $18 is +0.18R.

## 2. Instruments on Delta Exchange India

| Contract | Tracks | Listed | Fee per side | Max leverage | Use |
|---|---|---|---|---|---|
| XAUTUSD | Tether Gold, about 1 oz | 17 Apr 2026 | 0.01% | 100x | **Primary gold**, highest turnover |
| PAXGUSD | PAX Gold, about 1 oz | 19 Feb 2026 | 0.01% | 100x | Cross-check for gold |
| SLVONUSD | Tokenised iShares Silver Trust share | 26 Feb 2026 | 0.01% | 50x | **Primary silver**, longest history |
| SILVERUSD | 1 oz silver, derived from SLVON | 9 Dec 2026 | 0.01% | 50x | Display price; too new to test |

- Hourly returns correlate about 0.98 with COMEX futures, so longer gold and silver history is a fair stand-in for testing.
- Delta's own history is under a year. That is too short to validate 4h or 1d rules by itself.
- Silver is thin. Median weekday turnover is about $0.24M an hour on SLVONUSD against $15.2M on XAUTUSD. One order-book snapshot, taken on a holiday weekend, showed a silver spread near 5 bps against under 0.3 bps for gold.

## 3. Do the exclusions work?

**Weekends**

| | Weekday | Weekend |
|---|---|---|
| XAUTUSD median hourly range | 33.7 bps | 6.2 bps |
| XAUTUSD median hourly turnover | $15.2M | $0.75M |
| SLVONUSD median hourly range | 72.0 bps | 17.5 bps |
| SLVONUSD median hourly turnover | $240k | $23k |

**Average result by window** (all five setups, 30m and 1h, PAXG history plus three Delta contracts)

| Window | Trades | Average | Win rate |
|---|---|---|---|
| Normal hours | 19,151 | -0.18R | 34% |
| Weekend, holiday or daily break | 10,045 | -0.50R | 29% |
| News window | 489 | -0.04R | 40% |

- The weekend gap has the same direction in all four markets. Much of it is cost: ranges shrink, but fees and spread do not.
- News bars are violent. The 14:00 ET bar on Fed days had a median range of about 115 bps on XAUTUSD, against a normal 20 bps. Real slippage there will be worse than the backtest assumes.
- The news test covers Fed decisions, the jobs report (approximated as the first Friday) and, from 2025, GDP and PCE. **CPI is not included**, because its historical dates could not be downloaded. The later 1:2 test in section 4 blocks the usual CPI days instead.

**Rules for version 1**

| Block | Window (New York) | Window (IST) |
|---|---|---|
| Weekend | Fri 15:00 to Sun 19:00 | Sat 00:30 to Mon 04:30 (one hour later in US winter) |
| Daily break | 17:00 to 18:00 | 02:30 to 03:30 (one hour later in US winter) |
| Holidays | COMEX closures and early closes | Indian holidays do not matter; COMEX and London drive the price |
| News | Drop a signal if a Fed, CPI, jobs, PCE or GDP release falls between 1 h before its candle and one full candle (at least 2 h) after it | Same |

A signal is also dropped if its own candle overlaps a closed market. Blocked signals are still recorded, marked "suppressed". That shows whether each filter earns its place.

## 4. Price-action results

First-round test of all five setups. Rules were fixed before testing: entry at the next bar's open, stop checked before target, target 2R, exit after 40 bars. Costs were 1.5 bps per side for gold and 5 bps for silver, plus funding on longs.

| Setup | Result |
|---|---|
| Break of structure | Best setup on gold, but only with the higher-timeframe trend |
| Break and retest | Positive on 4h gold futures, flat on six-year PAXG |
| Inside-bar breakout | Mixed, small samples |
| Liquidity sweep reversal | Lost in all 16 market and timeframe combinations |
| Rejection candle at a level | Mostly negative, small samples |

**Current rule: break of structure, strict 1:2, open-market candles**

Every trade ends at its stop (-1R) or its target (+2R), before costs. Weekends, holidays and news are excluded, and swings and trend are built only from open-market candles.

Main test window: the last three years (27 Dec 2023 to 27 Dec 2026). Gold is PAXG, which trades 24/7 like Delta. Silver is COMEX futures, available only from August 2024.

| Market | Timeframe | Trades | Per month | Win rate | Average | Total | Worst dip |
|---|---|---|---|---|---|---|---|
| Gold, old rule | 1h + 4h | 256 | 7.1 | 41% | +0.19R | +47.5R | 11.5R |
| **Gold, new rule** | **1h + 4h** | **215** | **6.0** | **46%** | **+0.34R** | **+72.3R** | **10.2R** |
| | 4h | 62 | 1.7 | 52% | +0.51R | +31.6R | 4.1R |
| | 1h | 153 | 4.2 | 44% | +0.27R | +40.8R | 7.7R |
| | 30m | 296 | 8.2 | 39% | +0.09R | +26.7R | 20.1R |
| | 1d | 12 | 0.3 | 50% | +0.41R | +4.9R | 4.1R |
| Silver, new rule | 1h + 4h | 169 | 5.9 | 37% | +0.04R | +7.3R | 18.7R |

On Delta's own 1-minute prices since launch (1h + 4h):

| Contract | Old rule | New rule |
|---|---|---|
| XAUTUSD | 53 trades, 47% wins, +21.1R | 46 trades, 46% wins, +16.7R |
| SLVONUSD | 73 trades, 33% wins, -4.7R | 55 trades, 42% wins, +12.2R |

**This year only (2026, new rule, 1h + 4h).** Gold fell about 17% this year, so most trades were sells.

| Market | Period | Trades | Win rate | Total | Worst dip |
|---|---|---|---|---|---|
| Delta gold (XAUTUSD) | Since 17 Apr listing | 46 | 46% | +16.7R | 4.1R |
| Delta silver (SLVONUSD) | Since 26 Feb listing | 55 | 42% | +12.2R | 9.7R |
| Gold (PAXG) | Full year | 66 | 44% | +19.6R | 8.2R |
| Silver (COMEX) | Full year | 66 | 38% | +6.3R | 11.8R |

All timeframes and every trade: `research/results/2026_summary.csv` and `research/results/2026_trades.csv`. Reproduce with `research/this_year.py`.

**Improvements that were tried and rejected.** Twenty filters were tested on gold before August 2024 and on seven other markets. The best combination (first two breaks of a move, London and New York hours, weekly trend) lifted that gold data from 0.00R to +0.28R per trade, then failed on unseen data: gold did not improve and silver got much worse. It is not used. Details: `research/results/improvement_tests.csv`.

**Indicators that were tested and rejected.** Twelve filters and eight extra entries were tested at textbook settings, chosen on gold before August 2024 plus seven other markets, then judged on later data.

- Filters: EMA 200, EMA 50/200, ADX (20 and 25), RSI (two ways), MACD, Supertrend, Bollinger squeeze, volume, weekly VWAP, dollar index. Only the squeeze and ADX above 25 passed the first stage. Neither beat the current rule on unseen gold or silver.
- Extra entries: EMA 20 and EMA 50 pullbacks, RSI pullback, MACD cross, Supertrend flip, Bollinger reclaim, Donchian breakout, VWAP reclaim. None passed the first stage.
- **Do not add Bollinger reclaim.** It looks excellent on PAXG over three years (+106R when combined) but lost 12.5R by itself on COMEX gold since August 2024, and lost heavily on the other markets.

Details: `research/results/indicator_tests.csv`.

**More trades: allowing two open trades per timeframe.** The rule normally ignores new signals while a trade is open. Allowing a second one, on gold over three years:

| Open at once | Trades | Per month | Win rate | Total | Worst dip |
|---|---|---|---|---|---|
| 1 (default) | 215 | 6.0 | 46% | +72.3R | 10.2R |
| 2 | 308 | 8.6 | 46% | +103.0R | 16.3R |
| 3 | 341 | 9.5 | 46% | +110.2R | 17.4R |

This is more risk, not a better edge: profit per unit of worst dip falls from 7.1 to 6.3. From October 2020 to December 2023 it lost 11.7R while the single-trade rule made 1.5R, and it hurt COMEX silver. The app offers both for gold: **Focused** (1) and **Active** (2). Active is the default, chosen by the owner on 27 December 2026. It can have four gold trades open at once (two on 1h, two on 4h), which happened 3% of the time over three years. A limit of two in total would give 239 trades, +80.0R and a 13.2R dip (`research/total_limit.py`).

**Other targets: 1:1.5 and 1:3.** Same entries, stops and costs; only the target moves (`research/ratios.py`, `research/results/ratios.csv`). Active mode, gold, 1h + 4h. The dip is counted as trades close, so 1:2 shows 17.4R here and 16.3R above.

| Target | Trades, 3 years | Win rate | Total | Worst dip | Longest losing run | Oct 2020 – Dec 2023 | Delta gold 2026 |
|---|---|---|---|---|---|---|---|
| 1:1.5 | 328 | 49% | +57.6R | 17.4R | 12 | +8.7R | +10.0R |
| **1:2 (kept)** | 308 | 46% | +103.0R | 17.4R | 12 | −11.7R | +27.6R |
| 1:3 | 281 | 37% | +122.1R | 22.4R | 17 | −30.8R | +26.3R |

1:1.5 gives up almost half the profit for 3 points more wins. The lead of 1:3 over 1:2 in the last three years is within luck (likely range −20R to +57R) and disappears when the older years are included. In Focused mode 1:2 also adds the most over random entries in the same trend: +0.14R a trade, against +0.12R for 1:3 and nothing for 1:1.5.

**One trade every day: tested and rejected.** "Forced daily" enters at 08:00 UTC in the 1d trend, with the stop beyond the last 24 hours and a 1:2 target.

| Version | Trades per month | Days with a trade | Win rate | Average | Total | Worst dip |
|---|---|---|---|---|---|---|
| Gold 1h + 4h, 3 years (core) | 6.0 | 26% | 46% | +0.34R | +72.3R | 10.2R |
| Gold 30m + 1h + 4h, 3 years | 14.4 | 43% | 42% | +0.19R | +99.0R | 29.5R |
| Gold forced daily, 3 years | 20.9 | 100% | 39% | +0.11R | +82.6R | 25.6R |
| Gold + silver, 30m + 1h + 4h, Delta May–Dec 2026 | 28.5 | 56% | 42% | +0.22R | +48.5R | 15.8R |
| Gold forced daily, Delta May–Dec 2026 | 18.9 | 90% | 34% | -0.01R | -1.1R | 22.0R |

The forced daily trade also lost 37.6R on gold from October 2020 to August 2024, with a 65.6R dip, and 28.6R on COMEX silver. The app gives a daily briefing instead, and the wider gold and silver version runs on paper only.

**Four more price-action ideas (27 December 2026).** Written down before testing, with the same pass mark: better than the current rule on gold before August 2024 and on most of seven other markets.

| Idea | Passed first stage | Gold, 3 years | Verdict |
|---|---|---|---|
| Current rule | | 215 trades, 46%, +72.3R | |
| Skip if a daily swing blocks the target | No | 130 trades, 50%, +58.1R | Rejected |
| Wait for a second close beyond the level | Yes | 156 trades, 50%, +70.4R | Rejected: worse on COMEX gold, COMEX silver and Delta gold |
| Enter again after a stop-out | No | 225 trades, 47%, +82.8R | Rejected |
| Pause after two losses | No | 180 trades, 44%, +49.3R | Rejected |

Details: `research/ideas.py` and `research/results/idea_tests.csv`.

Why this is not proof:

- Many ideas were tried, so some of the improvement may be luck.
- Gold rose strongly over these three years. Buys made +81.4R and sells lost 9.1R.
- Before 2022 the rule lost money: -9.1R in late 2020 and -12.9R in 2021.
- On Delta gold itself the new rule did slightly worse than the old one, on a small sample.
- 30m gained 0.09R per trade with a 20R dip, and lost money before August 2024. It stays chart-only.
- Exclusions stop new entries only. Open trades still run through weekends and news.

Full Delta trade list: `research/results/delta_trades_1to2.csv`. To reproduce, run the `fetch_*.py` scripts, then `three_years.py`, `backtest.py`, `indicators.py`, `stack.py` and `daily.py`, all in `research/`.

Published research points the same way. Park and Irwin found technical rules generally unprofitable in US futures after correcting for data snooping. An intraday study found profitable rules for gold but not for silver.

**What "accuracy" means here.** With a 2R target, break-even is a 33% win rate before costs. The target is average R after costs, not a high win rate. Do not advertise 80–90% accuracy.

## 5. Strategy specification, version 1

| Timeframe | Role |
|---|---|
| 1d | Trend direction only |
| 4h | Gold signals |
| 1h | Gold signals, only when 4h and 1d trends agree |
| 30m | Chart and levels only |

1. A swing high or low is a bar whose extreme is the highest or lowest of the 3 bars either side. It counts only once those 3 bars have closed, so signals never repaint.
2. The trend is up after a close above the last swing high, and down after a close below the last swing low.
3. Signal: a 4h close beyond the last swing in the direction of the 1d trend, or a 1h close beyond the last swing in the direction of both the 4h and 1d trends.
4. Stop at the opposite swing. Skip the trade if the stop is more than 4 times the average bar range.
5. Target is always 2R (1:2). A trade ends only at its stop or its target.

Expect about 2 gold signals a month on 4h and 4 on 1h. More signals would mean weaker ones.

**Candles.** Build all candles from Delta's 30m data after removing weekends, the daily break and COMEX holidays. Delta's ready-made 1h, 4h and 1d candles include weekend prices, so they must not be used for signals.

## 6. Validation gates

A rule goes live only if it passes all of these:

1. Positive average R after costs in walk-forward testing, and at double the assumed cost.
2. Beats random entries with the same direction and stop size.
3. Still positive when swing size and target are changed slightly.
4. Survives a multiple-testing correction (Deflated Sharpe Ratio).
5. Paper trading for at least 3 months or 30 signals, whichever is later, with fills close to the backtest.

**Results for gold 1h + 4h, last three years** (`research/gates.py`, `research/entry_value.py`)

| Gate | Result | Passed |
|---|---|---|
| 1. Double cost | +65.2R instead of +72.3R. The walk-forward half has not been run separately | Partly |
| 2. Beats random entries | +0.34R a trade against +0.21R for random entries in the same trend with the same stop size. Better than 91% of random runs; 95% is the usual bar | No |
| 3. Nearby settings | Swings of 2, 4 and 5 bars and targets of 1.5R, 2.5R and 3R all stay positive (+34.6R to +87.6R) | Yes |
| 4. Many ideas tried | 83% confidence if 20 ideas are counted, 68% for 50; 95% is the usual bar | No |
| 5. Paper trading | Starts when the app runs all the time | Not yet |

So most of the profit comes from trading with the trend, and the breakout adds a smaller part that is likely but not proven. On Delta gold alone (46 trades) the breakout did not beat random entries in the trend. This is why the app stays on paper.

At about 6 gold signals a month across 1h and 4h, gate 5 takes about 5 months. It checks that execution matches; it cannot prove an edge alone. Until then the app labels signals "paper".

## 7. System design

| Part | Choice | Reason |
|---|---|---|
| Signal engine | Python worker | The same code runs backtest and live, so results match |
| API | FastAPI | Simple, shares code with the engine |
| Database | SQLite | Volume is tiny and one person uses it; one file is easy to back up. Move to PostgreSQL if it becomes a multi-user service |
| Web app | Plain HTML and JavaScript with TradingView Lightweight Charts, served by the engine | One program to run. Move to Next.js if accounts or public pages are needed |
| Alerts | Telegram for the web version, the Android app for the phone | The app needs no server or account |

**Data**

- Candles: `GET https://api.india.delta.exchange/v2/history/candles`, no key needed, up to 2,000 per call. The limit is 20,000 units per 5 minutes; we need a tiny fraction.
- Live chart prices: `wss://public-socket.india.delta.exchange`. The documented candle message has no "closed" flag, so signals use the REST candle fetched after each bar ends.
- Never request candles past the current time. Delta fills the future with invented flat candles.
- No trading keys in version 1. The app sends signals and never places orders.

**Calendars**

| Need | Source | Status when checked |
|---|---|---|
| Fed meetings | federalreserve.gov | Works; 2027 dates published |
| GDP, PCE | BEA calendar file | Works; dates to Dec 2027 |
| CPI, jobs report | [White House OMB schedule](https://www.whitehouse.gov/wp-content/uploads/2026/10/FY2027-PFEI.pdf), checked against the FRED API | Works; 2027 dates published. Past dates are missing, so tests block 08:30 New York on the 10th to 15th of each month |
| COMEX holidays | CME calendar, entered by hand | CME blocks automated downloads; hours are finalised about 2 weeks ahead |

If a calendar is missing or stale, the engine holds signals and shows why.

**Screens**

1. Dashboard: a daily briefing (trend, the exact price that would trigger a signal, or why there is no trade today), plus gold and silver cards with trend, market status (open, weekend, holiday, news block) and countdown to the next event.
2. Chart: 30m, 1h, 4h and 1d with swings, breaks, entry, stop and target.
3. Signals: live, closed and suppressed, each with its reason.
4. Performance: every signal including losers, average R, drawdown and results by month.
5. Settings: alerts, risk per trade, position-size calculator. All times in IST.

## 8. Build phases

| Phase | Delivers | Done when |
|---|---|---|
| 1. Data | Candle store, calendars, New York sessions | No gaps; holidays and news dates verified |
| 2. Validation | Tested backtester, gates 1–4 run | Each rule marked pass or fail |
| 3. Engine | Live signals, suppressed log, paper results | Live matches backtest on the same bars |
| 4. Web app | The five screens | Works on mobile and desktop |
| 5. Alerts | Telegram, health monitoring | Alert within a minute of bar close; alarm if data stops |

Validation comes before the interface on purpose. If the lead rule fails, we learn that before spending on design.

### Status, 27 December 2026

A first version of phases 1, 3, 4 and 5 is built, as one page instead of five screens. See the README for how to run it.

- **Same rule everywhere.** Backtests and the app share `action_trade/strategy.py`. After the move, all 503 trades of the 2026 backtest were unchanged.
- **Live matches backtest.** Replaying Delta gold as if live, all 71 signals on 1h and 4h (47 main, 24 second trades) appeared when their candle closed, none earlier, with the same entry, stop and target. At 24 other random moments, 0 of 4,973 listed signals differed.
- **News dates.** 2027 uses the official Fed, BEA, CPI and jobs dates.
- **Still to do.** Collect the live paper record on an always-on server; check COMEX holidays against CME by hand; send a real Telegram alert (tested only with a stand-in).

### Android app, 27 December 2026

The phone runs everything itself, with no server. It reads the same public Delta prices.

**The "Get ready" alert.** The rule was chosen on 2024 and 2025 gold (PAXG, 5-minute prices) and then checked on 2026 and on Delta gold (`research/ready.py`). Price being near the level is not enough: it led to a trade less than half the time. Price already past the level, late in the candle, is.

| | Alert when | Became a trade, 2024–25 | 2026 | Delta gold 2026 | Delta trades that got a warning | Usual notice |
|---|---|---|---|---|---|---|
| 1h | At least 0.25 ATR past the level, 30 minutes or less left | 76% | 83% | 78% | 73% | 22 to 25 minutes |
| 4h | At least 0.20 ATR past the level, 2 hours or less left | 83% | 78% | 89% | 85% | About 1.5 hours |

"Became a trade" says nothing about winning. The trade itself still wins about 46% of the time at 1:2.

**Checks**

- The rule in Kotlin gives the same signals as Python on random prices and on all Delta gold and silver history: entry, stop, target, result and reason for each skip.
- On live Delta prices the phone engine and the web version list the same 671 signals. The latest 13 days, more than 50 signals, are identical in every number. For older signals the phone uses half-hour prices, so an entry can differ by a tick or two, and 4 silver results differ. Gold results are all the same.
- On Android 11 and Android 15 emulators, with the app swiped away and the phone forced into deep sleep, a replay of 16 December gave the "Get ready" alert within 10 seconds of 08:40 UTC and the trade alert within 15 seconds of the 09:00 close. The app came back by itself after being killed and, on Android 11, after a restart of the phone.
- **Review for version 1.0.1.** Each problem below was first reproduced as a failing test, then fixed: a silver failure stopped gold alerts; a fast phone clock stored invented future prices; a late one-minute candle lost a trade; a skipped signal could later appear as a trade; an announced trade could vanish after Delta corrected a candle; and an ended news calendar woke the phone every minute.
- **Version 1.0.1 on Android 11.** With the phone clock 3.5 hours wrong, both alerts came within about 15 seconds of the moment, in deep sleep. The app came back 5 seconds after being killed and started during a restart before the phone had finished unlocking. Installing it over 1.0 kept the record.
- **Not checked:** 1.0.1 on Android 15, a restart with a PIN set (the emulator cannot set one), and a real phone over several days. Phone makers' battery savers cannot be tested on an emulator.

## 9. Open points

- **Legal.** Reports on SEBI orders say trading signals count as investment advice. Whether that covers crypto-token contracts is unsettled. Get a lawyer's opinion before sharing signals publicly or charging. Private use is the simpler start.
- **Data rights.** Delta's terms on showing its data to other users have not been checked.
- **Token risk.** Prices follow tokens and the USDT rate, not bullion directly, so they can drift from spot.

## Sources

- [Delta Exchange API docs](https://docs.delta.exchange/) and live product, candle and order-book endpoints
- [Fed meeting calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) · [CME holiday calendar](https://www.cmegroup.com/trading-hours.html) · [FRED release dates API](https://fred.stlouisfed.org/docs/api/fred/release_dates.html)
- [Elder, Miao and Ramchander: macro news and metal futures](https://ideas.repec.org/a/eee/jbfina/v36y2012i1p51-65.html)
- [Park and Irwin: technical trading in US futures](https://ageconsearch.umn.edu/record/19039/files/cp05pa01.pdf)
- [Intraday technical trading in gold and silver](https://c.mql5.com/forextsd/forum/174/does_technical_analysis_beat_the_market__evidence_from_high_frequency_trading_in_gold_and_silver.pdf)
- [Bailey and López de Prado: Deflated Sharpe Ratio](https://papers.ssrn.com/abstract=2460551)
- [Mondaq: SEBI rules for advisers](https://www.mondaq.com/india/securities/1759228/sebis-new-digital-compliance-rules-what-investment-advisers-must-know-in-2026)
- [MediaNama: parliamentary panel on crypto regulation](https://www.medianama.com/2026/07/223-parliamentary-panel-crypto-vda-regulation/)
