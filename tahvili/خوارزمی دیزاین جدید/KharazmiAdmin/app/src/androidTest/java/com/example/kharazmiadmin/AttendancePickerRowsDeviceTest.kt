package com.example.kharazmiadmin

import android.widget.FrameLayout
import androidx.appcompat.view.ContextThemeWrapper
import androidx.core.view.isVisible
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class AttendancePickerRowsDeviceTest {
    @Test fun teacherCardsShowRosterAndAttendanceAndStaffKeepsTeacherName() {
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        instrumentation.runOnMainSync {
            val context = ContextThemeWrapper(instrumentation.targetContext, R.style.Theme_GajAdmin)
            var teacher = true
            val rows = AttendanceClassPickerActivity.Rows(open = {}, teacherView = { teacher })
            val recorded = AttendancePickerClass(1, "ریاضی", "1001", "هفتم", "احمد کریمی", 2,
                listOf(AttendancePickerStudent("زهرا احمدی", false), AttendancePickerStudent("علی محمدی", true)), 12, true)
            rows.submitList(listOf(recorded, recorded.copy(id = 2, students = emptyList(), session_count = 0,
                attendance_taken_today = false), recorded.copy(id = 3, students = null, session_count = null,
                attendance_taken_today = null)))
            val holder = rows.onCreateViewHolder(FrameLayout(context), 0)
            rows.onBindViewHolder(holder, 0)
            assertFalse(holder.teacher.isVisible)
            assertEquals(context.getString(R.string.attendance_picker_session_count, "۱۲"), holder.sessions.text.toString())
            assertEquals(context.getString(R.string.attendance_picker_today_recorded), holder.attendanceToday.text.toString())
            assertTrue(holder.roster.text.contains("زهرا احمدی"))
            assertTrue(holder.roster.text.contains("علی محمدی"))
            rows.onBindViewHolder(holder, 1)
            assertEquals(context.getString(R.string.attendance_picker_today_not_recorded), holder.attendanceToday.text.toString())
            assertEquals(context.getString(R.string.attendance_picker_empty_roster), holder.roster.text.toString())
            rows.onBindViewHolder(holder, 2)
            assertEquals(context.getString(R.string.attendance_picker_today_unknown), holder.attendanceToday.text.toString())
            teacher = false
            rows.onBindViewHolder(holder, 2)
            assertTrue(holder.teacher.isVisible)
            assertEquals(context.getString(R.string.attendance_picker_teacher, recorded.teacher_name), holder.teacher.text.toString())
            assertFalse(holder.sessions.isVisible)
            assertFalse(holder.attendanceToday.isVisible)
            assertFalse(holder.roster.isVisible)
        }
    }
}
