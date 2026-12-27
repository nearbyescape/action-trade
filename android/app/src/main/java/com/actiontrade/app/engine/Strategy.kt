package com.actiontrade.app.engine

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * The trading rule, the same as action_trade/strategy.py. ParityTest compares the two trade by trade.
 *
 * Signal: a candle closes beyond the last confirmed swing, in the direction of the higher-timeframe trend.
 * Trade: stop at the opposite swing, target exactly twice the risk (1:2).
 */
class Bars(val time: LongArray, val open: DoubleArray, val high: DoubleArray, val low: DoubleArray, val close: DoubleArray) {
    val size get() = time.size
    fun slice(a: Int, b: Int) = Bars(time.copyOfRange(a, b), open.copyOfRange(a, b), high.copyOfRange(a, b), low.copyOfRange(a, b), close.copyOfRange(a, b))
    fun before(t: Long) = slice(0, lower(time, t))
    fun from(t: Long) = slice(lower(time, t), size)
    operator fun plus(o: Bars) = Bars(time + o.time, open + o.open, high + o.high, low + o.low, close + o.close)
    fun filter(keep: (Long) -> Boolean): Bars {
        val i = time.indices.filter { keep(time[it]) }
        fun pick(a: DoubleArray) = DoubleArray(i.size) { a[i[it]] }
        return Bars(LongArray(i.size) { time[i[it]] }, pick(open), pick(high), pick(low), pick(close))
    }
}

data class Trade(
    val tf: String, val signal: Long, val time: Long, val side: Int, val entry: Double, val stop: Double, val target: Double,
    val riskPct: Double, val result: String, val reason: String = "", val exitTime: Long? = null, val exit: Double? = null, val r: Double? = null, val extra: Boolean = false,
)

data class Swing(val time: Long, val side: Int, val price: Double)
class Break(val i: Int, val side: Int, val stop: Double)
class Structure(val trend: IntArray, val breaks: List<Break>, val atr: DoubleArray, val high: Double, val low: Double, val highFresh: Boolean, val lowFresh: Boolean)

object Strategy {
    const val SWING = 3
    const val REWARD = 2.0
    const val MAX_RISK = 4.0
    val SECONDS = linkedMapOf("30m" to 1800, "1h" to 3600, "4h" to 14400, "1d" to 86400)
    val HIGHER = mapOf("30m" to listOf("4h", "1d"), "1h" to listOf("4h", "1d"), "4h" to listOf("1d"), "1d" to emptyList())

    /** Closed candles only. [now] is the time up to which prices are known. */
    fun resample(b: Bars, tf: String, now: Long): Bars {
        val sec = SECONDS.getValue(tf).toLong(); val n = b.size
        val t = LongArray(n); val o = DoubleArray(n); val h = DoubleArray(n); val l = DoubleArray(n); val c = DoubleArray(n); var k = -1
        for (i in 0 until n) {
            val s = Math.floorDiv(b.time[i], sec) * sec
            if (s + sec > now) break
            if (k < 0 || t[k] != s) { k++; t[k] = s; o[k] = b.open[i]; h[k] = b.high[i]; l[k] = b.low[i] } else { h[k] = max(h[k], b.high[i]); l[k] = min(l[k], b.low[i]) }
            c[k] = b.close[i]
        }
        return Bars(t, o, h, l, c).slice(0, k + 1)
    }

    fun structure(d: Bars): Structure {
        val n = d.size; val h = d.high; val l = d.low; val c = d.close; val win = 2 * SWING + 1
        val range = DoubleArray(n) { val p = if (it > 0) c[it - 1] else c[0]; max(h[it] - l[it], max(abs(h[it] - p), abs(l[it] - p))) }
        val atr = DoubleArray(n) { i -> if (i < 19) Double.NaN else { var s = 0.0; for (k in i - 19..i) s += range[k]; s / 20 } }
        var hi = Double.NaN; var lo = Double.NaN; var usedHi = true; var usedLo = true; var state = 0
        val trend = IntArray(n); val breaks = ArrayList<Break>()
        for (i in 0 until n) {
            if (c[i] > hi) {
                state = 1
                if (!usedHi && atr[i] > 0) breaks += Break(i, 1, if (lo < c[i]) lo else c[i] - 1.5 * atr[i])
                usedHi = true
            } else if (c[i] < lo) {
                state = -1
                if (!usedLo && atr[i] > 0) breaks += Break(i, -1, if (hi > c[i]) hi else c[i] + 1.5 * atr[i])
                usedLo = true
            }
            trend[i] = state
            if (i >= win - 1) {  // a swing is only known SWING candles later, so signals never repaint
                val m = i - SWING; var top = h[m]; var bot = l[m]
                for (k in i - win + 1..i) { top = max(top, h[k]); bot = min(bot, l[k]) }
                if (h[m] == top) { hi = h[m]; usedHi = c[i] > hi }
                if (l[m] == bot) { lo = l[m]; usedLo = c[i] < lo }
            }
        }
        return Structure(trend, breaks, atr, hi, lo, !usedHi, !usedLo)
    }

    fun swings(d: Bars): List<Swing> {
        val out = ArrayList<Swing>()
        for (m in SWING until d.size - SWING) {
            val w = m - SWING..m + SWING
            if (w.all { d.high[it] <= d.high[m] }) out += Swing(d.time[m], 1, d.high[m])
            if (w.all { d.low[it] >= d.low[m] }) out += Swing(d.time[m], -1, d.low[m])
        }
        return out
    }

    class Exit(val result: String, val at: Int, val price: Double, val r: Double)

    /** How a trade entered at candle [a] of [path] ended, or null while it is still open. */
    fun follow(path: Bars, a: Int, side: Int, entry: Double, stop: Double, target: Double, risk: Double, cost: Double, funding: Bars?, flatFunding: Double): Exit? {
        val h = path.high; val l = path.low; var j = a
        while (j < path.size && !(if (side > 0) l[j] <= stop || h[j] >= target else h[j] >= stop || l[j] <= target)) j++
        if (j >= path.size) return null
        val lost = if (side > 0) l[j] <= stop else h[j] >= stop  // stop first if both fall in one candle
        val exit = if (!lost) target else if (side > 0) min(path.open[j], stop) else max(path.open[j], stop)
        val hours = (path.time[j] - path.time[a]) / 3600.0
        var rate = flatFunding
        if (funding != null) { val x = lower(funding.time, path.time[a]); val y = upper(funding.time, path.time[j]); var sum = 0.0; for (k in x until y) sum += funding.close[k]; rate = if (y > x) sum / (y - x) else 0.0 }
        return Exit(if (lost) "loss" else "win", j, exit, (side * (exit - entry) - entry * (2 * cost + side * rate * 100 * hours / 8) / 1e4) / risk)
    }

    /**
     * Every signal in the trend direction, in order, with what happened to it.
     * [base] forms signals, [path] fills entries and exits. [second] also takes one more signal while a trade is open.
     */
    fun simulate(base: Bars, path: Bars, tf: String, cost: Double, cal: Calendar, funding: Bars?, flatFunding: Double, now: Long, second: Boolean): List<Trade> {
        val sec = SECONDS.getValue(tf); val d = resample(base, tf, now); val s = structure(d)
        val higher = HIGHER.getValue(tf).map { k -> val x = resample(base, k, now); Triple(x.time, SECONDS.getValue(k), structure(x).trend) }
        val o = path.open; val n = path.size; val out = ArrayList<Trade>()
        val busy = intArrayOf(-1, -1)  // where the main and the extra trade end
        for (b in s.breaks) {
            val close = d.time[b.i] + sec; val side = b.side
            if (higher.any { (t, size, trend) -> val k = upper(t, close - size) - 1; (if (k < 0) 0 else trend[k]) != side }) continue
            val a = lower(path.time, close); val pending = a >= n
            val entry = if (pending) d.close[b.i] else o[a]
            val risk = max((entry - b.stop) * side, 0.3 * s.atr[b.i])
            val stop = entry - side * risk; val target = entry + side * REWARD * risk
            val taken = BooleanArray(2) { if (pending) busy[it] >= n else a <= busy[it] }
            var extra = second && taken[0] && !taken[1]
            var reason = cal.blocked(close, sec) ?: if (taken[0] && !extra) "trade already open" else null
            if (reason == null && risk > MAX_RISK * s.atr[b.i]) reason = "stop too wide"
            // the web version marks extra before the width check, and clears it for skipped rows
            if (reason != null) extra = false
            val row = Trade(tf, close, if (pending) close else path.time[a], side, entry, stop, target, risk / entry * 100, if (reason != null) "skipped" else "pending", reason ?: "", extra = extra)
            if (reason != null || pending) { out += row; continue }
            val slot = if (extra) 1 else 0
            val e = follow(path, a, side, entry, stop, target, risk, cost, funding, flatFunding)
            if (e == null) { out += row.copy(result = "open"); busy[slot] = n; continue }
            out += row.copy(result = e.result, exitTime = path.time[e.at], exit = e.price, r = e.r); busy[slot] = e.at
        }
        return out
    }
}
