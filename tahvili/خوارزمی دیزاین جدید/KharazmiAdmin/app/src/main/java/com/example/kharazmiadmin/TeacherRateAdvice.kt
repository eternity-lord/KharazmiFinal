package com.example.kharazmiadmin

import android.content.Context
import android.view.View
import androidx.appcompat.app.AlertDialog
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.ProcessLifecycleOwner
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import java.util.UUID

/** Repeated screen resumes within a single app foreground do not repeat the prompt. */
private object RateAdviceForeground : DefaultLifecycleObserver {
    var visit = UUID.randomUUID().toString()
        private set

    init { ProcessLifecycleOwner.get().lifecycle.addObserver(this) }

    override fun onStart(owner: LifecycleOwner) {
        visit = UUID.randomUUID().toString()
    }
}

internal class TeacherRateAdvice(
    private val activity: TeacherDashboardActivity,
    private val teacherId: Int,
    private val button: View,
    seenVisit: String?,
) {
    private val foreground = RateAdviceForeground
    private val api = RetrofitClient.getInstance(activity).create(RateAdviceApi::class.java)
    private val prefs = activity.getSharedPreferences("TeacherRateAdvice", Context.MODE_PRIVATE)
    private var request: Job? = null
    private var dialog: AlertDialog? = null
    var checkedVisit: String? = seenVisit
        private set

    init { button.setOnClickListener { open(manual = true) } }

    fun onResume() { open(manual = false) }

    fun onPause() {
        request?.cancel()
        dialog?.dismiss()
        dialog = null
    }

    private fun open(manual: Boolean) {
        if (!activity.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) return
        val visit = foreground.visit
        if (request?.isActive == true || dialog?.isShowing == true || (!manual && checkedVisit == visit)) return
        val server = RetrofitClient.getBaseUrl(activity)
        button.isEnabled = false
        request = activity.lifecycleScope.launch {
            try {
                val view = api.getRateAdvice()
                if (!activity.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) return@launch
                checkedVisit = visit
                val notice = view.notice
                val key = "$server|teacher:$teacherId|branch:${view.branch_id}"
                if (!manual && (notice == null || prefs.getString(key, null) == notice.revision)) return@launch
                val builder = redesignAlertDialog(activity).setTitle(R.string.rate_advice_title)
                    .setMessage(view.reviewText(activity) + if (!manual) "\n\n${activity.getString(R.string.rate_advice_hide_help)}" else "")
                    .setPositiveButton(R.string.btn_dismiss, null)
                if (!manual && notice != null) {
                    builder.setNeutralButton(R.string.rate_advice_hide) { _, _ ->
                        prefs.edit().putString(key, notice.revision).apply()
                    }
                }
                dialog = builder.show()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                if (manual && activity.lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) {
                    dialog = redesignAlertDialog(activity).setTitle(R.string.rate_advice_title)
                        .setMessage(R.string.rate_advice_load_error).setPositiveButton(R.string.btn_dismiss, null).show()
                }
            } finally {
                button.isEnabled = true
            }
        }
    }
}
