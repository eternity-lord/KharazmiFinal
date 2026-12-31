package com.example.kharazmiadmin

import android.content.res.ColorStateList
import android.view.View
import android.widget.TextView
import androidx.core.view.isVisible
import com.google.android.material.button.MaterialButton
import com.google.android.material.card.MaterialCardView
import retrofit2.http.GET
import retrofit2.http.Path
import retrofit2.http.Query

internal interface TeacherAttendanceSessionStatusApi {
    @GET("attendance/classes/{course_id}/session-status")
    suspend fun status(
        @Path("course_id") courseId: Int,
        @Query("date") date: String?,
        @Query("session_code") sessionCode: Int?,
    ): AttendanceSessionStatus
}

internal data class AttendanceSessionStatus(
    val kind: String,
    val date: String,
    val is_today: Boolean,
    val number: Int?,
    val session_code: Int?,
) {
    val canSubmitNew: Boolean get() = kind == "new" && is_today && (number ?: 0) > 0 && !date.isBlank()
    val editCode: Int? get() = session_code?.takeIf { kind == "registered" && it > 0 }
}

internal class TeacherAttendanceSessionCard(private val card: MaterialCardView) {
    private val context = card.context
    private val title = card.findViewById<TextView>(R.id.tvAttendanceSessionStatusTitle)
    private val number = card.findViewById<TextView>(R.id.tvAttendanceSessionStatusNumber)
    private val message = card.findViewById<TextView>(R.id.tvAttendanceSessionStatusMessage)
    private val action = card.findViewById<MaterialButton>(R.id.btnAttendanceSessionStatusAction)

    fun render(status: AttendanceSessionStatus?, loading: Boolean = false, retry: () -> Unit, edit: (Int) -> Unit) {
        val numberLabel = status?.number?.takeIf { it > 0 }?.toString()?.let(::persianDigits)
        val dateLabel = status?.date?.let(::persianDigits).orEmpty()
        val attention = status?.kind in setOf("registered", "blocked", "past")
        card.setStrokeColor(ColorStateList.valueOf(UiColors.resolve(context,
            if (attention) R.color.ds_warning else R.color.ds_accent)))
        title.setText(R.string.att_status_title)
        number.isVisible = numberLabel != null
        number.text = numberLabel?.let { context.getString(R.string.att_status_number, it) }
        message.text = when {
            loading -> context.getString(R.string.att_status_loading)
            status?.kind == "new" && status.canSubmitNew -> context.getString(R.string.att_status_new, numberLabel)
            status?.kind == "registered" && numberLabel != null -> if (status.is_today) {
                context.getString(R.string.att_status_registered_today, numberLabel)
            } else {
                context.getString(R.string.att_status_registered_date, numberLabel, dateLabel)
            }
            status?.kind == "edit" -> if (numberLabel != null) {
                context.getString(R.string.att_status_edit, numberLabel, dateLabel)
            } else context.getString(R.string.att_status_edit_no_number, dateLabel)
            status?.kind == "blocked" -> context.getString(R.string.att_status_blocked)
            status?.kind == "past" -> context.getString(R.string.att_status_past)
            else -> context.getString(R.string.att_status_unknown)
        }
        val editCode = status?.editCode
        action.isVisible = !loading && (editCode != null || status == null)
        if (editCode != null) {
            action.setText(R.string.att_status_open_edit)
            action.setOnClickListener { edit(editCode) }
        } else {
            action.setText(R.string.att_status_retry)
            action.setOnClickListener { retry() }
        }
        card.isVisible = true
    }

    companion object {
        fun persianDigits(value: String): String = value.map {
            if (it in '0'..'9') "۰۱۲۳۴۵۶۷۸۹"[it - '0'] else it
        }.joinToString("")
    }
}
