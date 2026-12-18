package com.example.kharazmiadmin

import android.view.View
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import org.json.JSONObject
import retrofit2.HttpException

internal class SessionDeletionDialogs(private val screen: AppCompatActivity) {
    private val api = RetrofitClient.getInstance(screen).create(SessionDeletionApi::class.java)

    fun pickSession(courseId: Int, trigger: View, onDeleted: () -> Unit) = runAction(trigger) {
        val options = api.options(courseId)
        if (options.sessions.isEmpty()) {
            toast(screen.getString(R.string.session_delete_empty))
            return@runAction
        }
        val choices = options.sessions.map { session ->
            val label = sessionLabel(session.session_id, session.session_code, session.date)
            when {
                session.settled -> screen.getString(R.string.session_delete_row_settled, label)
                session.pending -> screen.getString(R.string.session_delete_row_pending, label)
                else -> label
            }
        }.toTypedArray()
        redesignAlertDialog(screen)
            .setTitle(R.string.session_delete_picker)
            .setItems(choices) { _, index ->
                val session = options.sessions[index]
                when {
                    session.settled -> toast(screen.getString(R.string.session_delete_settled))
                    session.pending && !options.can_delete_directly -> toast(screen.getString(R.string.session_delete_pending))
                    else -> confirmSession(courseId, session, options.can_delete_directly, trigger, onDeleted)
                }
            }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
    }

    fun confirmSession(courseId: Int, session: SessionDeletionOption, direct: Boolean, trigger: View?, onDeleted: () -> Unit) {
        val effects = screen.getString(R.string.session_delete_effects, sessionLabel(session.session_id, session.session_code, session.date))
        val dialog = redesignAlertDialog(screen)
            .setTitle(if (direct) R.string.session_delete_action else R.string.session_delete_request_title)
            .setMessage(if (direct) effects else screen.getString(R.string.session_delete_request_body, effects))
            .setPositiveButton(if (direct) R.string.action_delete else R.string.session_delete_send_request) { _, _ ->
                runAction(trigger) {
                    val result = api.removeOrRequest(courseId, session.session_id)
                    toast(result.message)
                    if (result.status == "deleted") {
                        invalidateFinancialCaches()
                        onDeleted()
                    }
                }
            }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
        if (direct) {
            dialog.getButton(AlertDialog.BUTTON_POSITIVE)
                .setTextColor(UiColors.resolve(screen, R.color.ds_danger_on_container))
        }
    }

    fun pickPendingRequest(trigger: View) = runAction(trigger) {
        val requests = api.pending()
        if (requests.isEmpty()) {
            toast(screen.getString(R.string.session_delete_requests_empty))
            return@runAction
        }
        val choices = requests.map {
            screen.getString(R.string.session_delete_requests_row, it.course_title,
                sessionLabel(it.session_id, it.session_code, it.date), it.requester_name)
        }.toTypedArray()
        redesignAlertDialog(screen)
            .setTitle(R.string.session_delete_requests)
            .setItems(choices) { _, index ->
                redesignAlertDialog(screen)
                    .setTitle(R.string.session_delete_requests)
                    .setMessage(screen.getString(R.string.session_delete_effects, choices[index]))
                    .setPositiveButton(R.string.session_delete_approve) { _, _ -> decide(trigger, requests[index].request_id, true) }
                    .setNeutralButton(R.string.session_delete_reject) { _, _ -> decide(trigger, requests[index].request_id, false) }
                    .setNegativeButton(R.string.common_cancel, null)
                    .show()
            }
            .setNegativeButton(R.string.common_cancel, null)
            .show()
    }

    private fun decide(trigger: View, requestId: Int, approve: Boolean) = runAction(trigger) {
        toast(api.decide(requestId, SessionDeletionDecision(approve)).message)
        if (approve) invalidateFinancialCaches()
    }

    private fun sessionLabel(id: Int, code: Int?, date: String?): String =
        screen.getString(R.string.session_delete_row, (code ?: id).toString(), date ?: "—")

    private fun invalidateFinancialCaches() {
        listOf("class_report_", "class_students_full_", "student_full_profile_", "today_summary_admin_")
            .forEach { CacheManager.clearByPrefix(screen, it) }
    }

    private fun runAction(trigger: View?, action: suspend () -> Unit) {
        trigger?.isEnabled = false
        screen.lifecycleScope.launch {
            try {
                action()
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                val detail = if (error is HttpException) runCatching {
                    JSONObject(error.response()?.errorBody()?.string().orEmpty()).opt("detail") as? String
                }.getOrNull() else null
                toast(detail ?: screen.getString(R.string.delreq_op_error))
            } finally {
                trigger?.isEnabled = true
            }
        }
    }

    private fun toast(message: String) = Toast.makeText(screen, message, Toast.LENGTH_LONG).show()
}
