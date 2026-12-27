package com.actiontrade.app

import com.actiontrade.app.engine.*
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.net.Proxy
import java.net.URL

/**
 * Real Delta prices, compared with a running web version. The last 14 days, where both use one-minute prices, must match exactly.
 * For older history the phone reads half-hour candles, whose open can differ by a tick or two from the first one-minute price. Skipped unless WEB_APP is set, for example to http://127.0.0.1:8000
 */
class LiveTest {
    @Test fun phoneAndWebAgreeOnDeltaRightNow() {
        val web = System.getenv("WEB_APP"); assumeTrue(web != null)
        val now = System.currentTimeMillis() / 1000; val store = MemStore()
        for (m in Core.MARKETS) store.put("${m.symbol}_1m", Bars(longArrayOf(now / 60 * 60 - 20 * 86400), doubleArrayOf(1.0), doubleArrayOf(1.0), doubleArrayOf(1.0), doubleArrayOf(1.0)))  // so that 14 days of minutes are fetched
        val core = Core(store, Delta(Delta.URL) { System.nanoTime() / 1_000_000 }, calendar(), now)
        val alerts = core.tick(now); val mine = core.view!!
        val other = JSONObject((URL("$web/api/state").openConnection(Proxy.NO_PROXY)).getInputStream().bufferedReader().readText())
        fun rows(v: JSONObject) = v.getJSONArray("trades").let { a -> (0 until a.length()).map { a.getJSONObject(it) } }
            .associate { "${it.getString("symbol")} ${it.getString("tf")} ${it.getLong("time")}" to listOf("side", "entry", "stop", "target", "result", "reason", "exit", "R").map { k -> it.opt(k)?.toString()?.toDoubleOrNull() ?: it.opt(k).toString() } }
        val a = rows(mine); val b = rows(other)
        val recent = now - 13 * 86400; fun Map<String, List<Any?>>.new() = filterKeys { it.substringAfterLast(' ').toLong() > recent }
        val gold = a.filterKeys { it.startsWith("XAUT") }
        println("    live: ${a.size} signals on the phone, ${b.size} on the web; last 13 days ${a.new().size}, identical ${a.new().count { b[it.key] == it.value }}; same outcome ${a.count { b[it.key]?.get(4) == it.value[4] }}; ${alerts.size} alerts on first start")
        assertEquals(b.keys, a.keys); assertEquals(b.new(), a.new()); assertTrue(a.new().size > 10)
        gold.forEach { (k, v) -> assertEquals(k, b[k]!![4], v[4]); for (i in 1..3) assertEquals(k, b[k]!![i] as Double, v[i] as Double, 0.002 * (v[1] as Double)) }
        assertTrue(mine.optBoolean("healthy")); assertTrue(alerts.isEmpty())
    }
}
