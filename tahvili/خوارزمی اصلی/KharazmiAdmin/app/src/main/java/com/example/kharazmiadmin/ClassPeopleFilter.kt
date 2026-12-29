package com.example.kharazmiadmin

/** Teachers are already scoped to themselves; staff narrow by teacher before a pupil search. */
internal class ClassPeopleFilter(
    canFilterTeacher: Boolean?,
    teacherText: String?,
    studentText: String?,
    teacherHasResults: Boolean,
) {
    val teacher = teacherText?.trim()?.takeIf { canFilterTeacher == true && it.replace('\u200C', ' ').isNotBlank() }
    val showStudent = canFilterTeacher == false || (teacher != null && teacherHasResults)
    val student = studentText?.trim()?.takeIf { showStudent && it.replace('\u200C', ' ').isNotBlank() }
    val activeOnly = teacher != null || student != null
}
