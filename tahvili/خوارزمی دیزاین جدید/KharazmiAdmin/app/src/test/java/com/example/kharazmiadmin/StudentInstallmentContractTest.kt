package com.example.kharazmiadmin

import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class StudentInstallmentContractTest {
    private val gson = Gson()

    @Test fun oldPayloadRemainsReadableWithoutPaymentFields() {
        val item = gson.fromJson("""{"id":1,"course_title":"Math","amount":100,"due_date":"1405/01/01","is_paid":false,"paid_at":"---"}""", StudentInstallmentItem::class.java)
        assertNull(item.paidAmount)
        assertNull(item.remaining)
    }

    @Test fun partialPaymentFieldsAreRead() {
        val item = gson.fromJson("""{"id":1,"course_title":"Math","amount":100,"due_date":"1405/01/01","is_paid":false,"paid_at":"---","paid_amount":30,"remaining":70}""", StudentInstallmentItem::class.java)
        assertEquals(30L, item.paidAmount)
        assertEquals(70L, item.remaining)
    }
}
