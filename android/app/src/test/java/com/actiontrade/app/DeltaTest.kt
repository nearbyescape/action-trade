package com.actiontrade.app

import org.junit.Assert.*
import org.junit.Test
import java.net.ServerSocket
import kotlin.concurrent.thread

/** Odd answers from Delta, served from a small local server. */
class DeltaTest {
    private var ticks = 5_000L
    private fun <T> answer(body: String, head: String = "", use: (Delta) -> T): T = ServerSocket(0).use { server ->
        thread(isDaemon = true) { while (true) try { server.accept().use { s -> val r = s.getInputStream().bufferedReader(); while (!r.readLine().isNullOrEmpty()) { }; s.getOutputStream().write("HTTP/1.1 200 OK\r\nContent-Length: ${body.toByteArray().size}\r\n${head}Connection: close\r\n\r\n$body".toByteArray()) } } catch (_: Exception) { break } }
        use(Delta("http://127.0.0.1:${server.localPort}") { ticks })
    }

    @Test fun takesTheTimeFromDeltaNotFromThePhone() = answer("""{"result":{"close":3630.5,"ltp_change_24h":"0.5"}}""", "Date: Wed, 16 Dec 2026 09:00:00 GMT\r\nAge: 4\r\n") { d ->
        assertNull(d.time()); assertEquals(3630.5, d.quote("X")!!.price, 0.0); assertEquals(1797411604L, d.time()); ticks += 60_000; assertEquals(1797411664L, d.time())
    }

    @Test fun aMissingPriceIsNoPrice() {
        for (body in listOf("""{"result":{"close":null}}""", """{"result":{}}""", """{"result":null}""", """{"success":false}""")) answer(body) { assertNull(body, it.quote("X")) }
    }

    @Test fun brokenCandlesAreLeftOut() = answer("""{"result":[{"time":120,"open":2,"high":3,"low":1,"close":2},{"time":60,"open":null,"high":3,"low":1,"close":2},{"time":0,"open":1,"high":1,"low":1,"close":1},null]}""") { assertArrayEquals(longArrayOf(120), it.candles("X", "1m", 0, 200).time) }
}
