package com.example.kharazmiadmin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class PhoneSmsPlanTest {
    @Test fun normalizesIranianNumbersWithoutAllowingMultipleRecipients() {
        for (raw in listOf("۰۹۱۲۳۴۵۶۷۸۹", "+98 (912) 345-6789", "00989123456789", "٠٩١٢٣٤٥٦٧٨٩")) {
            assertEquals("09123456789", PhoneSmsPlan.normalize(raw))
        }
        for (raw in listOf(null, "", "02123456789", "09123456789;09912345678", "09123456789?body=test")) {
            assertNull(PhoneSmsPlan.normalize(raw))
        }
    }

    @Test fun suppressesOnlyIdenticalDraftsAndKeepsDifferentMessagesForSharedNumber() {
        val first = PhoneSmsDraft("student:1", "نام بلند خانوادگی Amini نژاد", "09123456789", "متن یک")
        val duplicate = first.copy(key = "student:2", phone = "+989123456789")
        val distinct = first.copy(key = "student:3", text = "متن دیگر")
        val missing = first.copy(key = "student:4", phone = null)
        assertEquals(listOf(first, distinct), PhoneSmsPlan.prepare(listOf(first, duplicate, distinct, missing)))
        assertEquals(emptyList<PhoneSmsDraft>(), PhoneSmsPlan.prepare(listOf(missing)))
    }
}
