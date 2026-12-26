package com.example.kharazmiadmin

import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class TodayAttendanceMetadataTest {
    private val gson = Gson()

    @Test
    fun supportsMissingMetadataWithoutInventingAStudentCount() {
        val row = gson.fromJson(
            """{"course_id":1,"course_title":"ریاضی","course_code":"00042"}""",
            TodayAttendanceClass::class.java,
        )
        assertEquals("00042", row.course_code)
        assertNull(row.student_count)
        assertNull(row.genderLabelRes())
    }

    @Test
    fun showsZeroAndOnlyTheTwoApprovedGenderLabels() {
        val row = gson.fromJson(
            """{"course_id":1,"course_title":"ریاضی","course_code":"00042","student_count":0,"class_gender":"female"}""",
            TodayAttendanceClass::class.java,
        )
        assertEquals(0, row.student_count)
        assertEquals(R.string.today_attendance_female, row.genderLabelRes())
        assertEquals(R.string.today_attendance_male, row.copy(class_gender = "male").genderLabelRes())
        assertNull(row.copy(class_gender = "mixed").genderLabelRes())
    }
}
