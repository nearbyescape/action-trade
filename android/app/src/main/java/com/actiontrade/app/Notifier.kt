package com.actiontrade.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.media.AudioAttributes
import android.net.Uri
import com.actiontrade.app.engine.*
import java.text.NumberFormat
import java.util.Locale

/** The two alerts, "Get ready" and "Trade", each with its own sound, and the quiet note Android requires while the app watches. */
object Notifier {
    const val STATUS = 1
    const val READY = "ready"
    const val TRADE = "trade"
    private const val QUIET = "status"
    private const val RESULT = "result"

    private fun manager(c: Context) = c.getSystemService(NotificationManager::class.java)

    fun channels(c: Context) {
        fun sound(n: String) = Uri.parse("${ContentResolver.SCHEME_ANDROID_RESOURCE}://${c.packageName}/raw/$n")
        val how = AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_NOTIFICATION).setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build()
        manager(c).createNotificationChannels(listOf(
            NotificationChannel(TRADE, "Trade signals", NotificationManager.IMPORTANCE_HIGH).apply { description = "A trade has been given"; setSound(sound("trade"), how); enableVibration(true); vibrationPattern = longArrayOf(0, 500, 200, 500, 200, 500); lockscreenVisibility = Notification.VISIBILITY_PUBLIC },
            NotificationChannel(READY, "Get ready", NotificationManager.IMPORTANCE_HIGH).apply { description = "A trade is likely when the candle closes"; setSound(sound("ready"), how); enableVibration(true); vibrationPattern = longArrayOf(0, 200, 150, 200); lockscreenVisibility = Notification.VISIBILITY_PUBLIC },
            NotificationChannel(RESULT, "Trade results", NotificationManager.IMPORTANCE_LOW).apply { description = "A paper trade reached its target or stop" },
            NotificationChannel(QUIET, "Running in the background", NotificationManager.IMPORTANCE_LOW).apply { description = "Shows that the app is watching the market"; setShowBadge(false) },
        ))
    }

    fun money(x: Double): String = NumberFormat.getNumberInstance(Locale("en", "IN")).apply { minimumFractionDigits = 2; maximumFractionDigits = 2 }.format(x)

    private fun note(c: Context, channel: String, title: String, text: String, symbol: String? = null, tf: String? = null): Notification.Builder {
        val open = Intent(c, MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP).putExtra("symbol", symbol).putExtra("tf", tf)
        val tap = PendingIntent.getActivity(c, "$channel$symbol$tf".hashCode(), open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        return Notification.Builder(c, channel).setSmallIcon(R.drawable.ic_note).setColor(c.getColor(R.color.gold)).setContentTitle(title).setContentText(text.substringBefore('\n'))
            .setStyle(Notification.BigTextStyle().bigText(text)).setContentIntent(tap).setVisibility(Notification.VISIBILITY_PUBLIC)
            .setGroup("$channel$symbol$tf")  // so that Android does not fold a trade alert into the quiet running note
    }

    private fun post(c: Context, key: String, n: Notification) = manager(c).notify(key, 2, n)

    private fun size(core: Core, m: Market, entry: Double, stop: Double): String {
        val whole = NumberFormat.getIntegerInstance(Locale("en", "IN"))
        return "Size for ₹${whole.format(core.settings.getDouble("risk"))} risk: ${whole.format(core.contracts(m, entry, stop))} contracts"
    }

    fun show(c: Context, core: Core, a: Alert) = when (a) {
        is ReadyAlert -> ready(c, core, a.market, a.step, a.price, a.minutes, a.second, a.key)
        is TradeAlert -> trade(c, core, a.market, a.trade, a.key)
        is ResultAlert -> { val t = a.trade; val won = t.result == "win"; post(c, a.key, note(c, RESULT, "${a.market.name} ${t.tf}: ${if (won) "target" else "stop"} hit", "${if (won) "+" else ""}${"%.2f".format(Locale.US, t.r)}R at ${money(t.exit!!)}", a.market.symbol, t.tf).setAutoCancel(true).build()) }
        is ReadyOver -> if (a.late) post(c, a.key, note(c, READY, "Missed: ${a.market.name.lowercase()} ${a.tf} gave a trade", "This phone could not check prices when the candle closed, so the trade alert was not sent. The trade is under Signals. Do not chase it.", a.market.symbol, a.tf).setOnlyAlertOnce(true).setAutoCancel(true).build())
            else if (a.traded) manager(c).cancel(a.key, 2) else if (manager(c).activeNotifications.any { it.tag == a.key })
            post(c, a.key, note(c, READY, "No trade this time · ${a.market.name.lowercase()} ${a.tf}", "The candle closed without a signal. Still watching.", a.market.symbol, a.tf).setOnlyAlertOnce(true).setAutoCancel(true).setTimeoutAfter(3_600_000).build()) else Unit
    }

    fun ready(c: Context, core: Core, m: Market, s: Step, price: Double, minutes: Int, second: Boolean, key: String, test: Boolean = false) {
        val side = if (s.side > 0) "buy" else "sell"; val tenths = Math.round(Core.READY.getValue(s.tf).chance / 10.0)
        val text = "Price ${money(price)} is past ${money(s.price)}. The candle closes at ${core.clock(s.due)} IST, in $minutes min.\n" +
            "About $tenths in 10 of these became a trade.\nWait for the trade alert before you enter.\nLikely stop ${money(s.stop)}, target ${money(price + 2 * (price - s.stop))}\n" + size(core, m, price, s.stop)
        post(c, key, note(c, READY, "${if (test) "TEST · " else ""}Get ready: ${if (second) "second " else ""}${m.name.lowercase()} $side likely · ${s.tf}", text, m.symbol, s.tf).setCategory(Notification.CATEGORY_REMINDER).setAutoCancel(true).build())
    }

    fun trade(c: Context, core: Core, m: Market, t: Trade, key: String, test: Boolean = false) {
        val side = if (t.side > 0) "BUY" else "SELL"; val kind = if (t.tf !in m.core) "Test signal. " else ""
        val text = "Entry about ${money(t.entry)}, stop ${money(t.stop)}\nTarget ${money(t.target)} (1:2)\n${size(core, m, t.entry, t.stop)}\n${kind}Paper signal of ${core.clock(t.signal)} IST"
        post(c, key, note(c, TRADE, "${if (test) "TEST · " else ""}$side ${m.name.lowercase()} now · ${t.tf}${if (t.extra) " (second trade)" else ""}", text, m.symbol, t.tf).setCategory(Notification.CATEGORY_RECOMMENDATION).setAutoCancel(true).build())
    }

    fun statusNote(c: Context, core: Core, next: Long): Notification {
        val m = Core.MARKETS[0]; val view = core.view; val price = core.price(m.symbol)
        val s = core.steps(m.symbol).filter { it.core && (it.state in WAIT || (core.active && it.second in WAIT)) }
        val text = when {
            core.error != null -> "${core.error}. Trying again at ${core.clock(next)}."
            view == null -> "Loading prices from Delta"
            view.getBoolean("expired") -> "No signals: the news calendar has ended. Update the app."
            !view.getBoolean("healthy") -> "Prices are late. Trying again at ${core.clock(next)}."
            !view.getJSONObject("status").getBoolean("open") -> view.getJSONObject("status").let { "Signals paused: ${it.optString("reason").lowercase()}" }
            s.isEmpty() -> "No gold signal can form right now. Still watching."
            else -> s.joinToString(" · ") { "${it.tf} ${if (it.side > 0) "buy above" else "sell below"} ${money(it.price)}" }
        }
        val title = if (price != null) "Gold ${money(price)}" else "Action Trade"
        return note(c, QUIET, title, text).setOngoing(true).setShowWhen(false).setOnlyAlertOnce(true).setCategory(Notification.CATEGORY_SERVICE).build()
    }

    private val WAIT = listOf("ready", "blocked")

    fun status(c: Context, core: Core, next: Long) { if (WatchService.alive) manager(c).notify(STATUS, statusNote(c, core, next)) }

    /** Lets the user hear and see both alerts without waiting for the market. */
    fun test(c: Context, core: Core, kind: String) {
        val m = Core.MARKETS[0]; val p = core.price(m.symbol) ?: 3600.0; val now = c.engine.now(); val due = (now / 3600 + 1) * 3600
        if (kind == READY) ready(c, core, m, Step("1h", -1, p + 6, p + 40, 20.0, "ready", null, null, due, true), p, ((due - now) / 60).toInt(), false, "test-ready", true)
        else trade(c, core, m, Trade("1h", now, now, -1, p, p + 40, p - 80, 1.0, "open"), "test-trade", true)
    }
}
