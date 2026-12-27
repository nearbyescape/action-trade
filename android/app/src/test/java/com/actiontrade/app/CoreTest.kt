package com.actiontrade.app

import com.actiontrade.app.engine.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.util.zip.GZIPInputStream

/** Stands in for Delta. It only shows prices up to [now], plus the invented future candle Delta adds. */
class FakeDelta(val fine: Bars, val rates: Bars) : Feed {
    var now = 0L; var down = false; var calls = 0; var late = 0
    var broken = emptySet<String>()   // markets that answer nothing
    var noPrice = false               // the latest-price request fails
    var lateMinute = false            // the last one-minute candle is missing
    var fixed: LongRange? = null      // Delta corrected these candles: the price did not move
    private val real get() = fixed?.let { f -> Bars(fine.time, DoubleArray(fine.size) { k -> at(fine.open, k, f) }, DoubleArray(fine.size) { k -> at(fine.high, k, f) }, DoubleArray(fine.size) { k -> at(fine.low, k, f) }, DoubleArray(fine.size) { k -> at(fine.close, k, f) }) } ?: fine
    private fun at(x: DoubleArray, k: Int, f: LongRange) = if (fine.time[k] in f) fine.close[lower(fine.time, f.first) - 1] else x[k]
    override fun candles(symbol: String, resolution: String, start: Long, end: Long): Bars {
        calls++; if (down || symbol.removePrefix("FUNDING:") in broken) error("no answer")
        if (symbol.startsWith("FUNDING")) return rates.from(start).before(end + 1)
        val sec = if (resolution == "1m") 60L else 1800L; val seen = real.from(start / 1800 * 1800).before(if (lateMinute && resolution == "1m") now / 60 * 60 - 60 else now)
        val b = if (sec == 60L) seen.from(start) else Strategy.resample(seen, "30m", if (late > 0) { late--; now - 1800 } else now)
        val t = if (b.size > 0) b.time.last() + sec else return b
        if (t + sec <= now) return b  // a late candle is simply missing
        val more = (0..((end - t) / sec).coerceAtLeast(0)).map { t + it * sec }.toLongArray(); val one = DoubleArray(more.size) { 1.0 }
        return b + Bars(more, one, one, one, one)  // invented ones, up to the time asked for
    }
    override fun quote(symbol: String): Quote { if (down || noPrice || symbol in broken) error("no answer"); return Quote(fine.close[lower(fine.time, now) - 1], 0.1) }
}

class CoreTest {
    companion object {
        /** Forty days of one-minute prices made from the parity file: each half hour is walked open, extremes, close. */
        val delta: Pair<Bars, Bars> by lazy {
            val j = JSONObject(GZIPInputStream(CoreTest::class.java.getResourceAsStream("/engine.json.gz")!!).reader().readText()); val raw = bars(j.getJSONArray("raw")); val n = raw.size * 30
            val t = LongArray(n) { raw.time[it / 30] + it % 30 * 60 }; val o = DoubleArray(n); val h = DoubleArray(n); val l = DoubleArray(n); val c = DoubleArray(n)
            for (i in 0 until raw.size) {
                val up = raw.close[i] >= raw.open[i]; val stops = doubleArrayOf(raw.open[i], if (up) raw.low[i] else raw.high[i], if (up) raw.high[i] else raw.low[i], raw.close[i])
                for (k in 0 until 30) { val at = { x: Int -> val s = minOf(x / 10, 2); stops[s] + (stops[s + 1] - stops[s]) * (x - s * 10) / 10.0 }; val q = i * 30 + k; o[q] = at(k); c[q] = at(k + 1); h[q] = maxOf(o[q], c[q]); l[q] = minOf(o[q], c[q]) }
            }
            Bars(t, o, h, l, c) to bars(j.getJSONArray("funding"))
        }
        val cal = calendar()
        val all: List<Trade> by lazy {
            val (fine, rates) = delta; val end = fine.time.last() + 60; val core = Core(MemStore(), NoFeed, cal, 0); core.analyse(Core.MARKETS[0], Strategy.resample(fine, "30m", end), fine, rates).trades
        }
        val taken get() = all.filter { it.tf in listOf("1h", "4h") && it.result in listOf("win", "loss") && it.signal > delta.first.time[0] + 40 * 86400 }
    }

    private class Phone(val feed: FakeDelta = FakeDelta(delta.first, delta.second), val store: MemStore = MemStore(), started: Long = 0, until: String? = null) {
        val core = Core(store, feed, if (until == null) cal else calendar(until), started)
        fun at(t: Long): List<Alert> { feed.now = t; return core.tick(t).filter { it.market.symbol == "XAUTUSD" } }
        fun row(t: Trade) = core.view!!.getJSONArray("trades").list().map { it as JSONObject }.first { it.getString("id") == "XAUTUSD|${t.tf}|${t.signal}" }
    }

    /** Runs the phone's own wake-up times from [from] to [to], as Android would. */
    private fun live(p: Phone, from: Long, to: Long): List<Pair<Long, Alert>> { val out = ArrayList<Pair<Long, Alert>>(); var t = from; while (t < to) { p.at(t).forEach { out += t to it }; val n = p.core.nextWake(t); assertTrue(n > t && n <= t + 1806); t = n }; return out }

    @Test fun everyTradeIsAnnouncedOnceAtItsCandleClose() {
        val from = taken[4].signal - 7200; val to = from + 45 * 86400; val p = Phone(started = from); val got = live(p, from, to).filter { it.second is TradeAlert }
        val want = all.filter { it.tf in listOf("1h", "4h") && it.signal in from..to && it.result != "skipped" }
        assertTrue("trades in the test", want.size >= 5)
        assertEquals(want.map { it.tf to it.signal }.sortedBy { it.second }, got.map { (it.second as TradeAlert).trade.let { t -> t.tf to t.signal } }.sortedBy { it.second })
        got.forEach { (t, a) -> assertTrue("told within 10 seconds", t - (a as TradeAlert).trade.signal <= 10) }
        got.forEach { (_, a) -> val x = (a as TradeAlert).trade; val w = want.first { it.tf == x.tf && it.signal == x.signal }; assertEquals(w.entry, x.entry, 1e-6); assertEquals(w.stop, x.stop, 1e-6); assertEquals(w.target, x.target, 1e-6) }
    }

    @Test fun readyComesBeforeTheCloseOncePerCandle() {
        val from = taken[4].signal - 7200; val p = Phone(started = from); val got = live(p, from, from + 25 * 86400); val ready = got.filter { it.second is ReadyAlert }
        assertTrue("ready alerts in the test", ready.size >= 5)
        assertEquals(ready.size, ready.map { (it.second as ReadyAlert).step.let { s -> s.tf to s.due } }.toSet().size)
        for ((t, a) in ready) {
            val s = (a as ReadyAlert).step; val rule = Core.READY.getValue(s.tf)
            assertTrue(a.minutes in Core.READY_MIN..rule.minutes && t < s.due); assertTrue((a.price - s.price) * s.side >= rule.beyond * s.atr)
            assertNotNull("each warning is closed off", got.firstOrNull { it.first > t && it.second is ReadyOver && it.second.key == a.key })
        }
        val traded = ready.count { (_, a) -> val s = (a as ReadyAlert).step; all.any { it.tf == s.tf && it.signal == s.due && it.result != "skipped" } }
        assertEquals(traded, got.count { (it.second as? ReadyOver)?.traded == true })
        println("ready alerts ${ready.size}, followed by a trade $traded")
    }

    @Test fun sleepsWhenNothingCanHappen() {
        val sat = 1789804800L  // Saturday 19 September 2026, 08:00 UTC
        val p = Phone(started = sat); p.at(sat); assertEquals("half-hour checks at the weekend", sat + 1806, p.core.nextWake(sat))
    }

    @Test fun lateSignalIsShownButNotAnnounced() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 3000)
        assertTrue(p.at(t.signal + Core.ON_TIME + 60).none { it is TradeAlert && it.trade.signal == t.signal }); assertEquals("missed", p.row(t).getString("source"))
    }

    @Test fun survivesRestartWithoutRepeatingAlerts() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); assertEquals(1, p.at(t.signal + 5).count { it is TradeAlert && it.trade.signal == t.signal })
        val again = Phone(p.feed, p.store, started = t.signal + 60); assertEquals(t.signal - 86400, again.core.liveSince)
        assertTrue(again.at(t.signal + 65).none { it is TradeAlert }); assertEquals("live", again.row(t).getString("source"))
        again.at(t.exitTime!! + 120); val r = again.row(t); assertEquals(t.result, r.getString("result")); assertEquals(t.r!!, r.getDouble("R"), 2e-3)
    }

    @Test fun noInternetThenRecovers() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); p.feed.down = true; p.feed.now = t.signal + 5
        assertThrows(IllegalStateException::class.java) { p.core.tick(t.signal + 5) }; p.core.failed("no internet")
        assertEquals("tries again in a minute", t.signal + 65, p.core.nextWake(t.signal + 5)); p.feed.down = false
        assertEquals(1, p.at(t.signal + 65).count { it is TradeAlert && it.trade.signal == t.signal }); assertNull(p.core.error)
    }

    @Test fun waitsForACandleThatDeltaSendsLate() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); p.feed.late = 2; p.at(t.signal + 5)
        assertTrue(p.core.behind(t.signal + 5)); assertEquals(1, p.at(t.signal + 9).count { it is TradeAlert && it.trade.signal == t.signal }); assertFalse(p.core.behind(t.signal + 9))
    }

    @Test fun focusedModeKeepsSecondTradesQuiet() {
        val t = taken.first { it.extra }; val p = Phone(started = t.signal - 86400); p.core.changeSettings(JSONObject().put("mode", "focused"))
        assertTrue(p.at(t.signal + 5).none { it is TradeAlert && it.trade.signal == t.signal && it.trade.tf == t.tf })
        val q = Phone(started = t.signal - 86400); assertTrue(q.core.active); assertTrue(q.at(t.signal + 5).any { it is TradeAlert && it.trade.extra })
    }

    @Test fun aClockSetBackDoesNotCreateLiveSignals() {
        val t = taken[4]; val p = Phone(started = t.signal - 86400); p.feed.now = t.signal + 3600  // prices already run past the wrong clock
        val got = p.core.tick(t.signal - 3 * 3600)
        assertTrue(got.none { it is TradeAlert }); p.core.view!!.getJSONArray("trades").list().map { it as JSONObject }.filter { it.getLong("signal") > t.signal - 3 * 3600 + 120 }.forEach { assertEquals("missed", it.getString("source")) }
    }

    private fun Phone.gives(t: Trade, at: Long = t.signal + 5) = at(at).any { it is TradeAlert && it.trade.signal == t.signal && it.trade.tf == t.tf }

    @Test fun silverTroubleDoesNotStopGold() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); p.feed.broken = setOf("SLVONUSD")
        assertTrue("silver stops later", p.gives(t)); assertTrue(p.core.view!!.getBoolean("healthy")); assertTrue("no wake-up every minute for silver", p.core.nextWake(t.signal + 700) - t.signal - 700 >= 200)
        val q = Phone(started = t.signal - 86400); q.feed.broken = setOf("SLVONUSD"); assertTrue("silver never worked", q.gives(t))
    }

    @Test fun missingLatestPriceDoesNotStopTrades() { val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); p.feed.noPrice = true; assertTrue(p.gives(t)) }

    @Test fun waitsForALateOneMinuteCandle() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); p.feed.lateMinute = true
        assertFalse(p.gives(t)); assertTrue(p.core.behind(t.signal + 5)); p.feed.lateMinute = false; assertTrue(p.gives(t, t.signal + 65))
    }

    @Test fun inventedPricesFromAFastClockAreRemoved() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); val now = t.signal - 3600; p.feed.now = now; p.core.tick(now + 6 * 3600)
        p.at(now + 60); assertTrue(p.core.view!!.getLong("data_until") <= now + 60); assertTrue(p.store.bars("XAUTUSD_1m").low.min() > 1.0); assertTrue(p.store.bars("XAUTUSD_30m").low.min() > 1.0); assertTrue(p.gives(t))
    }

    @Test fun aSkippedSignalNeverTurnsIntoATradeLater() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); val id = "XAUTUSD|${t.tf}|${t.signal}"
        p.at(t.signal + 5); val body = p.store.signals[id]!!.body; body.put("result", "skipped").put("reason", "stop too wide"); p.store.signals[id] = Seen(t.signal + 5, true, 0, body)
        assertTrue(p.at(t.signal + 65).none { it is TradeAlert }); assertEquals("skipped", p.row(t).getString("result"))
    }

    @Test fun anAnnouncedTradeIsFollowedEvenIfDeltaCorrectsTheCandle() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); assertTrue(p.gives(t)); val told = JSONObject(p.row(t).toString())
        p.feed.fixed = t.signal - 1800 until t.signal; p.at(t.signal + 65)
        val row = p.row(t); assertEquals("open", row.getString("result")); for (k in listOf("side", "stop", "target")) assertEquals(told.get(k).toString(), row.get(k).toString())
        p.at(t.signal + 20 * 86400); val end = p.row(t); assertTrue(end.getString("result") in listOf("win", "loss")); assertEquals(told.getDouble(if (end.getString("result") == "win") "target" else "stop"), end.getDouble("exit"), 25.0)
    }

    @Test fun expiredCalendarStopsSignalsButNotEveryMinute() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400, until = "2026-07-01"); assertTrue(p.at(t.signal + 5).none { it is TradeAlert }); assertTrue(p.core.nextWake(t.signal + 5) - t.signal > 1700)
    }

    @Test fun anAlertThatCouldNotBeShownIsSentAgain() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); p.at(t.signal - 600); p.feed.now = t.signal + 5
        assertThrows(IllegalStateException::class.java) { p.core.tick(t.signal + 5) { if (it is TradeAlert) error("cut off") } }
        assertTrue(p.gives(t, t.signal + 65)); assertFalse("only once", p.gives(t, t.signal + 125))
    }

    @Test fun aWarnedTradeThatCameTooLateIsReported() {
        val from = taken[4].signal - 7200; val p = Phone(started = from); val got = live(p, from, from + 25 * 86400)
        val s = got.map { it.second }.filterIsInstance<ReadyAlert>().first { r -> all.any { it.tf == r.step.tf && it.signal == r.step.due && it.result != "skipped" } }; val warned = got.first { it.second === s }.first
        val q = Phone(started = from); live(q, from, warned + 1); val over = q.at(s.step.due + Core.ON_TIME + 60).filterIsInstance<ReadyOver>().single { it.tf == s.step.tf }
        assertTrue(over.traded && over.late); assertTrue(got.map { it.second }.filterIsInstance<ReadyOver>().none { it.late })
    }

    @Test fun screensSayWhenPricesStop() {
        val t = taken[5]; val p = Phone(started = t.signal - 86400); assertNull(p.core.state("", 0)); p.at(t.signal - 600); assertTrue(p.core.state("", 0)!!.getBoolean("healthy")); p.core.failed("No internet")
        val s = p.core.state(p.core.view!!.getString("rev"), 7)!!; assertFalse(s.getBoolean("healthy")); assertEquals("No internet", s.getString("error")); assertFalse("the screen already has them", s.has("trades")); assertEquals(7L, s.getLong("now"))
    }

    @Test fun trackingStartsAtTheTrueTimeOfTheFirstCheck() {
        val t = taken[5]; val store = MemStore(); val feed = FakeDelta(delta.first, delta.second); val core = Core(store, feed, cal); feed.down = true; feed.now = t.signal - 600
        assertThrows(IllegalStateException::class.java) { core.tick(t.signal - 600) }; assertNull(store.meta("live_since")); feed.down = false; core.tick(t.signal - 600); assertEquals(t.signal - 600, core.liveSince)
        assertEquals(core.liveSince, Core(store, feed, cal).liveSince)
    }

    @Test fun settingsAreCheckedAndKept() {
        val p = Phone(); for (bad in listOf(JSONObject().put("mode", "all in"), JSONObject().put("risk", -1), JSONObject().put("rate", 0))) assertThrows(IllegalArgumentException::class.java) { p.core.changeSettings(bad) }
        p.core.changeSettings(JSONObject().put("risk", 2500).put("other", 1)); val s = Core(p.store, p.feed, cal, 0).settings; assertEquals(2500.0, s.getDouble("risk"), 0.0); assertFalse(s.has("other"))
        assertEquals(276, p.core.also { it.changeSettings(JSONObject().put("risk", 1000)) }.contracts(Core.MARKETS[0], 3560.27, 3602.78))
    }
}
