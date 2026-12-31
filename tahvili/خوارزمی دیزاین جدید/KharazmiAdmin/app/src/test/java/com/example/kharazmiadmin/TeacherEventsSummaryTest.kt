package com.example.kharazmiadmin

import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TeacherEventsSummaryTest {
    @Test fun readsAllMetricsWithoutCombiningTeacherAndInstituteAmounts() {
        val payload = """{"events_summary":{"active_classes":2,"completed_classes":4,
            "sessions_today":1,"sessions_week":5,"sessions_month":12,
            "teacher_unsettled_month":3000000001,"institute_unsettled_month":950000}}"""
        val response = Gson().fromJson(payload, TeacherTodaySummary::class.java)
        assertEquals(TeacherEventsSummary(2, 4, 1, 5, 12, 3000000001L, 950000L), response.eventsSummary)
    }

    @Test fun oldServerIsUnavailableNotSevenZeroes() {
        val response = Gson().fromJson("""{"week_summary":{"sessions_taught":4}}""", TeacherTodaySummary::class.java)
        assertNull(response.eventsSummary)
    }
}
