# Gold and silver price-action signals: research and build plan

Research date: 27 December 2026. Data: Delta Exchange India public API, Binance PAXG (2020–26), COMEX futures via Yahoo Finance.

## 1. What the research says

1. **Only one setup is worth building first:** a gold break of structure on 4h, in the direction of the 1d trend. At a strict 1:2 it averaged +0.12R per trade after costs over six years, and +0.68R on Delta since April 2026. That is promising, not proven.
2. **Silver has no tradable setup yet.** Nothing tested was reliably profitable. Launch silver with charts and levels, and switch signals on only if a rule passes the gates in section 6.
3. **30m should not produce standalone signals.** All five setups lost money on 30m over six years.
4. **Excluding weekends and holidays helps on 30m and 1h.** On 4h gold it made little difference over six years.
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
| Break of structure | Best family on gold, but only with the higher-timeframe trend |
| Break and retest | Positive on 4h gold futures, flat on six-year PAXG |
| Inside-bar breakout | Mixed, small samples |
| Liquidity sweep reversal | Lost in all 16 market and timeframe combinations |
| Rejection candle at a level | Mostly negative, small samples |

**Lead candidate: gold break of structure with the higher-timeframe trend, strict 1:2**

Every trade ends at its stop (-1R) or its target (+2R), before costs. Delta trades were replayed on Delta's own 1-minute prices with its actual funding. Weekends, holidays and news are excluded.

| Market | Timeframe | Trades | Wins | Win rate | Average | Total | Worst dip |
|---|---|---|---|---|---|---|---|
| Delta XAUTUSD, Apr–Dec 2026 | 4h | 16 | 9 | 56% | +0.68R | +10.8R | 2.3R |
| | 1h | 37 | 16 | 43% | +0.28R | +10.3R | 5.1R |
| | 30m | 75 | 24 | 32% | -0.09R | -6.9R | 12.2R |
| | 1d | 5 | 2 | 40% | +0.25R | +1.2R | 2.0R |
| Delta SLVONUSD, Feb–Dec 2026 | 4h | 21 | 5 | 24% | -0.32R | -6.7R | 11.5R |
| | 1h | 52 | 19 | 37% | +0.04R | +2.0R | 11.7R |
| | 30m | 78 | 28 | 36% | -0.02R | -1.2R | 12.1R |
| | 1d | 2 | 1 | 50% | +0.57R | +1.1R | 1.1R |
| PAXG gold, 2020–26 | 4h | 151 | 58 | 38% | +0.12R | +18.5R | 16.4R |
| | 1h | 346 | 128 | 37% | +0.06R | +20.4R | 17.3R |
| | 30m | 633 | 220 | 35% | -0.03R | -17.9R | 46.8R |
| | 1d | 36 | 17 | 47% | +0.37R | +13.5R | 4.0R |

Why this is not proof:

- Well over 100 combinations were tried, so good-looking results can come from luck.
- On 4h, the plausible range for the six-year average is -0.11R to +0.35R, which includes zero.
- The six-year 4h test lost money in 2020 and 2021 and had 12 losses in a row.
- Gold fell through most of the Delta period: 14 of the 16 XAUTUSD 4h trades were sells.
- 1h gold falls to about break-even over six years if costs double.
- Exclusions stop new entries only. Open trades still run through weekends and news.

An earlier version of this table showed +0.18R on 4h. That test closed trades after 40 bars and did not exclude CPI. The strict version above replaces it.

Full trade list: `research/results/delta_trades_1to2.csv`. To reproduce, run `fetch_delta.py` and `fetch_paxg_history.py`, then `backtest.py`, all in `research/`.

Published research points the same way. Park and Irwin found technical rules generally unprofitable in US futures after correcting for data snooping. An intraday study found profitable rules for gold but not for silver.

**What "accuracy" means here.** With a 2R target, break-even is a 33% win rate before costs. The target is average R after costs, not a high win rate. Do not advertise 80–90% accuracy.

## 5. Strategy specification, version 1

| Timeframe | Role |
|---|---|
| 1d | Trend direction only |
| 4h | Gold signals |
| 1h | Gold "watch" alerts, labelled experimental |
| 30m | Chart and levels only |

1. A swing high or low is a bar whose extreme is the highest or lowest of the 3 bars either side. It counts only once those 3 bars have closed, so signals never repaint.
2. The trend is up after a close above the last swing high, and down after a close below the last swing low.
3. Signal: a 4h close beyond the last swing, in the direction of the 1d trend.
4. Stop at the opposite swing. Skip the trade if the stop is more than 4 times the average bar range.
5. Target is always 2R (1:2). A trade ends only at its stop or its target.
6. Skip if round-trip cost exceeds 10% of the amount risked. This rule is new and still needs testing.

Expect about 2 gold signals a month on 4h and 5 on 1h. More signals would mean weaker ones.

**Candles.** Delta's daily candle closes at 00:00 UTC (05:30 IST), which creates separate Saturday and Sunday candles. We will build 4h and 1d candles from 30m data on the New York trading day and compare both versions in phase 2.

## 6. Validation gates

A rule goes live only if it passes all of these:

1. Positive average R after costs in walk-forward testing, and at double the assumed cost.
2. Beats random entries with the same direction and stop size.
3. Still positive when swing size and target are changed slightly.
4. Survives a multiple-testing correction (Deflated Sharpe Ratio).
5. Paper trading for at least 3 months or 30 signals, whichever is later, with fills close to the backtest.

At 2 signals a month, gate 5 takes about 15 months for 4h gold. It checks that execution matches; it cannot prove an edge alone. Until then the app labels signals "paper".

## 7. System design

| Part | Choice | Reason |
|---|---|---|
| Signal engine | Python worker | The same code runs backtest and live, so results match |
| API | FastAPI | Simple, shares code with the engine |
| Database | PostgreSQL | Volume is tiny: a few hundred candles a day |
| Web app | Next.js with TradingView Lightweight Charts | Fast, polished, works well on mobile |
| Alerts | Telegram first, then web push | Quickest reliable route to a phone |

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

1. Dashboard: gold and silver cards with trend, market status (open, weekend, holiday, news block) and countdown to the next event.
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
