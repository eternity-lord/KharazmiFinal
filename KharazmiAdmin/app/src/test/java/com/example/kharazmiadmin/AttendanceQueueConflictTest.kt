package com.example.kharazmiadmin

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AttendanceQueueConflictTest {
    @Test fun onlyNewSubmissionConflictIsAlreadyRegistered() {
        assertTrue(isAlreadySubmittedConflict(409, PendingAttendanceStore.Op.SUBMIT))
        assertFalse(isAlreadySubmittedConflict(409, PendingAttendanceStore.Op.EDIT))
        assertFalse(isAlreadySubmittedConflict(400, PendingAttendanceStore.Op.SUBMIT))
        assertFalse(isAlreadySubmittedConflict(500, PendingAttendanceStore.Op.EDIT))
    }
}
