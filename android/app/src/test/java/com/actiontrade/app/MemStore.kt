package com.actiontrade.app

import com.actiontrade.app.engine.*
import org.json.JSONObject
import java.util.TreeMap

class MemStore : Store {
    val data = HashMap<String, TreeMap<Long, DoubleArray>>(); val signals = HashMap<String, Seen>(); val metas = HashMap<String, String>()
    override fun last(series: String) = data[series]?.lastEntry()?.key
    override fun put(series: String, bars: Bars) { val m = data.getOrPut(series) { TreeMap() }; for (i in 0 until bars.size) m[bars.time[i]] = doubleArrayOf(bars.open[i], bars.high[i], bars.low[i], bars.close[i]) }
    override fun bars(series: String): Bars {
        val m = data[series] ?: TreeMap(); val v = m.values.toList()
        fun c(k: Int) = DoubleArray(v.size) { v[it][k] }
        return Bars(m.keys.toLongArray(), c(0), c(1), c(2), c(3))
    }
    override fun prune(series: String, before: Long) { data[series]?.headMap(before)?.clear() }
    override fun cut(series: String, after: Long) { data[series]?.tailMap(after, false)?.clear() }
    override fun signals(symbol: String) = signals.filterKeys { it.startsWith("$symbol|") }.mapValues { (_, it) -> Seen(it.firstSeen, it.onTime, it.alerted, JSONObject(it.body.toString())) }
    override fun save(id: String, firstSeen: Long, onTime: Boolean, body: JSONObject, alerted: Int) { val old = signals[id]; signals[id] = Seen(old?.firstSeen ?: firstSeen, old?.onTime ?: onTime, maxOf(alerted, old?.alerted ?: 0), JSONObject(body.toString())) }
    override fun meta(key: String) = metas[key]
    override fun setMeta(key: String, value: String) { metas[key] = value }
}
