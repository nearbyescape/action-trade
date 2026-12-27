package com.actiontrade.app

import android.app.Application
import android.content.Context
import android.os.PowerManager
import android.util.Log
import com.actiontrade.app.engine.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

class App : Application() {
    val engine by lazy { Engine(this) }

    override fun onCreate() {
        super.onCreate()
        Notifier.channels(this)
    }
}

val Context.engine get() = (applicationContext as App).engine

/** One per phone. The service, the alarms and the screens all use it. */
class Engine(private val app: Context) {
    val store = SqlStore(app)
    val core: Core
    val history: String by lazy { asset("data/history.json") }
    private val delta: Delta
    @Volatile var nextCheck = 0L; private set
    private val worker = Executors.newSingleThreadExecutor()
    private val queued = AtomicBoolean()
    private val power = app.getSystemService(PowerManager::class.java)
    private val waking = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "actiontrade:waking").apply { setReferenceCounted(false) }

    init {
        val j = JSONObject(asset("data/calendar.json"))
        fun list(k: String): List<String> { val a: JSONArray = j.getJSONArray(k); return (0 until a.length()).map(a::getString) }
        val dates = Dates(list("fed"), list("gdp_pce"), list("cpi"), list("jobs"), j.getString("exact_from").take(4).toInt(), j.getString("covered_until"))
        // Test builds can point at a replay of old prices. Release builds always use Delta.
        val replay = if (BuildConfig.REPLAY) File(app.createDeviceProtectedStorageContext().filesDir, "replay").takeIf { it.exists() }?.readText()?.trim() else null
        delta = Delta(replay ?: Delta.URL)
        core = Core(store, delta, Calendar(dates))
    }

    private fun asset(name: String) = app.assets.open(name).bufferedReader().use { it.readText() }

    /** The true time from Delta. The phone's clock is used only until Delta has answered. */
    fun now() = delta.time() ?: (System.currentTimeMillis() / 1000)

    /** Keep the phone awake between an alarm and the check it asks for. Without this it can fall asleep again in between. */
    fun hold() = waking.acquire(60_000)

    /** Look at the market now, tell the user what is new, and set the next wake-up. Safe to call at any time. */
    fun check(done: () -> Unit = {}) {
        if (!queued.compareAndSet(false, true)) { worker.execute(done); return }
        val awake = power.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "actiontrade:check").apply { setReferenceCounted(false); acquire(180_000) }
        if (waking.isHeld) waking.release()
        worker.execute {
            queued.set(false)
            try {
                Wake.after(app, 180)  // a safety net in case this check is cut off
                tick()
                var tries = 0
                while (core.error == null && core.behind(now()) && tries++ < 10) { Thread.sleep(3000); tick() }  // the new candle can be a few seconds late
            } finally {
                val t = now(); nextCheck = core.nextWake(t); Wake.after(app, nextCheck - t); Notifier.status(app, core, nextCheck)
                awake.release(); done()
            }
        }
    }

    private fun tick() {
        try {
            if (delta.time() == null) try { delta.quote(Core.MARKETS[0].symbol) } catch (_: Exception) { }  // learn the true time first
            core.tick(now()) { Notifier.show(app, core, it) }
        } catch (e: Exception) {
            Log.w("ActionTrade", "check failed", e); core.failed(if (Delta.online(app)) "Delta did not answer" else "No internet")
        }
    }
}
