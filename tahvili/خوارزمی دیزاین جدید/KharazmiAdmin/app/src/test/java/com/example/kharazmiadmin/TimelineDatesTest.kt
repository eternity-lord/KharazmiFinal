package com.example.kharazmiadmin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TimelineDatesTest {
    @Test fun `Gregorian timestamp is rendered with Jalali date and Persian clock`() {
        assertEquals("۱۴۰۴/۰۱/۰۱ · ۰۹:۰۵", TimelineDates.displayStamp("2025-03-21 09:05"))
        assertEquals("۱۴۰۳/۱۲/۳۰", TimelineDates.displayStamp("2025-03-20"))
        assertEquals("۱۴۰۴/۰۷/۰۱", TimelineDates.displayStamp("۱۴۰۴/۰۷/۰۱"))
    }

    @Test fun `mixed timeline text localizes dates and numerals without rewriting labels`() {
        assertEquals("سررسید: ۱۴۰۴/۰۱/۰۱ — ۱۱۰۰ تومان", TimelineDates.displayText("سررسید: 2025-03-21 — 1100 تومان"))
        assertEquals("زمان: نامشخص", TimelineDates.displayText("زمان: نامشخص"))
        assertNull(TimelineDates.displayStamp(""))
        assertNull(TimelineDates.displayStamp("2025-02-31"))
    }
}
