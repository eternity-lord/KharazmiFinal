package com.example.kharazmiadmin

import android.content.Context
import androidx.annotation.StringRes
import androidx.appcompat.app.AlertDialog

internal const val PENDING_TEACHER_SHARE = "PENDING_TEACHER_SHARE"

data class TeacherShareAbsence(val student_id: Int, val name: String, val excused: Boolean)

internal fun showTeacherShareAbsences(
    context: Context,
    absences: List<TeacherShareAbsence>,
    previouslySelected: Set<Int> = emptySet(),
    @StringRes positiveLabel: Int = R.string.teacher_share_apply,
    onConfirm: (List<Int>) -> Unit
) {
    val labels = absences.map {
        val reason = context.getString(if (it.excused) R.string.teacher_share_absence_excused else R.string.teacher_share_absence_unexcused)
        "${it.name} — $reason"
    }.toTypedArray()
    val checked = BooleanArray(absences.size) { absences[it].student_id in previouslySelected }
    AlertDialog.Builder(context)
        .setTitle(R.string.teacher_share_absences_title)
        .setMultiChoiceItems(labels, checked) { _, index, selected -> checked[index] = selected }
        .setPositiveButton(positiveLabel) { _, _ ->
            onConfirm(absences.filterIndexed { index, _ -> checked[index] }.map { it.student_id })
        }
        .setNegativeButton(android.R.string.cancel, null)
        .show()
}
