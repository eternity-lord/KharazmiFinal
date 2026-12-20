package com.example.kharazmiadmin

internal object ClassInvoiceSelection {
    fun due(row: StudentFullItem): Long {
        row.payable_balance?.let { return it.coerceAtLeast(0L) }
        // Old servers expose contract debt and session shares separately.
        val teacher = row.debt_teacher.coerceAtLeast(0L)
        val institute = row.debt_institute.coerceAtLeast(0L)
        val sessionDue = teacher + institute.coerceAtMost(Long.MAX_VALUE - teacher)
        return maxOf(row.debt, sessionDue)
    }

    fun shares(row: StudentFullItem): Pair<Long, Long> {
        val total = due(row)
        val teacher = (row.payable_teacher ?: row.debt_teacher).coerceIn(0L, total)
        val institute = row.payable_institute?.coerceIn(0L, total - teacher) ?: (total - teacher)
        return teacher to institute
    }

    fun rank(rows: List<StudentFullItem>): List<StudentFullItem> = rows
        .filter { it.enrollment_id > 0 && it.student_id > 0 }
        .sortedWith(compareByDescending<StudentFullItem>(::due).thenBy { it.enrollment_id })

    fun default(ranked: List<StudentFullItem>, preferredEnrollmentId: Int?): StudentFullItem? =
        ranked.firstOrNull { it.enrollment_id == preferredEnrollmentId } ?: ranked.firstOrNull()

    fun matches(status: StudentClassStatus, courseId: Int, enrollmentId: Int): Boolean =
        status.course_id == courseId && status.enrollment_id == enrollmentId && !status.is_unassigned
}
