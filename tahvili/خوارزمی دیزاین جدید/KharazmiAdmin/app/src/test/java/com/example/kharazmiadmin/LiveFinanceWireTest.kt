package com.example.kharazmiadmin

import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory

/** Real Retrofit/Gson requests against the paired FastAPI variant and a disposable DB. */
class LiveFinanceWireTest {
    @Test
    fun attendancePaymentCreditTransferAndPartialRefundReconcile() = runBlocking {
        val url = System.getenv("KHARAZMI_WIRE_URL")
        if (System.getenv("GITHUB_ACTIONS") == "true") {
            checkNotNull(url) { "CI must start the paired FastAPI server" }
        }
        assumeTrue("Start the loopback contract runner to enable this test", url != null)
        val admin = retrofit(requireNotNull(url), "wallet-admin-token")
        val student = retrofit(url, "wire-demo-student").create(ClassCreditApi::class.java)
        val attendance = admin.create(AttendanceSubmitApi::class.java)
        val payment = admin.create(NewInvoiceApi::class.java)
        val credit = admin.create(ClassCreditApi::class.java)
        val profile = admin.create(ProfileApi::class.java)
        val receipts = admin.create(ReceiptDetailsApi::class.java)
        val reports = admin.create(ClassDetailApi::class.java)

        val session = attendance.submitSession(SessionSubmitData(1, "1405/06/10", listOf(SessionItem(101, "Late"))))
        assertNotNull(session.session_id)
        assertEquals(1, session.details.present_count)
        val sourceRoster = reports.getClassStudentsFull(1)
        assertEquals(1, sourceRoster.course_info.id)
        val ranked = ClassInvoiceSelection.rank(sourceRoster.students)
        assertEquals(listOf(101, 102), ranked.map { it.student_id })
        assertEquals(listOf(140_000L, 80_000L), ranked.map { it.payable_balance })
        assertEquals(listOf(100_000L to 40_000L, 0L to 80_000L), ranked.map(ClassInvoiceSelection::shares))
        val chosen = requireNotNull(ClassInvoiceSelection.default(ranked, null))
        val fresh = payment.getStudentClassStatus(chosen.student_id, 1, null)
        assertTrue(ClassInvoiceSelection.matches(fresh, 1, chosen.enrollment_id))
        assertEquals(100_000L, fresh.payable_teacher)
        assertEquals(40_000L, fresh.payable_institute)
        val paymentRequest = FinanceSubmitData(101, 190_000L, "both", "آزمون قرارداد", "نقدی", "1405/06/11",
            amount_teacher = 150_000L, amount_institute = 40_000L, enrollment_id = chosen.enrollment_id,
            idempotency_key = "wire-demo-payment", payment_method_teacher = "کارت‌خوان")
        val paid = payment.submitPayment(paymentRequest)
        assertEquals(50_000L, paid.new_balance_teacher)
        assertEquals(0L, paid.new_balance_institute)
        val receipt = requireNotNull(paid.receipt_ids).map { receipts.getReceiptDetails(it.toLong()) }
            .single { it.target_wallet == "teacher" }
        val receiptId = receipt.transaction_id
        assertEquals(150_000L, receipt.amount)
        assertEquals("کارت‌خوان", receipt.payment_method)
        assertEquals(0L, profile.getStudentClassFinance(101, 1).payable_balance)
        assertEquals(50_000L, payment.getStudentClassStatus(101, 1, null).credit_balance)
        val updatedRoster = ClassInvoiceSelection.rank(reports.getClassStudentsFull(1).students)
        assertEquals(listOf(102, 101), updatedRoster.map { it.student_id })
        assertEquals(listOf(80_000L, 0L), updatedRoster.map { ClassInvoiceSelection.due(it) })
        val initial = credit.options(1)
        assertEquals("کلاس تست", initial.source_title)
        assertEquals("معلم تست", initial.teacher_name)
        assertEquals(receiptId, requireNotNull(initial.refund_offers).single().receipt_id)
        assertEquals(50_000L, initial.refund_offers.single().max_amount)
        assertTrue(initial.offers.isEmpty())
        assertTrue(requireNotNull(initial.refunds).isEmpty())
        expectStatus(403) { student.options(1) }
        val unauthenticated = retrofit(url, null).create(ClassCreditApi::class.java)
        expectStatus(401) { unauthenticated.options(1) }

        attendance.submitSession(SessionSubmitData(2, "1405/06/12", listOf(SessionItem(101, "Present"))))
        val offer = credit.options(1).offers.single()
        assertEquals(2, offer.destination_enrollment_id)
        assertEquals(50_000L, offer.max_amount)
        val moveRequest = ClassCreditDecision(receiptId, 2, 20_000L, "انتقال آزمایشی", "wire-demo-transfer")
        val moved = credit.approve(moveRequest)
        assertEquals(moved.id, credit.approve(moveRequest).id)
        assertEquals(20_000L, moved.amount)
        assertEquals(30_000L, profile.getStudentClassFinance(101, 2).debt_teacher)
        assertNotNull(credit.revoke(moved.id, ClassCreditReason("لغو آزمایشی")).revoked_at)
        assertEquals(50_000L, profile.getStudentClassFinance(101, 2).debt_teacher)
        payment.submitPayment(paymentRequest.copy(amount = 90_000L, amount_teacher = 50_000L, enrollment_id = 2,
            idempotency_key = "wire-demo-payment-destination", date = "1405/06/12"))
        assertEquals(0L, profile.getStudentClassFinance(101, 2).payable_balance)

        val refund = ClassCreditRefundDecision(receiptId, 20_000L, "استرداد آزمایشی", "wire-demo-refund")
        expectStatus(403) { student.refund(refund) }
        expectStatus(422) { credit.refund(refund.copy(amount = 0)) }
        expectStatus(409) { credit.refund(refund.copy(amount = 50_001)) }
        val result = credit.refund(refund)
        assertTrue(result.refund_transaction_id > 0)
        assertEquals(result, credit.refund(refund))
        expectStatus(409) { credit.refund(refund.copy(reason = "کلید تکراری با دلیل متفاوت")) }
        val after = credit.options(1)
        assertEquals(30_000L, requireNotNull(after.refund_offers).single().max_amount)
        val refundHistory = requireNotNull(after.refunds).single()
        assertEquals(130_000L, refundHistory.remaining_amount)
        assertEquals(refund.reason, refundHistory.reason)
        assertEquals(result.refund_transaction_id, refundHistory.refund_transaction_id)
        assertEquals(-20_000L, receipts.getReceiptDetails(result.refund_transaction_id.toLong()).amount)
        assertEquals(150_000L, receipts.getReceiptDetails(receiptId.toLong()).amount)
        assertTrue(payment.submitPayment(paymentRequest).duplicate)
        val active = profile.getStudentClassFinance(101, 1)
        assertEquals(1, active.sessions_present)
        assertEquals(1, active.sessions_paid)
        assertEquals(0L, active.payable_balance)
        assertEquals(150_000L, active.transactions.single { it.id == receiptId }.amount)

        admin.create(InvoiceApi::class.java).deleteEnrollment(1)
        val archived = requireNotNull(profile.getFullStudentProfile(101).archived_class_credits).single()
        assertEquals(1, archived.enrollment_id)
        assertEquals(30_000L, archived.teacher)
        credit.refund(refund.copy(amount = 30_000L, operation_key = "wire-demo-archived-refund"))
        val final = credit.options(1)
        assertTrue(requireNotNull(final.refund_offers).isEmpty())
        assertEquals(listOf(30_000L, 20_000L), requireNotNull(final.refunds).map { it.amount })
        val collections = requireNotNull(reports.getClassReport(1).info.collections)
        assertEquals(190_000L, collections.received)
        assertEquals(50_000L, collections.refunded)
        assertEquals(140_000L, collections.net_received)
        assertEquals(140_000L, collections.applied_to_sessions)
        assertEquals(0L, collections.unused_credit)

        // Continue issuing receipts in the same class after switching to the other roster row.
        val next = reports.getClassStudentsFull(1).students.single()
        assertEquals(102, next.student_id)
        assertEquals(0L to 80_000L, ClassInvoiceSelection.shares(next))
        val nextStatus = payment.getStudentClassStatus(next.student_id, 1, null)
        assertTrue(ClassInvoiceSelection.matches(nextStatus, 1, next.enrollment_id))
        val second = payment.submitPayment(paymentRequest.copy(student_id = next.student_id, amount = 80_000L,
            target_wallet = "institute", amount_teacher = null, amount_institute = null, payment_method_teacher = null,
            enrollment_id = next.enrollment_id, idempotency_key = "wire-demo-second-student"))
        assertEquals(80_000L, receipts.getReceiptDetails(second.receipt_id.toLong()).amount)
        assertEquals(0L to 0L, ClassInvoiceSelection.shares(reports.getClassStudentsFull(1).students.single()))
        assertEquals(0L, profile.getStudentClassFinance(next.student_id, next.enrollment_id).payable_balance)
    }

    private fun retrofit(url: String, token: String?): Retrofit = Retrofit.Builder()
        .baseUrl(url)
        .client(OkHttpClient.Builder().addInterceptor { chain ->
            val request = chain.request().newBuilder()
            if (token != null) request.header("Authorization", "Bearer $token")
            chain.proceed(request.build())
        }.build())
        .addConverterFactory(GsonConverterFactory.create())
        .build()

    private suspend fun expectStatus(code: Int, request: suspend () -> Any) {
        try {
            request()
            error("Expected HTTP $code, but the request succeeded")
        } catch (error: HttpException) {
            assertEquals("HTTP rejection", code, error.code())
        }
    }
}
