package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.view.LayoutInflater
import android.widget.TextView
import java.text.DecimalFormat

internal enum class PortalSection(val title: Int, val empty: Int) {
    CLASSES(R.string.redesign_portal_section_classes, R.string.portal_empty_classes),
    ATTENDANCE(R.string.redesign_portal_section_attendance, R.string.portal_empty_attendance),
    GRADES(R.string.redesign_portal_section_grades, R.string.portal_empty_grades),
    HOMEWORK(R.string.redesign_portal_section_homework, R.string.portal_empty_homework),
    EXAMS(R.string.redesign_portal_section_exams, R.string.portal_empty_exams),
    INSTALLMENTS(R.string.redesign_portal_section_installments, R.string.portal_empty_installments),
    NOTIFICATIONS(R.string.redesign_portal_section_notifications, R.string.portal_empty_notices)
}

internal fun normalizedPortalInput(value: CharSequence?): String = value?.trim()?.map {
    when (it) {
        in '۰'..'۹' -> '0' + (it - '۰')
        in '٠'..'٩' -> '0' + (it - '٠')
        else -> it
    }
}?.joinToString("").orEmpty()

internal fun portalOtpError(code: Int?, verifying: Boolean): Int = when (code) {
    403 -> R.string.redesign_portal_access_denied
    429 -> R.string.redesign_portal_too_many_requests
    400, 401, 404 -> if (verifying) R.string.redesign_portal_invalid_code else R.string.redesign_portal_send_failed
    else -> if (verifying) R.string.redesign_portal_verify_failed else R.string.redesign_portal_send_failed
}

internal fun showPortalDetails(context: Context, profile: ParentProfileResponse, section: PortalSection) {
    fun missing(value: String?) = value?.takeIf { it.isNotBlank() } ?: context.getString(R.string.ds_value_placeholder)
    fun label(id: Int, value: String?) = context.getString(id, missing(value))
    fun row(vararg parts: String) = parts.joinToString("\n")
    val details = with(context) {
        when (section) {
            PortalSection.CLASSES -> profile.classes.map(::missing)
            PortalSection.ATTENDANCE -> profile.attendance.map {
                row(missing(it.course_title), label(R.string.redesign_portal_date, it.date), label(R.string.redesign_portal_status, it.status))
            }
            PortalSection.GRADES -> profile.grades.map {
                row(getString(R.string.portal_grade_row, missing(it.course_name), missing(it.exam_title), it.score, it.max_score),
                    label(R.string.redesign_portal_date, it.date), it.description.orEmpty()).trimEnd()
            }
            PortalSection.HOMEWORK -> profile.homework.map {
                row(missing(it.title), missing(it.course_title), label(R.string.redesign_portal_due, it.due_date), label(R.string.redesign_portal_status, it.status))
            }
            PortalSection.EXAMS -> profile.exams.map {
                row(missing(it.title), missing(it.course_title), label(R.string.redesign_portal_date, it.date), getString(R.string.redesign_portal_max_score, it.max_score))
            }
            PortalSection.INSTALLMENTS -> {
                val formatter = DecimalFormat("#,###")
                profile.installments.map {
                    row(missing(it.course_title), getString(R.string.portal_money, formatter.format(it.amount)),
                        label(R.string.redesign_portal_due, it.due_date), label(R.string.redesign_portal_status, it.status),
                        if (it.is_paid) label(R.string.redesign_portal_paid, it.paid_at) else "").trimEnd()
                }
            }
            PortalSection.NOTIFICATIONS -> profile.notifications.map {
                row(missing(it.title), label(R.string.redesign_portal_date, it.date), missing(it.body))
            }
        }
    }
    val identity = context.getString(R.string.portal_person_name, missing(profile.info.name))
    val text = details.joinToString("\n\n").ifBlank { context.getString(section.empty) }
    val builder = redesignAlertDialog(context)
    val view = LayoutInflater.from(builder.context).inflate(R.layout.dialog_portal_details, null)
    view.findViewById<TextView>(R.id.tvPortalDetailIdentity).text = identity
    view.findViewById<TextView>(R.id.tvPortalDetailContent).text = text
    builder.setTitle(section.title)
        .setView(view)
        .setPositiveButton(R.string.btn_dismiss, null)
    val destination = when (section) {
        PortalSection.CLASSES -> R.string.portal_open_calendar to CalendarActivity::class.java
        PortalSection.HOMEWORK -> R.string.portal_open_homework to HomeworkActivity::class.java
        PortalSection.EXAMS -> R.string.portal_open_exams to ExamActivity::class.java
        else -> null
    }
    if (destination != null && (section == PortalSection.CLASSES || (profile.info.id ?: 0) > 0)) {
        val (label, activity) = destination
        builder.setNeutralButton(label) { _, _ ->
            context.startActivity(Intent(context, activity).apply {
                profile.info.id?.let { putExtra("STUDENT_ID", it) }
            })
        }
    }
    builder.show()
}
