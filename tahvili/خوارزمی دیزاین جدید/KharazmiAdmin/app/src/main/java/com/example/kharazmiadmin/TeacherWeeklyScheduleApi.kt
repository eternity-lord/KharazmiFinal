package com.example.kharazmiadmin

import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

internal data class WeeklyClasses(val classes: List<WeeklyCourse>)
internal data class WeeklyCourse(
    val id: Int,
    val name: String,
    val code: String,
    val days: List<Int>,
    val start_minute: Int?,
    val end_minute: Int?,
    val extra_slots: List<WeeklyExtraSlot>? = null
) {
    fun occurrences() = listOf(this) + extra_slots.orEmpty().map { slot ->
        copy(days = listOf(slot.day), start_minute = slot.start_minute, end_minute = slot.end_minute, extra_slots = null)
    }
}
internal data class WeeklyExtraSlot(val day: Int, val start_minute: Int, val end_minute: Int)
internal data class WeeklySelection(val days: List<Int>, val start_minute: Int)
internal data class WeeklySlotSelection(val course_id: Int, val start_minute: Int, val previous_course_id: Int? = null)
internal data class WeeklyRoster(val sessions_held: Int, val students: List<WeeklyStudent>)
internal data class WeeklyStudent(val name: String, val code: String, val sessions_recorded: Int, val sessions_present: Int)

internal data class WeeklySlotChoices(val classes: List<WeeklySlotChoice>)
internal data class WeeklySlotChoice(
    val id: Int, val name: String, val code: String, val student_count: Int, val gender_type: String?,
    val scheduled: Boolean, val unavailable_reason: String?, val matched_students: List<String>, val match_count: Int
)

internal interface TeacherWeeklyScheduleApi {
    @GET("teachers/me/weekly-schedule")
    suspend fun classes(): WeeklyClasses

    @PUT("teachers/me/weekly-schedule/{id}")
    suspend fun save(@Path("id") id: Int, @Body body: WeeklySelection): SimpleResponse

    @GET("teachers/me/weekly-schedule/slot-choices")
    suspend fun slotChoices(
        @Query("day") day: Int, @Query("start_minute") start: Int, @Query("previous_course_id") previousId: Int?,
        @Query("q") query: String
    ): WeeklySlotChoices

    @PUT("teachers/me/weekly-schedule/slots/{day}")
    suspend fun saveSlot(@Path("day") day: Int, @Body body: WeeklySlotSelection): SimpleResponse

    @DELETE("teachers/me/weekly-schedule/slots/{day}/{course_id}")
    suspend fun removeSlot(
        @Path("day") day: Int, @Path("course_id") id: Int,
        @Query("start_minute") start: Int, @Query("end_minute") end: Int
    ): SimpleResponse

    @GET("teachers/me/weekly-schedule/{id}/roster")
    suspend fun roster(@Path("id") id: Int): WeeklyRoster
}

internal object WeeklySlots {
    const val FIRST = 8 * 60
    const val BREAK = 14 * 60
    const val AFTERNOON = 15 * 60
    const val LAST = 22 * 60 + 30
    const val STEP = 30
    const val LENGTH = 90

    val starts = (FIRST..(BREAK - LENGTH) step STEP).toList() +
        (AFTERNOON..(LAST - LENGTH) step STEP).toList()

    // Display bands are independent of the half-hour starts allowed by the editor.
    val displayBoundaries = (FIRST until BREAK step LENGTH).toList() + BREAK +
        (AFTERNOON until LAST step LENGTH).toList() + LAST

    fun clock(minutes: Int): String {
        val western = "${(minutes / 60).toString().padStart(2, '0')}:${(minutes % 60).toString().padStart(2, '0')}"
        return western.map { if (it in '0'..'9') "۰۱۲۳۴۵۶۷۸۹"[it - '0'] else it }.joinToString("")
    }

    fun isAssignable(start: Int, end: Int) = end == start + LENGTH && start in starts

    fun isVisible(start: Int, end: Int): Boolean =
        (start >= FIRST && end <= BREAK) || (start >= AFTERNOON && end <= LAST)
}
