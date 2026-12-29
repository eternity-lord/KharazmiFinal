package com.example.kharazmiadmin

import android.os.Bundle
import android.view.WindowManager
import android.widget.ArrayAdapter
import android.widget.ListView
import android.widget.TextView
import androidx.core.view.isVisible
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import com.google.android.material.dialog.MaterialAlertDialogBuilder
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

class TeacherRecoveryBody(val mobile: String, val national_code: String, val password: String, val confirmation: String)
class TeacherRecoveryDecision(val approve: Boolean, val reference: String? = null)
class TeacherRecoveryResult(val status: String)
class TeacherRecoveryReceipt(val reference: String)
class TeacherRecoveryItem(val id: Long, val teacher_name: String, val mobile_suffix: String, val requested_at: String)
class TeacherRecoveryPage(val items: List<TeacherRecoveryItem>, val next_before: Long?)

interface PasswordRecoveryApi {
    @POST("auth/teacher-password-recovery")
    suspend fun requestTeacherRecovery(@Body body: TeacherRecoveryBody): TeacherRecoveryReceipt

    @GET("admin/teacher-password-recovery")
    suspend fun listTeacherRecoveries(@Query("before") before: Long?): TeacherRecoveryPage

    @POST("admin/teacher-password-recovery/{request_id}")
    suspend fun decideTeacherRecovery(@Path("request_id") id: Long, @Body body: TeacherRecoveryDecision): TeacherRecoveryResult
}

private fun BaseActivity.secureRecoveryApi(): PasswordRecoveryApi? {
    val retrofit = RetrofitClient.getInstance(this)
    return if (retrofit.baseUrl().isHttps) retrofit.create(PasswordRecoveryApi::class.java) else null
}

class PasswordRecoveryActivity : BaseActivity() {
    private var receipt: String? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        setContentView(R.layout.activity_password_recovery)
        findViewById<MaterialButton>(R.id.recoveryBack).setOnClickListener { finish() }
        val form = findViewById<android.view.View>(R.id.recoveryForm)
        val teacher = findViewById<MaterialButton>(R.id.recoveryTeacher)
        val admin = findViewById<MaterialButton>(R.id.recoveryAdmin)
        val submit = findViewById<MaterialButton>(R.id.recoverySubmit)
        val status = findViewById<TextView>(R.id.recoveryStatus)
        val mobile = findViewById<TextInputEditText>(R.id.recoveryMobile)
        val national = findViewById<TextInputEditText>(R.id.recoveryNational)
        val password = findViewById<TextInputEditText>(R.id.recoveryPassword)
        val confirmation = findViewById<TextInputEditText>(R.id.recoveryConfirm)

        fun showReceipt(reference: String) {
            receipt = reference
            form.isVisible = false
            teacher.isVisible = false
            admin.isVisible = false
            status.text = getString(R.string.recovery_receipt, reference.chunked(4).joinToString("-"))
        }
        teacher.setOnClickListener {
            form.isVisible = true
            status.text = getString(R.string.recovery_teacher_intro)
        }
        admin.setOnClickListener {
            form.isVisible = false
            password.text?.clear()
            confirmation.text?.clear()
            status.text = getString(R.string.recovery_admin_help)
        }
        savedInstanceState?.getString("receipt")?.let(::showReceipt)

        submit.setOnClickListener {
            val phone = InputValidation.normalizeDigits(mobile.text.toString())
            val id = InputValidation.normalizeDigits(national.text.toString())
            val selected = password.text.toString()
            val repeated = confirmation.text.toString()
            when {
                phone.count { it in '0'..'9' } !in 10..14 -> mobile.error = getString(R.string.recovery_invalid_mobile)
                !id.matches(Regex("[0-9]{10}")) -> national.error = getString(R.string.recovery_invalid_national)
                selected.codePointCount(0, selected.length) !in 4..128 || selected.none { it.isLetterOrDigit() } ->
                    password.error = getString(R.string.recovery_invalid_password)
                selected != repeated -> confirmation.error = getString(R.string.recovery_mismatch)
                else -> {
                    val api = secureRecoveryApi()
                    if (api == null) {
                        status.text = getString(R.string.recovery_https_required)
                        return@setOnClickListener
                    }
                    submit.isEnabled = false
                    teacher.isEnabled = false
                    admin.isEnabled = false
                    status.text = getString(R.string.recovery_loading)
                    lifecycleScope.launch {
                        try {
                            val result = api.requestTeacherRecovery(TeacherRecoveryBody(phone, id, selected, repeated))
                            password.text?.clear()
                            confirmation.text?.clear()
                            showReceipt(result.reference)
                        } catch (cancelled: CancellationException) {
                            throw cancelled
                        } catch (error: Exception) {
                            status.text = getString(when ((error as? HttpException)?.code()) {
                                400, 422 -> R.string.recovery_invalid_form
                                429 -> R.string.recovery_rate_limit
                                else -> R.string.recovery_failed
                            })
                        } finally {
                            submit.isEnabled = true
                            teacher.isEnabled = true
                            admin.isEnabled = true
                        }
                    }
                }
            }
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        super.onSaveInstanceState(outState)
        outState.putString("receipt", receipt)
    }
}

class PasswordRecoveryQueueActivity : BaseActivity() {
    private var cursor: Long? = null
    private val rows = mutableListOf<TeacherRecoveryItem>()
    private lateinit var status: TextView
    private lateinit var list: ListView
    private lateinit var refresh: MaterialButton
    private lateinit var more: MaterialButton
    private lateinit var labels: ArrayAdapter<String>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        setContentView(R.layout.activity_password_recovery_queue)
        findViewById<MaterialButton>(R.id.recoveryQueueBack).setOnClickListener { finish() }
        status = findViewById(R.id.recoveryQueueStatus)
        list = findViewById(R.id.recoveryQueueList)
        refresh = findViewById(R.id.recoveryQueueRefresh)
        more = findViewById(R.id.recoveryQueueMore)
        labels = ArrayAdapter(this, android.R.layout.simple_list_item_1, mutableListOf<String>())
        list.adapter = labels
        list.setOnItemClickListener { _, _, position, _ -> rows.getOrNull(position)?.let(::review) }
        refresh.setOnClickListener { load() }
        more.setOnClickListener { cursor?.let { load(it) } }
        load()
    }

    private fun render() {
        more.isVisible = cursor != null
        labels.clear()
        labels.addAll(rows.map { getString(R.string.recovery_queue_row, it.teacher_name, it.mobile_suffix, it.requested_at.replace('T', ' ').take(16)) })
    }

    private fun runOperation(block: suspend (PasswordRecoveryApi) -> Unit) {
        val api = secureRecoveryApi()
        if (api == null) {
            status.text = getString(R.string.recovery_https_required)
            return
        }
        list.isEnabled = false
        refresh.isEnabled = false
        more.isEnabled = false
        status.text = getString(R.string.recovery_loading)
        lifecycleScope.launch {
            try {
                block(api)
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                status.text = getString(when ((error as? HttpException)?.code()) {
                    400 -> R.string.recovery_invalid_reference
                    401, 403 -> R.string.recovery_admin_only
                    409 -> R.string.recovery_stale
                    429 -> R.string.recovery_rate_limit
                    else -> R.string.recovery_failed
                })
            } finally {
                list.isEnabled = true
                refresh.isEnabled = true
                more.isEnabled = true
            }
        }
    }

    private fun load(before: Long? = null) = runOperation { api ->
        val page = api.listTeacherRecoveries(before)
        if (before == null) rows.clear()
        rows.addAll(page.items)
        cursor = page.next_before
        render()
        status.text = getString(if (rows.isEmpty()) R.string.recovery_empty else R.string.recovery_queue_intro)
    }

    private fun review(row: TeacherRecoveryItem) {
        val dialog = MaterialAlertDialogBuilder(this)
            .setTitle(row.teacher_name)
            .setView(R.layout.dialog_password_recovery_reference)
            .setPositiveButton(R.string.recovery_approve, null)
            .setNeutralButton(R.string.recovery_reject) { _, _ ->
                MaterialAlertDialogBuilder(this).setMessage(R.string.recovery_confirm_reject)
                    .setPositiveButton(R.string.recovery_reject) { _, _ -> decide(row, false) }
                    .setNegativeButton(android.R.string.cancel, null).show()
            }
            .setNegativeButton(android.R.string.cancel, null)
            .show()
        val reference = requireNotNull(dialog.findViewById<TextInputEditText>(R.id.recoveryReference))
        dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE).setOnClickListener {
            val value = InputValidation.normalizeDigits(reference.text.toString()).replace("-", "")
            if (!value.matches(Regex("[0-9A-Fa-f]{16}"))) {
                reference.error = getString(R.string.recovery_invalid_reference)
            } else {
                dialog.dismiss()
                decide(row, true, value)
            }
        }
    }

    private fun decide(row: TeacherRecoveryItem, approve: Boolean, reference: String? = null) = runOperation { api ->
        api.decideTeacherRecovery(row.id, TeacherRecoveryDecision(approve, reference))
        rows.remove(row)
        render()
        status.text = getString(if (approve) R.string.recovery_approved else R.string.recovery_rejected)
    }
}
