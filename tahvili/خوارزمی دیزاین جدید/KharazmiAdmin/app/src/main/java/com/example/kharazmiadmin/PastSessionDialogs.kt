package com.example.kharazmiadmin

import android.content.Intent
import android.text.InputType
import android.view.View
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch

/** Shared entry point for the admin and teacher dashboards. */
internal class PastSessionDialogs(private val screen: AppCompatActivity) {
    private val api = RetrofitClient.getInstance(screen).create(SessionDeletionApi::class.java)

    fun show() {
        val methods = arrayOf(screen.getString(R.string.session_search_surname), screen.getString(R.string.session_search_code), screen.getString(R.string.missed_start))
        redesignAlertDialog(screen).setTitle(R.string.main_edit_session_title)
            .setItems(methods) { _, index ->
                when (index) {
                    0 -> enterSurname()
                    1 -> enterCode()
                    else -> MissedSessionDialogs(screen).start()
                }
            }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun enterSurname() = input(R.string.session_search_surname, R.string.session_search_surname_hint,
        R.string.session_search_find, InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_WORDS) { text, field, dialog ->
        if (text.isBlank() || text.length > 100) {
            field.error = screen.getString(R.string.session_search_invalid_surname)
            return@input
        }
        val button = dialog.getButton(AlertDialog.BUTTON_POSITIVE)
        button.isEnabled = false
        screen.lifecycleScope.launch {
            try {
                val students = api.findStudents(text)
                if (!dialog.isShowing) return@launch
                if (students.isEmpty()) {
                    field.error = screen.getString(R.string.session_search_no_students)
                } else {
                    dialog.dismiss()
                    showStudents(students)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                if (dialog.isShowing) toast(R.string.session_search_failed)
            } finally {
                button.isEnabled = true
            }
        }
    }

    private fun enterCode() = input(R.string.session_search_code, R.string.main_session_code_hint,
        R.string.main_edit_session_go, InputType.TYPE_CLASS_NUMBER) { text, field, dialog ->
        val code = InputValidation.normalizeDigits(text).toIntOrNull()
        if (code == null || code <= 0) {
            field.error = screen.getString(R.string.main_session_invalid)
        } else {
            dialog.dismiss()
            openEditor(code)
        }
    }

    private fun input(title: Int, hint: Int, action: Int, type: Int, submit: (String, TextInputLayout, AlertDialog) -> Unit) {
        val builder = redesignAlertDialog(screen)
        val view = screen.layoutInflater.cloneInContext(builder.context)
            .inflate(R.layout.dialog_past_session_input, null) as TextInputLayout
        val field = checkNotNull(view.editText)
        view.hint = screen.getString(hint)
        field.inputType = type
        field.textDirection = if (type == InputType.TYPE_CLASS_NUMBER) View.TEXT_DIRECTION_LTR else View.TEXT_DIRECTION_RTL
        val dialog = builder.setTitle(title).setView(view)
            .setPositiveButton(action, null).setNegativeButton(R.string.common_cancel, null).create()
        dialog.setOnShowListener {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
                submit(field.text.toString().trim(), view, dialog)
            }
        }
        dialog.show()
    }

    private fun showStudents(students: List<PastSessionStudent>) {
        val labels = students.map {
            screen.getString(R.string.session_search_student_row, it.name, (it.student_code ?: it.id).toString())
        }.toTypedArray()
        redesignAlertDialog(screen).setTitle(R.string.session_search_pick_student)
            .setItems(labels) { _, which -> showSessions(students[which]) }
            .setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun showSessions(student: PastSessionStudent) = screen.lifecycleScope.launch {
        try {
            val result = api.studentSessions(student.id)
            if (screen.isFinishing || screen.isDestroyed) return@launch
            if (result.sessions.isEmpty()) {
                toast(R.string.session_search_no_sessions)
                return@launch
            }
            val labels = result.sessions.map { row ->
                val identity = EnrollmentLabels.classIdentity(screen, row.course_title, row.course_code, row.teacher_name)
                val session = screen.getString(R.string.session_delete_row,
                    (row.session_code ?: row.session_id).toString(), row.date ?: "—")
                val label = "$session\n$identity"
                when {
                    row.settled -> screen.getString(R.string.session_delete_row_settled, label)
                    row.pending -> screen.getString(R.string.session_delete_row_pending, label)
                    else -> label
                }
            }.toTypedArray()
            redesignAlertDialog(screen).setTitle(screen.getString(R.string.session_search_pick_session, student.name))
                .setItems(labels) { _, index -> showActions(result.sessions[index], labels[index], result.can_delete_directly) }
                .setNegativeButton(R.string.common_cancel, null).show()
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            toast(R.string.session_search_failed)
        }
    }

    private fun showActions(row: PastSessionRow, label: String, direct: Boolean) {
        val builder = redesignAlertDialog(screen).setTitle(R.string.session_search_actions)
        val view = screen.layoutInflater.cloneInContext(builder.context)
            .inflate(R.layout.dialog_past_session_actions, null)
        view.findViewById<TextView>(R.id.pastSessionActionSummary).text =
            if (row.settled) "$label\n\n${screen.getString(R.string.session_search_teacher_settled)}" else label
        val dialog = builder.setView(view).setNegativeButton(R.string.common_cancel, null).create()
        val code = row.session_code
        view.findViewById<MaterialButton>(R.id.pastSessionEditAction).apply {
            isVisible = row.can_edit && code != null
            if (row.can_edit && code != null) setOnClickListener {
                dialog.dismiss()
                openEditor(code)
            }
        }
        view.findViewById<MaterialButton>(R.id.pastSessionRemoveAction).apply {
            isVisible = row.can_delete
            setText(if (direct) R.string.session_delete_action else R.string.session_delete_request_title)
            if (direct) setTextColor(UiColors.resolve(screen, R.color.ds_danger_on_container))
            setOnClickListener {
                dialog.dismiss()
                SessionDeletionDialogs(screen).confirmSession(row.course_id,
                    SessionDeletionOption(row.session_id, row.session_code, row.date, row.settled, row.pending),
                    direct, null) { }
            }
        }
        dialog.show()
    }

    private fun openEditor(code: Int) {
        screen.startActivity(Intent(screen, AttendanceActivity::class.java).apply {
            putExtra("MODE", "EDIT_SESSION")
            putExtra("TARGET_SESSION_CODE", code)
        })
    }

    private fun toast(message: Int) = Toast.makeText(screen, message, Toast.LENGTH_LONG).show()
}
