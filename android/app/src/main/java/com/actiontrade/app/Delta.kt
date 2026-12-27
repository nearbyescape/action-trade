package com.actiontrade.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.SystemClock
import com.actiontrade.app.engine.Bars
import com.actiontrade.app.engine.Feed
import com.actiontrade.app.engine.Quote
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** Public Delta Exchange India prices. No key is used and no order can be placed. */
class Delta(private val base: String, private val ticks: () -> Long = SystemClock::elapsedRealtime) : Feed {
    /** Delta's own time minus the phone's running counter, in milliseconds. The clock shown on the phone can be wrong; this cannot. */
    @Volatile private var offset: Long? = null

    /** The true time in seconds, or null before Delta has answered once. */
    fun time(): Long? = offset?.let { (it + ticks()) / 1000 }

    private fun get(path: String, tries: Int): JSONObject {
        var error: Exception? = null
        for (n in 0 until tries) {
            val c = URL("$base/$path").openConnection() as HttpURLConnection
            try {
                c.connectTimeout = 10_000; c.readTimeout = 15_000; c.setRequestProperty("User-Agent", "action-trade")
                if (c.responseCode != 200) throw IOException("HTTP ${c.responseCode}")
                val sent = c.date; val age = c.getHeaderFieldInt("Age", 0); val seen = ticks()
                val answer = JSONObject(c.inputStream.bufferedReader().use { it.readText() })
                if (sent > 0) offset = sent + age * 1000L + 500 - seen
                return answer
            } catch (e: Exception) { error = e } finally { c.disconnect() }
            if (n < tries - 1) Thread.sleep(1000L * (n + 1))
        }
        throw IOException("Delta request failed", error)
    }

    override fun candles(symbol: String, resolution: String, start: Long, end: Long): Bars {
        val a = get("history/candles?symbol=${URLEncoder.encode(symbol, "UTF-8")}&resolution=$resolution&start=$start&end=$end", 3).optJSONArray("result") ?: return Bars(LongArray(0), DoubleArray(0), DoubleArray(0), DoubleArray(0), DoubleArray(0))
        val rows = (0 until a.length()).mapNotNull { a.optJSONObject(it) }.filter { r -> r.optLong("time") > 0 && listOf("open", "high", "low", "close").all { r.optDouble(it) > 0 } }.sortedBy { it.getLong("time") }
        fun col(k: String) = DoubleArray(rows.size) { rows[it].getDouble(k) }
        return Bars(LongArray(rows.size) { rows[it].getLong("time") }, col("open"), col("high"), col("low"), col("close"))
    }

    override fun quote(symbol: String): Quote? {
        val r = get("tickers/$symbol", 2).optJSONObject("result") ?: return null
        return r.optDouble("close").takeIf { it > 0 }?.let { Quote(it, r.optString("ltp_change_24h").toDoubleOrNull()) }
    }

    companion object {
        const val URL = "https://api.india.delta.exchange/v2"
        fun online(c: Context): Boolean {
            val m = c.getSystemService(ConnectivityManager::class.java)
            return m.getNetworkCapabilities(m.activeNetwork ?: return false)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
        }
    }
}
