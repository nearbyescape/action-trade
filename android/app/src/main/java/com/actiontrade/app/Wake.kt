package com.actiontrade.app

import android.app.AlarmManager
import android.app.PendingIntent
import android.app.Service
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.os.IBinder
import android.os.SystemClock
import android.util.Log

/**
 * Three things keep the app working while it is closed: a service Android keeps alive, exact alarms that wake the phone
 * at every candle close even while it sleeps, and a job every 15 minutes that restarts both if the phone stopped them.
 */
object Wake {
    /** Counted on the phone's running time, so a change of the clock does not move it. */
    fun after(c: Context, seconds: Long) {
        val at = SystemClock.elapsedRealtime() + maxOf(seconds, 1) * 1000
        val m = c.getSystemService(AlarmManager::class.java)
        val p = PendingIntent.getBroadcast(c, 1, Intent(c, WakeReceiver::class.java), PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        if (Build.VERSION.SDK_INT < 31 || m.canScheduleExactAlarms()) m.setExactAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, at, p)
        else m.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, at, p)
    }

    fun start(c: Context): Boolean = try {
        c.startForegroundService(Intent(c, WatchService::class.java)); true
    } catch (e: IllegalStateException) { Log.w("ActionTrade", "service not allowed to start now", e); false }

    /** From the open app. Started this way there is no time limit, so a slow phone that takes long to draw the screen is not a problem. */
    fun startVisible(c: Context) { try { c.startService(Intent(c, WatchService::class.java)) } catch (_: IllegalStateException) { start(c) } }

    fun guard(c: Context) {
        val s = c.getSystemService(JobScheduler::class.java)
        if (s.getPendingJob(1) == null) s.schedule(JobInfo.Builder(1, ComponentName(c, GuardJob::class.java)).setPeriodic(15 * 60_000L).setPersisted(true).build())
    }

    /** Start the service if Android allows it. If not, do this one check without it. */
    fun run(c: Context, r: BroadcastReceiver) { c.engine.hold(); guard(c); if (!start(c)) { val wait = r.goAsync(); c.engine.check { wait.finish() } } }
}

class WakeReceiver : BroadcastReceiver() { override fun onReceive(c: Context, i: Intent) = Wake.run(c, this) }

class BootReceiver : BroadcastReceiver() { override fun onReceive(c: Context, i: Intent) { if (i.action != null) Wake.run(c, this) } }

class GuardJob : JobService() {
    override fun onStartJob(p: JobParameters): Boolean {
        if (engine.now() < engine.nextCheck + 60 && WatchService.alive) return false
        engine.check { jobFinished(p, false) }; if (!WatchService.alive) Wake.start(this)
        return true
    }
    override fun onStopJob(p: JobParameters) = true
}

class WatchService : Service() {
    companion object { @Volatile var alive = false }
    private var network: ConnectivityManager.NetworkCallback? = null

    override fun onBind(i: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate(); alive = true
        network = object : ConnectivityManager.NetworkCallback() { override fun onAvailable(n: Network) { if (engine.core.error != null) engine.check() } }
        getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(network!!)
    }

    override fun onStartCommand(i: Intent?, flags: Int, id: Int): Int {
        val n = Notifier.statusNote(this, engine.core, engine.nextCheck)
        val allowed = try {  // first: Android closes the app if this comes late
            if (Build.VERSION.SDK_INT >= 34) startForeground(Notifier.STATUS, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE) else startForeground(Notifier.STATUS, n)
            true
        } catch (e: IllegalStateException) {  // brought back by Android while it may not run like this. The check below still runs, and its alarm starts the service again.
            Log.w("ActionTrade", "service may not run now", e); false
        }
        Wake.guard(this); engine.check()
        if (!allowed) { alive = false; stopSelf() }
        return if (allowed) START_STICKY else START_NOT_STICKY
    }

    /** Swiped away from recent apps: some phones also kill the service, so ask to be woken straight away. */
    override fun onTaskRemoved(i: Intent?) { Wake.after(this, 5) }

    override fun onDestroy() {
        alive = false; network?.let { getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(it) }
        Wake.after(this, 5); super.onDestroy()
    }
}
