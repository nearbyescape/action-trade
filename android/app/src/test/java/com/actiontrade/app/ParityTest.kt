package com.actiontrade.app

import com.actiontrade.app.engine.*
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.io.InputStream
import java.util.zip.GZIPInputStream

fun calendar(until: String? = null): Calendar {
    val j = JSONObject(File(System.getProperty("calendar")!!).readText())
    fun l(k: String) = j.getJSONArray(k).list().map { it as String }
    return Calendar(Dates(l("fed"), l("gdp_pce"), l("cpi"), l("jobs"), j.getString("exact_from").take(4).toInt(), until ?: j.getString("covered_until")))
}

fun JSONArray.list(): List<Any> = (0 until length()).map { get(it) }

fun bars(a: JSONArray): Bars {
    fun c(k: Int) = DoubleArray(a.length()) { a.getJSONArray(it).getDouble(k) }
    return Bars(LongArray(a.length()) { a.getJSONArray(it).getLong(0) }, c(1), c(2), c(3), c(4))
}

object NoFeed : Feed {
    override fun candles(symbol: String, resolution: String, start: Long, end: Long): Bars = error("not used")
    override fun quote(symbol: String): Quote = error("not used")
}

/** The phone must give the same trades as the Python rule. Files come from android/tools/fixture.py. */
class ParityTest {
    private fun check(name: String, input: InputStream) {
        val j = JSONObject(GZIPInputStream(input).reader().readText()); val cal = calendar(); val m = Core.MARKETS.first { it.symbol == j.getString("symbol") }
        val core = Core(MemStore(), NoFeed, cal, 0)
        val a = core.analyse(m, bars(j.getJSONArray("raw")), bars(j.getJSONArray("fine")), bars(j.getJSONArray("funding")))
        assertEquals(j.getLong("now"), a.now)
        val want = j.getJSONArray("trades"); assertEquals("number of signals", want.length(), a.trades.size)
        for ((i, t) in a.trades.withIndex()) {
            val w = want.getJSONObject(i); val at = "$name ${w.getString("id")}"
            assertEquals(at, w.getString("tf"), t.tf); assertEquals(at, w.getLong("signal"), t.signal); assertEquals(at, w.getLong("time"), t.time)
            assertEquals(at, w.getString("side") == "BUY", t.side > 0); assertEquals(at, w.getString("result"), t.result); assertEquals(at, w.getString("reason"), t.reason); assertEquals(at, w.getBoolean("extra"), t.extra)
            assertEquals(at, w.getDouble("entry"), t.entry, 1e-3); assertEquals(at, w.getDouble("stop"), t.stop, 1e-3); assertEquals(at, w.getDouble("target"), t.target, 1e-3)
            if (t.r != null) { assertEquals(at, w.getDouble("R"), t.r!!, 1.1e-3); assertEquals(at, w.getLong("exit_time"), t.exitTime!!); assertEquals(at, w.getDouble("exit"), t.exit!!, 1e-3) } else assertTrue(at, w.isNull("R"))
        }
        val plan = j.getJSONObject("plan"); val steps = plan.getJSONArray("steps")
        for ((i, s) in a.steps.withIndex()) {
            val w = steps.getJSONObject(i); val at = "$name plan ${s.tf}"
            assertEquals(at, w.getString("state"), s.state); assertEquals(at, w.opt("second").takeIf { it != JSONObject.NULL }, s.second); assertEquals(at, w.opt("blocked").takeIf { it != JSONObject.NULL }, s.blocked)
            assertEquals(at, w.getLong("next_close"), s.due); if (s.side != 0) { assertEquals(at, w.getDouble("price"), s.price, 1e-3); assertEquals(at, w.getDouble("stop"), s.stop, 1e-3) }
            assertEquals(at, plan.getJSONObject("trend").getString(s.tf), mapOf(1 to "up", -1 to "down", 0 to "none")[a.trend[s.tf]])
        }
        assertEquals(j.getInt("swings"), Strategy.swings(a.frames.getValue("1h")).size)
        val b = j.getJSONObject("blocked"); val start = b.getLong("start"); val letters = mapOf("weekend" to 'w', "holiday" to 'h', "daily break" to 'd', "news" to 'n', null to '.')
        for (tf in b.getJSONObject("why").keys()) { val s = b.getJSONObject("why").getString(tf); for (i in s.indices) assertEquals("$tf close ${start + i * 1800L}", s[i], letters[cal.blocked(start + i * 1800L, Strategy.SECONDS.getValue(tf))]) }
        val open = j.getJSONArray("opens").list().map { (it as Number).toLong() }; assertEquals(open, generateSequence(start) { it + 1800 }.takeWhile { it <= open.last() }.filter { Calendar.open(it) }.toList())
        println("$name: ${a.trades.size} signals and ${a.trades.count { it.result in listOf("win", "loss", "open") }} trades are identical")
    }

    @Test fun samePricesGiveTheSameTradesAsPython() = check("random prices", javaClass.getResourceAsStream("/engine.json.gz")!!)

    @Test fun realDeltaPricesGiveTheSameTradesAsPython() { File(System.getProperty("parity") ?: return).listFiles()!!.sorted().forEach { check(it.name, it.inputStream()) } }
}
