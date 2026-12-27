package com.actiontrade.app.engine

import java.time.DayOfWeek
import java.time.Instant
import java.time.LocalDate
import java.time.LocalTime
import java.time.ZoneId
import java.time.ZonedDateTime
import java.time.temporal.TemporalAdjusters

/** Trading hours, holidays and scheduled news. Must stay the same as action_trade/strategy.py and calendars.py. */
val NEW_YORK: ZoneId = ZoneId.of("America/New_York")

data class Event(val time: Long, val name: String)

object Holidays {
    private fun easter(y: Int): LocalDate {
        val a = y % 19; val b = y / 100; val c = y % 100
        val h = (19 * a + b - b / 4 - (b - (b + 8) / 25 + 1) / 3 + 15) % 30
        val l = (32 + 2 * (b % 4) + 2 * (c / 4) - h - c % 4) % 7
        val m = (a + 11 * h + 22 * l) / 451
        return LocalDate.of(y, (h + l - 7 * m + 114) / 31, (h + l - 7 * m + 114) % 31 + 1)
    }

    fun nth(y: Int, m: Int, day: DayOfWeek, n: Int): LocalDate = LocalDate.of(y, m, 1).with(TemporalAdjusters.dayOfWeekInMonth(n, day))

    /** COMEX closures and shortened days, all treated as closed. */
    private fun of(y: Int): Map<LocalDate, String> {
        val out = LinkedHashMap<LocalDate, String>()
        val fixed = mutableListOf(LocalDate.of(y, 1, 1) to "New Year's Day", LocalDate.of(y, 7, 4) to "Independence Day", LocalDate.of(y, 12, 25) to "Christmas Day")
        if (y >= 2022) fixed += LocalDate.of(y, 6, 19) to "Juneteenth"
        for ((d, name) in fixed) {
            out[d] = name
            val moved = when (d.dayOfWeek) { DayOfWeek.SATURDAY -> d.minusDays(1); DayOfWeek.SUNDAY -> d.plusDays(1); else -> d }
            if (moved !in out) out[moved] = "$name (observed)"
        }
        val thanks = nth(y, 11, DayOfWeek.THURSDAY, 4)
        out[nth(y, 1, DayOfWeek.MONDAY, 3)] = "Martin Luther King Jr. Day"
        out[nth(y, 2, DayOfWeek.MONDAY, 3)] = "Presidents' Day"
        out[easter(y).minusDays(2)] = "Good Friday"
        out[LocalDate.of(y, 5, 31).with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY))] = "Memorial Day"
        out[nth(y, 9, DayOfWeek.MONDAY, 1)] = "Labor Day"
        out[thanks] = "Thanksgiving"
        out[thanks.plusDays(1)] = "Day after Thanksgiving"
        if (LocalDate.of(y, 12, 24) !in out) out[LocalDate.of(y, 12, 24)] = "Christmas Eve"
        return out
    }

    val names: Map<LocalDate, String> = HashMap<LocalDate, String>().apply { for (y in 2020..2028) putAll(of(y)) }
    operator fun contains(d: LocalDate) = d in names
}

/** Release dates from action_trade/calendar.json. */
class Dates(val fed: List<String>, val gdpPce: List<String>, val cpi: List<String>, val jobs: List<String>, val exactFrom: Int, val coveredUntil: String)

class Calendar(private val dates: Dates) {
    val events: List<Event> = build()
    private val times = LongArray(events.size) { events[it].time }
    val coveredUntil: Long = LocalDate.parse(dates.coveredUntil).atStartOfDay(ZoneId.of("UTC")).toEpochSecond()
    val coveredText get() = dates.coveredUntil

    private fun build(): List<Event> {
        val day = LinkedHashMap<Pair<LocalDate, LocalTime>, LinkedHashSet<String>>()
        val morning = LocalTime.of(8, 30)
        fun add(d: LocalDate, t: LocalTime, name: String) { day.getOrPut(d to t) { LinkedHashSet() } += name }
        dates.gdpPce.forEach { add(LocalDate.parse(it), morning, "GDP / PCE inflation") }
        dates.cpi.forEach { add(LocalDate.parse(it), morning, "CPI inflation") }
        dates.jobs.forEach { add(LocalDate.parse(it), morning, "US jobs report") }
        for (y in 2020 until dates.exactFrom) for (m in 1..12) {  // the usual days, before exact dates begin
            val f = Holidays.nth(y, m, DayOfWeek.FRIDAY, 1)
            add(f, morning, "US jobs report")
            if (f in Holidays) add(f.minusDays(1), morning, "US jobs report")
            for (k in 10..15) add(LocalDate.of(y, m, k), morning, "Usual CPI day")
        }
        dates.fed.forEach { add(LocalDate.parse(it), LocalTime.of(14, 0), "Fed decision") }
        return day.map { (k, names) -> Event(ZonedDateTime.of(k.first, k.second, NEW_YORK).toEpochSecond(), names.joinToString(" + ")) }.sortedBy { it.time }
    }

    /** Why a signal on the candle that closes at [close] must be ignored, or null if it counts. */
    fun blocked(close: Long, sec: Int): String? {
        val e = ny(close)
        if (sec == 86400) return when {
            e.dayOfWeek == DayOfWeek.SATURDAY || e.dayOfWeek == DayOfWeek.SUNDAY -> "weekend"
            e.toLocalDate() in Holidays -> "holiday"
            else -> null
        }
        val s = ny(close - sec); val last = ny(close - 1); val h = hour(e)
        if (shut(s) || shut(last) || (e.dayOfWeek == DayOfWeek.FRIDAY && h >= 15) || (e.dayOfWeek == DayOfWeek.SUNDAY && h < 19)) return "weekend"
        if (last.toLocalDate() in Holidays || s.toLocalDate() in Holidays) return "holiday"
        if (h >= 17 && h < 18) return "daily break"
        val a = lower(times, close - sec - 3600)
        return if (a < times.size && times[a] <= close + maxOf(7200, sec)) "news" else null
    }

    companion object {
        fun ny(t: Long): ZonedDateTime = Instant.ofEpochSecond(t).atZone(NEW_YORK)
        private fun hour(t: ZonedDateTime) = t.hour + t.minute / 60.0

        /** Weekend closure in New York: Friday 17:00 to Sunday 18:00. */
        private fun shut(t: ZonedDateTime): Boolean {
            val h = hour(t)
            return t.dayOfWeek == DayOfWeek.SATURDAY || (t.dayOfWeek == DayOfWeek.FRIDAY && h >= 17) || (t.dayOfWeek == DayOfWeek.SUNDAY && h < 18)
        }

        /** Whether a candle that starts at [t] belongs to the open market. Sessions start at 18:00 the evening before. */
        fun open(t: Long): Boolean {
            val e = ny(t); val h = hour(e)
            return !shut(e) && !(h >= 17 && h < 18) && e.plusHours(6).toLocalDate() !in Holidays
        }
    }
}

/** First index whose value is at or after [x]. */
fun lower(a: LongArray, x: Long): Int { var lo = 0; var hi = a.size; while (lo < hi) { val m = (lo + hi) ushr 1; if (a[m] < x) lo = m + 1 else hi = m }; return lo }

/** First index whose value is after [x]. */
fun upper(a: LongArray, x: Long): Int = lower(a, x + 1)
