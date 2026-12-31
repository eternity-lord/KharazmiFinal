package com.example.kharazmiadmin

import org.junit.Assert.*
import org.junit.Test

class AttendanceSessionStatusTest {
    @Test fun onlyANewNumberedSessionForTodayAllowsNewSubmission() {
        val next = AttendanceSessionStatus("new", "1405/10/10", true, 8, null)
        assertTrue(next.canSubmitNew)
        assertFalse(next.copy(number = null).canSubmitNew)
        assertFalse(next.copy(is_today = false).canSubmitNew)
        assertFalse(next.copy(date = "").canSubmitNew)
        assertFalse(next.copy(kind = "registered").canSubmitNew)
        assertFalse(next.copy(kind = "edit").canSubmitNew)
    }

    @Test fun directEditUsesTheActualSessionCodeNotTheDisplayedNumber() {
        val posted = AttendanceSessionStatus("registered", "1405/10/10", true, 8, 5008)
        assertEquals(5008, posted.editCode)
        assertNull(posted.copy(session_code = null).editCode)
        assertNull(posted.copy(kind = "new").editCode)
    }
}
