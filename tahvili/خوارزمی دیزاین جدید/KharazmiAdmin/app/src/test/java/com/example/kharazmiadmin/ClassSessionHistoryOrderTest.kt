package com.example.kharazmiadmin

import org.junit.Assert.assertEquals
import org.junit.Test

class ClassSessionHistoryOrderTest {
    @Test
    fun newestDateWinsEvenWhenAnOlderSessionWasRegisteredLater() {
        val first = session("1405/9/27")
        val newest = session("۱۴۰۵/۰۹/۲۹")
        val backfilled = session("1405-09-28")
        val input = listOf(first, newest, backfilled)

        assertEquals(listOf(IndexedValue(1, newest), IndexedValue(2, backfilled), IndexedValue(0, first)),
            classSessionsNewestFirst(input))
        assertEquals(listOf(first, newest, backfilled), input)
    }

    @Test
    fun sameDayUsesStartTimeThenReversesRegistrationOrderAndKeepsUnknownDatesLast() {
        val morning = session("1405/09/27", "9:30")
        val evening = session("2026-12-18", "۱۷:۰۵")
        val eveningLaterRegistration = session("1405/09/27", "17:05:00")
        val unknownTime = session("1405/09/27", "25:00")
        val unknownDate = session("unknown", "23:59")

        assertEquals(listOf(2, 1, 0, 3, 4), classSessionsNewestFirst(
            listOf(morning, evening, eveningLaterRegistration, unknownTime, unknownDate)).map { it.index })
        assertEquals(emptyList<IndexedValue<ClassSessionHistory>>(), classSessionsNewestFirst(emptyList()))
    }

    private fun session(date: String, time: String = "") = ClassSessionHistory(date, 1, 0, start_time = time)
}
