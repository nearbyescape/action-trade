package com.actiontrade.app

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.os.UserManager
import com.actiontrade.app.engine.Bars
import com.actiontrade.app.engine.Seen
import com.actiontrade.app.engine.Store
import org.json.JSONObject

/** Kept where the app can read it straight after a restart, before the phone is unlocked. It holds prices and paper trades, nothing private. */
class SqlStore(c: Context) : SQLiteOpenHelper(place(c), NAME, null, 1), Store {
    private companion object {
        const val NAME = "market.db"
        fun place(c: Context): Context = c.createDeviceProtectedStorageContext().also { d ->
            if (!d.getDatabasePath(NAME).exists() && c.getSystemService(UserManager::class.java).isUserUnlocked && c.getDatabasePath(NAME).exists()) d.moveDatabaseFrom(c, NAME)  // from version 1.0
        }
    }

    init { setWriteAheadLoggingEnabled(true) }

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("CREATE TABLE candles(series TEXT, time INTEGER, open REAL, high REAL, low REAL, close REAL, PRIMARY KEY(series, time)) WITHOUT ROWID")
        db.execSQL("CREATE TABLE signals(id TEXT PRIMARY KEY, first_seen INTEGER, on_time INTEGER, alerted INTEGER, body TEXT)")
        db.execSQL("CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT)")
    }

    override fun onUpgrade(db: SQLiteDatabase, old: Int, new: Int) = Unit

    override fun last(series: String): Long? = readableDatabase.rawQuery("SELECT max(time) FROM candles WHERE series=?", arrayOf(series)).use { if (it.moveToFirst() && !it.isNull(0)) it.getLong(0) else null }

    override fun put(series: String, bars: Bars) {
        val db = writableDatabase; db.beginTransaction()
        try {
            db.compileStatement("INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?)").use { s ->
                for (i in 0 until bars.size) { s.bindString(1, series); s.bindLong(2, bars.time[i]); s.bindDouble(3, bars.open[i]); s.bindDouble(4, bars.high[i]); s.bindDouble(5, bars.low[i]); s.bindDouble(6, bars.close[i]); s.executeInsert() }
            }
            db.setTransactionSuccessful()
        } finally { db.endTransaction() }
    }

    override fun bars(series: String): Bars = readableDatabase.rawQuery("SELECT time, open, high, low, close FROM candles WHERE series=? ORDER BY time", arrayOf(series)).use { q ->
        val n = q.count; val t = LongArray(n); val v = Array(4) { DoubleArray(n) }; var i = 0
        while (q.moveToNext()) { t[i] = q.getLong(0); for (k in 0..3) v[k][i] = q.getDouble(k + 1); i++ }
        Bars(t, v[0], v[1], v[2], v[3])
    }

    override fun prune(series: String, before: Long) { writableDatabase.delete("candles", "series=? AND time<?", arrayOf(series, "$before")) }

    override fun cut(series: String, after: Long) { writableDatabase.delete("candles", "series=? AND time>?", arrayOf(series, "$after")) }

    override fun signals(symbol: String): Map<String, Seen> = readableDatabase.rawQuery("SELECT id, first_seen, on_time, alerted, body FROM signals WHERE id LIKE ?", arrayOf("$symbol|%")).use { q ->
        val out = HashMap<String, Seen>(); while (q.moveToNext()) out[q.getString(0)] = Seen(q.getLong(1), q.getInt(2) == 1, q.getInt(3), JSONObject(q.getString(4))); out
    }

    override fun save(id: String, firstSeen: Long, onTime: Boolean, body: JSONObject, alerted: Int) {
        val db = writableDatabase
        db.execSQL("INSERT OR IGNORE INTO signals VALUES(?,?,?,?,?)", arrayOf<Any>(id, firstSeen, if (onTime) 1 else 0, alerted, body.toString()))
        db.execSQL("UPDATE signals SET body=?, alerted=max(alerted, ?) WHERE id=?", arrayOf<Any>(body.toString(), alerted, id))
    }

    override fun meta(key: String): String? = readableDatabase.rawQuery("SELECT value FROM meta WHERE key=?", arrayOf(key)).use { if (it.moveToFirst()) it.getString(0) else null }
    override fun setMeta(key: String, value: String) = writableDatabase.execSQL("INSERT OR REPLACE INTO meta VALUES(?,?)", arrayOf(key, value))
}
