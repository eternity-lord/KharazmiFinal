package com.example.kharazmiadmin

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class ClassInvoiceSelectionTest {
    @Test fun ranksPayableDebtAndKeepsSettledStudentsSelectable() {
        val settled = row(1, payable = 0)
        val first = row(3, payable = 300_000L)
        val tied = row(4, payable = 300_000L)
        val ranked = ClassInvoiceSelection.rank(listOf(settled, tied, row(0, payable = Long.MAX_VALUE), first))
        assertEquals(listOf(3, 4, 1), ranked.map { it.enrollment_id })
        assertEquals(first, ClassInvoiceSelection.default(ranked, null))
        assertEquals(settled, ClassInvoiceSelection.default(ranked, 1))
        assertEquals(first, ClassInvoiceSelection.default(ranked, 99))
        assertEquals(settled, ClassInvoiceSelection.default(listOf(settled), null))
        assertNull(ClassInvoiceSelection.default(emptyList(), null))
    }

    @Test fun legacyDebtDoesNotDoubleCountContractAndSessionSharesOrOverflow() {
        assertEquals(150_000L, ClassInvoiceSelection.due(row(1, debt = 150_000, teacher = 50_000, institute = 30_000)))
        assertEquals(80_000L, ClassInvoiceSelection.due(row(1, debt = 10_000, teacher = 50_000, institute = 30_000)))
        assertEquals(Long.MAX_VALUE, ClassInvoiceSelection.due(row(1, teacher = Long.MAX_VALUE, institute = 10)))
    }

    @Test fun keepsBothWalletAmountsAndDerivesTheLegacyContractRemainder() {
        val current = row(1, payable = 150_000, teacher = 50_000, institute = 30_000)
            .copy(payable_teacher = 50_000L, payable_institute = 100_000L)
        assertEquals(50_000L to 100_000L, ClassInvoiceSelection.shares(current))
        assertEquals(50_000L to 100_000L, ClassInvoiceSelection.shares(current.copy(payable_institute = null)))
        assertEquals(50_000L to 100_000L, ClassInvoiceSelection.shares(row(1, debt = 150_000, teacher = 50_000, institute = 30_000)))
        assertEquals(0L to 0L, ClassInvoiceSelection.shares(row(1, payable = 0)))
    }

    @Test fun refusesAnotherClassAnotherEnrollmentAndUnassignedStatus() {
        val fresh = StudentClassStatus(0L, 0L, 0L, 0L, 0L, course_id = 1, enrollment_id = 8)
        assertTrue(ClassInvoiceSelection.matches(fresh, 1, 8))
        assertFalse(ClassInvoiceSelection.matches(fresh, 2, 8))
        assertFalse(ClassInvoiceSelection.matches(fresh, 1, 9))
        assertFalse(ClassInvoiceSelection.matches(fresh.copy(enrollment_id = null), 1, 8))
        assertFalse(ClassInvoiceSelection.matches(fresh.copy(is_unassigned = true), 1, 8))
    }

    private fun row(id: Int, payable: Long? = null, debt: Long = 0, teacher: Long = 0, institute: Long = 0) =
        StudentFullItem(student_id = id, student_name = "شاگرد $id", national_code = "", mobile = "",
            total_tuition = 0, paid = 0, debt = debt, debt_teacher = teacher, debt_institute = institute,
            present_count = 0, absent_count = 0, total_sessions = 0, attendance_rate = 0.0,
            is_suspended = false, enrollment_id = id, payable_balance = payable)
}
