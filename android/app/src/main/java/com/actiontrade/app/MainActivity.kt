package com.actiontrade.app

import android.Manifest
import android.annotation.SuppressLint
import android.app.Activity
import android.app.AlarmManager
import android.app.NotificationManager
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.view.Gravity
import android.view.ViewGroup
import android.view.WindowInsets
import android.webkit.JavascriptInterface
import android.webkit.RenderProcessGoneDetail
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.TextView
import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException

/** Shows the screens. They are part of the app: nothing is loaded from the internet, and prices come from the engine. */
class MainActivity : Activity() {
    private lateinit var web: WebView
    private val main = Handler(Looper.getMainLooper())
    private var ready = false
    private var shown = false
    private val refresh = object : Runnable { override fun run() { engine.check(); main.postDelayed(this, 60_000 - System.currentTimeMillis() % 60_000 + 4000) } }

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        web = WebView(this).apply {
            setBackgroundColor(getColor(R.color.page)); settings.javaScriptEnabled = true; settings.domStorageEnabled = true
            settings.allowFileAccess = false; settings.allowContentAccess = false; overScrollMode = WebView.OVER_SCROLL_NEVER; isVerticalScrollBarEnabled = false
            webViewClient = Client(); addJavascriptInterface(Bridge(), "Phone")
        }
        WebView.setWebContentsDebuggingEnabled(BuildConfig.REPLAY)
        web.setOnApplyWindowInsetsListener { v, i ->
            if (Build.VERSION.SDK_INT >= 30) i.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime()).let { (v.layoutParams as ViewGroup.MarginLayoutParams).setMargins(it.left, it.top, it.right, it.bottom); v.requestLayout() }
            i
        }
        if (Build.VERSION.SDK_INT >= 30) window.setDecorFitsSystemWindows(false)
        setContentView(web); web.loadUrl(HOME)
        Wake.start(this)
        if (Build.VERSION.SDK_INT >= 33 && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        else askBattery()
    }

    override fun onRequestPermissionsResult(code: Int, names: Array<out String>, granted: IntArray) { super.onRequestPermissionsResult(code, names, granted); askBattery(); tell("health()") }

    /** Ask once by itself. After that the checklist in Settings is the way back. */
    private fun askBattery() { if (!unrestricted() && engine.store.meta("asked_battery") == null) { engine.store.setMeta("asked_battery", "1"); fix("battery") } }

    override fun onNewIntent(i: Intent) { super.onNewIntent(i); intent = i; openTarget() }
    override fun onResume() { super.onResume(); shown = true; web.onResume(); if (!WatchService.alive) Wake.start(this); main.post(refresh); tell("health()") }
    override fun onPause() { super.onPause(); shown = false; main.removeCallbacks(refresh); web.onPause() }
    override fun onDestroy() { super.onDestroy(); web.destroy() }

    @Deprecated("Needed below Android 13 and still honoured above it")
    override fun onBackPressed() { web.evaluateJavascript("window.back ? back() : false") { if (it != "true") moveTaskToBack(true) } }

    private fun tell(js: String) { if (ready) web.evaluateJavascript("window.${js.substringBefore('(')} && $js", null) }
    private fun openTarget() { val s = intent.getStringExtra("symbol") ?: return; val tf = intent.getStringExtra("tf") ?: return; if (ready) { intent.removeExtra("symbol"); tell("openSignal(${JSONObject.quote(s)}, ${JSONObject.quote(tf)})") } }

    private fun unrestricted() = getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(packageName)
    private fun exact() = Build.VERSION.SDK_INT < 31 || getSystemService(AlarmManager::class.java).canScheduleExactAlarms()

    private fun go(vararg intents: Intent) { for (i in intents) try { startActivity(i); return } catch (_: Exception) { /* this phone does not have that page */ } }
    private val details get() = Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:$packageName"))

    @SuppressLint("BatteryLife")  // the app has to run all day, and is installed directly rather than from a store
    private fun fix(what: String) = when (what) {
        "battery" -> go(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")), Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS), details)
        "exact" -> if (Build.VERSION.SDK_INT >= 31) go(Intent(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, Uri.parse("package:$packageName")), details) else Unit
        "notifications" -> if (Build.VERSION.SDK_INT >= 33 && shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS)) requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1) else go(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName), details)
        Notifier.READY, Notifier.TRADE -> go(Intent(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, packageName).putExtra(Settings.EXTRA_CHANNEL_ID, what), details)
        "autostart" -> go(*(AUTOSTART.map { (p, a) -> Intent().setComponent(ComponentName(p, a)) } + details).toTypedArray())
        else -> Unit
    }

    /** What the screens can ask of the phone. Only the app's own pages are ever loaded, so nothing else can reach this. */
    inner class Bridge {
        @JavascriptInterface fun post(path: String, body: String): String = try {
            when (path) {
                "api/settings" -> { val s = engine.core.changeSettings(JSONObject(body)); engine.check(); s.toString() }
                "api/test-alert" -> { Notifier.test(this@MainActivity, engine.core, JSONObject(body).optString("kind", Notifier.TRADE)); "{\"sent\":true}" }
                else -> ""
            }
        } catch (_: Exception) { "" }

        @JavascriptInterface fun health(): String {
            val n = getSystemService(NotificationManager::class.java)
            fun on(id: String) = n.areNotificationsEnabled() && (n.getNotificationChannel(id)?.importance ?: 0) >= NotificationManager.IMPORTANCE_DEFAULT
            return JSONObject().put("notifications", n.areNotificationsEnabled()).put("ready", on(Notifier.READY)).put("trade", on(Notifier.TRADE)).put("battery", unrestricted()).put("exact", exact()).put("service", WatchService.alive)
                .put("maker", Build.MANUFACTURER.replaceFirstChar { it.uppercase() }).put("picky", Build.MANUFACTURER.lowercase() in PICKY).put("checked", engine.core.lastCheck).put("next", engine.nextCheck).put("error", engine.core.error ?: JSONObject.NULL).put("version", BuildConfig.VERSION_NAME).toString()
        }

        @JavascriptInterface fun fix(what: String) = main.post { this@MainActivity.fix(what) }.let { }

        @JavascriptInterface fun share(name: String, text: String) {
            File(cacheDir, ShareProvider.FILE).writeText(text)
            val uri = Uri.parse("content://$packageName.share/$name")
            main.post { go(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/csv").putExtra(Intent.EXTRA_STREAM, uri).addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION), null)) }
        }
    }

    private inner class Client : WebViewClient() {
        /** Android may take the screen's memory back. Without this the whole app, and so the watching, would stop with it. */
        override fun onRenderProcessGone(v: WebView, d: RenderProcessGoneDetail): Boolean {
            ready = false; (v.parent as? ViewGroup)?.removeView(v)
            val now = System.currentTimeMillis(); failed.removeAll { now - it > 300_000 }; failed += now
            when {
                !shown -> finish()
                failed.size < 3 -> recreate()
                else -> setContentView(TextView(this@MainActivity).apply { text = getString(R.string.no_screen); textSize = 17f; setTextColor(Color.WHITE); gravity = Gravity.CENTER; setPadding(64, 64, 64, 64) })
            }
            return true
        }

        override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest): Boolean { if (r.url.host == HOST) return false; go(Intent(Intent.ACTION_VIEW, r.url)); return true }
        override fun onPageFinished(v: WebView, url: String) { ready = true; openTarget() }

        override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest): WebResourceResponse {
            val path = r.url.path.orEmpty().trimStart('/')
            if (r.url.host != HOST) return answer(403, "text/plain", "")
            return try {
                when {
                    path == "api/state" -> state(r.url.getQueryParameter("rev"))
                    path == "api/prices" -> answer(200, JSON, engine.core.prices(Engine.now()).toString())
                    path == "api/history" -> answer(200, JSON, engine.history)
                    path.startsWith("api/candles/") -> path.split('/').let { p -> engine.core.candles(p.getOrElse(2) { "" }, p.getOrElse(3) { "" }) }?.let { answer(200, JSON, it.toString()) } ?: answer(404, JSON, "{}")
                    else -> WebResourceResponse(TYPES[path.substringAfterLast('.')] ?: "text/html", "utf-8", 200, "OK", mapOf("Cache-Control" to "no-cache"), assets.open("www/" + path.ifEmpty { "index.html" }))
                }
            } catch (_: IOException) { answer(503, JSON, "{}") }
        }

        private fun state(rev: String?): WebResourceResponse {
            val view = engine.core.view ?: return answer(503, JSON, JSONObject().put("loading", true).put("error", engine.core.error ?: JSONObject.NULL).toString())
            val same = rev == view.getString("rev"); val out = JSONObject()
            for (k in view.keys()) if (!(same && k == "trades")) out.put(k, view.get(k))
            return answer(200, JSON, out.put("settings", engine.core.settings).put("error", engine.core.error ?: JSONObject.NULL).toString())
        }

        private fun answer(code: Int, type: String, body: String) = WebResourceResponse(type, "utf-8", code, if (code == 200) "OK" else "Error", mapOf("Cache-Control" to "no-store"), ByteArrayInputStream(body.toByteArray()))
    }

    private companion object {
        val failed = ArrayList<Long>()  // times the screen crashed lately
        const val HOST = "appassets.androidplatform.net"  // set aside by Google for pages inside apps
        const val HOME = "https://$HOST/index.html"
        const val JSON = "application/json"
        val TYPES = mapOf("js" to "text/javascript", "css" to "text/css", "html" to "text/html", "svg" to "image/svg+xml", "png" to "image/png")
        /** Makers whose phones stop background apps unless the owner allows them. */
        val PICKY = setOf("xiaomi", "redmi", "poco", "oppo", "realme", "vivo", "iqoo", "oneplus", "samsung", "huawei", "honor", "tecno", "infinix", "itel", "asus", "meizu")
        val AUTOSTART = listOf(
            "com.miui.securitycenter" to "com.miui.permcenter.autostart.AutoStartManagementActivity",
            "com.coloros.safecenter" to "com.coloros.safecenter.permission.startup.StartupAppListActivity",
            "com.coloros.safecenter" to "com.coloros.safecenter.startupapp.StartupAppListActivity",
            "com.oppo.safe" to "com.oppo.safe.permission.startup.StartupAppListActivity",
            "com.vivo.permissionmanager" to "com.vivo.permissionmanager.activity.BgStartUpManagerActivity",
            "com.iqoo.secure" to "com.iqoo.secure.ui.phoneoptimize.AddWhiteListActivity",
            "com.oneplus.security" to "com.oneplus.security.chainlaunch.view.ChainLaunchAppListActivity",
            "com.huawei.systemmanager" to "com.huawei.systemmanager.startupmgr.ui.StartupNormalAppListActivity",
            "com.samsung.android.lool" to "com.samsung.android.sm.battery.ui.BatteryActivity",
        )
    }
}
