package com.actiontrade.app

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import com.actiontrade.app.engine.Bars
import com.actiontrade.app.engine.Feed
import com.actiontrade.app.engine.Quote
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

/** Public Delta Exchange India prices. No key is used and no order can be placed. */
class Delta(private val base: String) : Feed {
    private fun get(path: String, tries: Int): JSONObject {
        var error: Exception? = null
        for (n in 0 until tries) {
            val c = URL("$base/$path").openConnection() as HttpURLConnection
            try {
                c.connectTimeout = 10_000; c.readTimeout = 15_000; c.setRequestProperty("User-Agent", "action-trade")
                if (c.responseCode != 200) throw IOException("HTTP ${c.responseCode}")
                return JSONObject(c.inputStream.bufferedReader().use { it.readText() })
            } catch (e: Exception) { error = e } finally { c.disconnect() }
            if (n < tries - 1) Thread.sleep(1000L * (n + 1))
        }
        throw IOException("Delta request failed", error)
    }

    override fun candles(symbol: String, resolution: String, start: Long, end: Long): Bars {
        val a = get("history/candles?symbol=${URLEncoder.encode(symbol, "UTF-8")}&resolution=$resolution&start=$start&end=$end", 3).optJSONArray("result") ?: return Bars(LongArray(0), DoubleArray(0), DoubleArray(0), DoubleArray(0), DoubleArray(0))
        val rows = (0 until a.length()).map { a.getJSONObject(it) }.sortedBy { it.getLong("time") }
        fun col(k: String) = DoubleArray(rows.size) { rows[it].getDouble(k) }
        return Bars(LongArray(rows.size) { rows[it].getLong("time") }, col("open"), col("high"), col("low"), col("close"))
    }

    override fun quote(symbol: String): Quote {
        val r = get("tickers/$symbol", 2).getJSONObject("result")
        return Quote(r.getDouble("close"), r.optString("ltp_change_24h").toDoubleOrNull())
    }

    companion object {
        const val URL = "https://api.india.delta.exchange/v2"
        fun online(c: Context): Boolean {
            val m = c.getSystemService(ConnectivityManager::class.java)
            return m.getNetworkCapabilities(m.activeNetwork ?: return false)?.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) == true
        }
    }
}
