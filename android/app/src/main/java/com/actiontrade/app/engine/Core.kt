package com.actiontrade.app.engine

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId
import kotlin.math.max

class Quote(val price: Double, val change: Double?)
class Seen(val firstSeen: Long, val onTime: Boolean, val alerted: Int, val body: JSONObject)

/** Public Delta prices. No key, no orders. */
interface Feed {
    fun candles(symbol: String, resolution: String, start: Long, end: Long): Bars
    fun quote(symbol: String): Quote
}

interface Store {
    fun last(series: String): Long?
    fun put(series: String, bars: Bars)
    fun bars(series: String): Bars
    fun prune(series: String, before: Long)
    fun signal(id: String): Seen?
    fun save(id: String, firstSeen: Long, onTime: Boolean, body: JSONObject, alerted: Int)
    fun meta(key: String): String?
    fun setMeta(key: String, value: String)
}

class Market(val symbol: String, val name: String, val contract: Double, val unit: String, val listed: Long, val cost: Double, val funding: Double, val core: List<String>)

class Step(val tf: String, val side: Int, val price: Double, val stop: Double, val atr: Double, val state: String, val second: String?, val blocked: String?, val due: Long, val core: Boolean)
class Analysis(val now: Long, val trades: List<Trade>, val frames: Map<String, Bars>, val trend: Map<String, Int>, val steps: List<Step>)

sealed class Alert(val market: Market, val key: String)
class ReadyAlert(m: Market, val step: Step, val price: Double, val minutes: Int, val second: Boolean) : Alert(m, "ready|${m.symbol}|${step.tf}")
class TradeAlert(m: Market, val trade: Trade) : Alert(m, "trade|${m.symbol}|${trade.tf}|${trade.signal}")
class ResultAlert(m: Market, val trade: Trade) : Alert(m, "trade|${m.symbol}|${trade.tf}|${trade.signal}")
class ReadyOver(m: Market, val tf: String, val traded: Boolean) : Alert(m, "ready|${m.symbol}|$tf")

/** Everything the phone does apart from Android itself, so it can be tested on a computer. The rules follow action_trade/service.py. */
class Core(private val store: Store, private val feed: Feed, private val cal: Calendar, started: Long) {
    companion object {
        val MARKETS = listOf(
            Market("XAUTUSD", "Gold", 0.001, "oz", 1776422700, 1.5, 0.005, listOf("1h", "4h")),
            Market("SLVONUSD", "Silver", 0.1, "SLV token", 1772109205, 5.0, 0.01, emptyList()),
        )
        const val ON_TIME = 600
        const val STALE = 300
        const val KEEP_MINUTES = 14 * 86400L
        /** "Get ready": how far past the level, in average candle ranges, and in the last how many minutes. See research/ready.py. */
        class Ready(val beyond: Double, val minutes: Int, val chance: Int)
        val READY = mapOf("1h" to Ready(0.25, 30, 78), "4h" to Ready(0.20, 120, 82))
        const val READY_MIN = 3
        val IST: ZoneId = ZoneId.of("Asia/Kolkata")
    }

    val liveSince: Long = (store.meta("live_since") ?: started.toString().also { store.setMeta("live_since", it) }).toLong()
    @Volatile var view: JSONObject? = null; private set
    @Volatile var error: String? = null; private set
    private var failures = 0
    @Volatile var lastCheck = 0L; private set
    @Volatile var settings: JSONObject = defaults().also { d -> store.meta("settings")?.let { s -> JSONObject(s).let { o -> o.keys().forEach { k -> if (d.has(k)) d.put(k, o.get(k)) } } } }; private set
    private val done = HashMap<String, Pair<String, Analysis>>()
    private var quotes = HashMap<String, Quote>(); private var quoted = 0L

    private fun defaults() = JSONObject().put("mode", "active").put("risk", 1000.0).put("rate", 85.0).put("tests", false).put("ready", true).put("results", false)

    fun changeSettings(new: JSONObject): JSONObject {
        val s = JSONObject(settings.toString())
        for (k in new.keys()) if (s.has(k)) s.put(k, new.get(k))
        require(s.getString("mode") in listOf("focused", "active")) { "Unknown mode" }
        val risk = s.getDouble("risk"); val rate = s.getDouble("rate")
        require(risk > 0 && risk <= 1e8 && rate > 0 && rate <= 1e4) { "Risk and rate must be above zero" }
        for (k in listOf("tests", "ready", "results")) s.getBoolean(k)
        store.setMeta("settings", s.toString()); settings = s
        return s
    }

    val active get() = settings.getString("mode") == "active"

    // ---------- data ----------

    private fun sync(series: String, symbol: String, resolution: String, sec: Int, since: Long, wall: Long) {
        val last = store.last(series); var a = if (last != null) max(since, last - 7200) else since
        while (a < wall) {
            val b = minOf(a + sec * 1900L, wall)
            val got = feed.candles(symbol, resolution, a, b)
            store.put(series, got.filter { it + sec <= wall })  // Delta invents flat candles for the future, and sends unfinished ones
            a = b
        }
    }

    fun update(m: Market, wall: Long) {
        sync("${m.symbol}_30m", m.symbol, "30m", 1800, m.listed - 3600, wall)
        val minutes = "${m.symbol}_1m"
        sync(minutes, m.symbol, "1m", 60, max(m.listed - 3600, wall - if (store.last(minutes) == null) 129600 else KEEP_MINUTES), wall)
        store.prune(minutes, wall - KEEP_MINUTES)
        val f = "FUNDING:${m.symbol}"
        if ((store.last("${f}_1h") ?: 0) + 7200 <= wall) sync("${f}_1h", f, "1h", 3600, m.listed - 3600, wall)
    }

    /** True while a finished 30-minute candle has not arrived yet. */
    fun behind(wall: Long) = MARKETS.any { (store.last("${it.symbol}_30m") ?: 0) + 1800 < wall / 1800 * 1800 }

    // ---------- rule ----------

    fun analyse(m: Market): Analysis {
        val raw = store.bars("${m.symbol}_30m"); val fine = store.bars("${m.symbol}_1m")
        return analyse(m, raw, fine, store.bars("FUNDING:${m.symbol}_1h"))
    }

    fun analyse(m: Market, raw: Bars, fine: Bars, funding: Bars): Analysis {
        val end30 = raw.time.last() + 1800; val end1 = fine.time.last() + 60
        val now = if (end1 / 1800 * 1800 <= end30) end1 else end30  // never judge a candle before all of it has arrived
        // One-minute prices for recent days, half-hour prices before that. Start after any long gap.
        var g = fine.size - 1; while (g > 0 && fine.time[g] - fine.time[g - 1] <= 7200) g--
        val from = (fine.time[g] + 1799) / 1800 * 1800
        val path = raw.before(minOf(from, now)) + fine.from(from).before(now)
        val base = raw.before(now).filter { Calendar.open(it) }
        val trades = ArrayList<Trade>(); val frames = LinkedHashMap<String, Bars>()
        for (tf in Strategy.SECONDS.keys) {
            trades += Strategy.simulate(base, path, tf, m.cost, cal, funding, m.funding, now, tf in m.core)
            frames[tf] = Strategy.resample(base, tf, now)
        }
        val s = frames.mapValues { Strategy.structure(it.value) }; val trend = s.mapValues { it.value.trend.lastOrNull() ?: 0 }
        val steps = Strategy.SECONDS.map { (tf, sec) ->
            val need = Strategy.HIGHER.getValue(tf).map { trend.getValue(it) }; val x = s.getValue(tf)
            val side = if (need.isEmpty()) trend.getValue(tf) else if (need.toSet().size == 1) need[0] else 0
            val due = now / sec * sec + sec; val why = cal.blocked(due, sec)
            val open = trades.filter { it.tf == tf && it.result == "open" }
            val fresh = if (side > 0) x.highFresh else side < 0 && x.lowFresh
            val can = if (side == 0) "no trend" else if (!fresh) "waiting for swing" else if (why != null) "blocked" else "ready"
            val busy = open.any { !it.extra }
            Step(tf, side, if (side > 0) x.high else x.low, if (side > 0) x.low else x.high, x.atr.lastOrNull() ?: Double.NaN, if (busy) "trade open" else can,
                if (busy && tf in m.core && open.none { it.extra }) can else null, why, due, tf in m.core)
        }
        return Analysis(now, trades, frames, trend, steps)
    }

    // ---------- alerts ----------

    private fun wanted(m: Market, t: Trade) = (!t.extra || active) && (t.tf in m.core || settings.getBoolean("tests"))

    private fun canTrade(s: Step) = s.state == "ready" || (active && s.second == "ready")

    /** Freeze a signal's side, stop and target when first seen; only its outcome may change afterwards. */
    private fun record(m: Market, t: Trade, wall: Long, held: Boolean, alerts: MutableList<Alert>): JSONObject {
        val j = json(m, t); val id = j.getString("id")
        if (t.signal < liveSince) return j.put("source", "backtest")
        val seen = store.signal(id)
        if (seen == null) {
            if (held) return j.put("source", "missed")
            val onTime = wall - t.signal in -120..ON_TIME  // negative only if the phone clock was set back
            val send = onTime && t.result in listOf("pending", "open")
            store.save(id, wall, onTime, j, if (send) 1 else 0)
            if (send && wanted(m, t)) alerts += TradeAlert(m, t)
            return j.put("source", if (onTime) "live" else "missed")
        }
        val old = seen.body; val was = old.getString("result")
        if (was == "win" || was == "loss") return old.put("source", if (seen.onTime) "live" else "missed")
        if (was == "open") for (k in listOf("side", "entry", "stop", "target", "time")) j.put(k, old.get(k))
        if (was != "skipped" && was != t.result) store.save(id, seen.firstSeen, seen.onTime, j, seen.alerted)
        if (seen.alerted == 1 && t.result in listOf("win", "loss")) {
            store.save(id, seen.firstSeen, seen.onTime, j, 2)
            if (settings.getBoolean("results") && wanted(m, t)) alerts += ResultAlert(m, t)
        }
        return j.put("source", if (seen.onTime) "live" else "missed")
    }

    /** Gold only: that is what the chances were measured on. One warning for each candle. */
    private fun ready(m: Market, a: Analysis, price: Double?, wall: Long, traded: List<Trade>, alerts: MutableList<Alert>) {
        for (s in a.steps) {
            val rule = READY[s.tf] ?: continue; if (!s.core) continue
            val key = "ready_${m.symbol}_${s.tf}"; val told = store.meta(key)?.toLongOrNull() ?: 0L
            if (told in 1..wall && a.now >= told) {  // the candle we warned about has closed
                store.setMeta(key, "0"); alerts += ReadyOver(m, s.tf, traded.any { it.tf == s.tf && it.signal == told && it.result != "skipped" }); continue
            }
            val left = ((s.due - wall) / 60).toInt()
            if (!settings.getBoolean("ready") || price == null || told == s.due || !canTrade(s) || left < READY_MIN || left > rule.minutes || !(s.atr > 0)) continue
            if ((price - s.stop) * s.side > Strategy.MAX_RISK * s.atr) continue
            if ((price - s.price) * s.side >= rule.beyond * s.atr) { store.setMeta(key, s.due.toString()); alerts += ReadyAlert(m, s, price, left, s.state != "ready") }
        }
    }

    /** One full check: fetch prices, run the rule, update the record. Returns what to tell the user. */
    fun tick(wall: Long): List<Alert> {
        val alerts = ArrayList<Alert>()
        for (m in MARKETS) {
            update(m, wall)
            val key = "${store.last("${m.symbol}_1m")}/${store.last("${m.symbol}_30m")}"
            if (done[m.symbol]?.first != key) done[m.symbol] = key to analyse(m)
        }
        val now = MARKETS.minOf { done.getValue(it.symbol).second.now }
        val held = wall - now > STALE || wall > cal.coveredUntil
        prices(wall, true)
        val rows = ArrayList<JSONObject>()
        for (m in MARKETS) {
            val a = done.getValue(m.symbol).second
            for (t in a.trades) rows += record(m, t, wall, held, alerts)
            if (!held) ready(m, a, quotes[m.symbol]?.price, wall, a.trades, alerts)
        }
        rows.sortByDescending { it.getLong("signal") }
        val list = JSONArray(rows)
        view = JSONObject().put("rev", Integer.toHexString(list.toString().hashCode())).put("updated", wall).put("data_until", now).put("healthy", !held).put("live_since", liveSince)
            .put("status", status(wall)).put("calendar_until", cal.coveredText).put("alerts", true).put("events", events(wall)).put("trades", list)
            .put("markets", JSONArray(MARKETS.map { m -> market(m, done.getValue(m.symbol).second) }))
        error = null; failures = 0; lastCheck = wall
        return alerts
    }

    fun failed(why: String) { error = why; failures++ }

    /** When to look again: after every half-hour close, and every 5 minutes while a gold signal could be forming. */
    fun nextWake(wall: Long): Long {
        if (error != null) return wall + if (failures <= 10) 60 else 300
        if (view?.optBoolean("healthy") != true || behind(wall)) return wall + 60
        var next = (wall / 1800 + 1) * 1800 + 6
        for (m in MARKETS) for (s in done[m.symbol]?.second?.steps ?: continue) {
            val rule = READY[s.tf] ?: continue
            if (!s.core || !settings.getBoolean("ready") || !canTrade(s) || store.meta("ready_${m.symbol}_${s.tf}") == s.due.toString()) continue
            val t = max((wall / 300 + 1) * 300, s.due - rule.minutes * 60)
            if (t <= s.due - READY_MIN * 60) next = minOf(next, t)
        }
        return next
    }

    // ---------- what the screens show ----------

    @Synchronized fun prices(wall: Long, force: Boolean = false): JSONObject {
        if (force || wall - quoted > 4) {
            val q = HashMap<String, Quote>()
            for (m in MARKETS) q[m.symbol] = feed.quote(m.symbol)
            quotes = q; quoted = wall
        }
        return JSONObject().put("time", quoted).put("prices", JSONObject().also { o -> quotes.forEach { (s, q) -> o.put(s, JSONObject().put("price", q.price).put("change", q.change ?: JSONObject.NULL)) } })
    }

    fun price(symbol: String) = quotes[symbol]?.price

    fun steps(symbol: String) = done[symbol]?.second?.steps ?: emptyList()

    /** Contracts that risk the chosen amount. */
    fun contracts(m: Market, entry: Double, stop: Double): Int = (settings.getDouble("risk") / settings.getDouble("rate") / (Math.abs(entry - stop) * m.contract)).toInt()

    fun candles(symbol: String, tf: String): JSONObject? {
        val f = done[symbol]?.second?.frames?.get(tf) ?: return null; val b = f.slice(max(0, f.size - 500), f.size)
        return JSONObject().put("bars", JSONArray((0 until b.size).map { JSONObject().put("time", b.time[it]).put("open", b.open[it]).put("high", b.high[it]).put("low", b.low[it]).put("close", b.close[it]) }))
            .put("swings", JSONArray(Strategy.swings(b).map { JSONObject().put("time", it.time).put("side", it.side).put("price", it.price) }))
    }

    private fun num(x: Double?, n: Int = 4): Any = if (x == null || x.isNaN()) JSONObject.NULL else { val p = Math.pow(10.0, n.toDouble()); Math.round(x * p) / p }

    private fun json(m: Market, t: Trade) = JSONObject().put("id", "${m.symbol}|${t.tf}|${t.signal}").put("symbol", m.symbol).put("metal", m.name).put("tf", t.tf).put("core", t.tf in m.core)
        .put("signal", t.signal).put("time", t.time).put("side", if (t.side > 0) "BUY" else "SELL").put("entry", num(t.entry)).put("stop", num(t.stop)).put("target", num(t.target))
        .put("result", t.result).put("reason", t.reason).put("exit_time", t.exitTime ?: JSONObject.NULL).put("exit", num(t.exit)).put("R", num(t.r, 3)).put("extra", t.extra).put("risk_pct", num(t.riskPct, 2))

    private fun market(m: Market, a: Analysis): JSONObject {
        val side = mapOf(1 to "BUY", -1 to "SELL"); val word = mapOf(1 to "up", -1 to "down", 0 to "none"); val q = quotes[m.symbol]
        return JSONObject().put("symbol", m.symbol).put("name", m.name).put("contract", m.contract).put("unit", m.unit).put("price", num(q?.price)).put("change", num(q?.change, 2))
            .put("trend", JSONObject().also { o -> a.trend.forEach { (k, v) -> o.put(k, word[v]) } })
            .put("steps", JSONArray(a.steps.map { s -> JSONObject().put("tf", s.tf).put("side", side[s.side] ?: JSONObject.NULL).put("price", if (s.side == 0) JSONObject.NULL else num(s.price)).put("stop", if (s.side == 0) JSONObject.NULL else num(s.stop))
                .put("state", s.state).put("second", s.second ?: JSONObject.NULL).put("blocked", s.blocked ?: JSONObject.NULL).put("next_close", s.due).put("core", s.core) }))
    }

    /** Whether 1h signals are allowed now, and when that next changes. */
    private fun status(wall: Long): JSONObject {
        val first = (wall / 3600 + 1) * 3600; val why = (0 until 192).map { cal.blocked(first + it * 3600L, 3600) }
        val change = why.indexOfFirst { (it == null) != (why[0] == null) }
        val name = if (why[0] == "holiday") Holidays.names[Calendar.ny(first - 1).toLocalDate()] ?: "Holiday" else why[0]
        return JSONObject().put("open", why[0] == null).put("reason", name ?: JSONObject.NULL).put("changes", if (change < 0) JSONObject.NULL else first + change * 3600L)
    }

    private fun events(wall: Long): JSONArray {
        val end = wall + 45 * 86400L
        val rows = cal.events.filter { it.time in wall..end }.map { Triple(it.time, it.name, "news") } +
            Holidays.names.map { (d, n) -> Triple(d.atStartOfDay(NEW_YORK).toEpochSecond(), n, "holiday") }.filter { it.first in wall - 86400..end }
        return JSONArray(rows.sortedBy { it.first }.map { JSONObject().put("time", it.first).put("name", it.second).put("kind", it.third) })
    }

    fun clock(t: Long): String = Instant.ofEpochSecond(t).atZone(IST).let { "%02d:%02d".format(it.hour, it.minute) }
}
