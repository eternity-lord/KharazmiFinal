package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import android.view.View
import android.widget.*
import androidx.lifecycle.lifecycleScope
import com.google.android.material.textfield.TextInputEditText
import androidx.core.widget.doAfterTextChanged
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.text.DecimalFormat

// API Models for Student Portal
data class StudentOtpRequest(val mobile: String)
data class StudentLoginRequest(val mobile: String, val otp: String)
data class StudentLoginResponse(
    val status: String,
    val token: String? = null,
    val student_name: String? = null
)


class StudentPortalActivity : BaseActivity() {

    private lateinit var flipper: ViewFlipper
    private lateinit var etMobile: TextInputEditText
    private lateinit var etOtp: TextInputEditText
    private lateinit var btnRequestOtp: Button
    private lateinit var btnLoginPortal: Button
    private lateinit var llOtpContainer: View

    // Dashboard Views
    private lateinit var tvStudentName: TextView
    private lateinit var tvStudentCode: TextView
    private lateinit var tvWalletBalance: TextView
    private lateinit var tvTotalDebt: TextView

    // Accordion Links
    private lateinit var btnViewClasses: View
    private lateinit var btnViewAttendance: View
    private lateinit var btnViewGrades: View
    private lateinit var btnViewHomework: View
    private lateinit var btnViewExams: View
    private lateinit var btnViewInstallments: View
    private lateinit var btnViewNotifications: View

    private lateinit var api: StudentPortalApi
    private var otpMobile: String? = null
    private var busy = false
    private var authenticatedHere = false
    private lateinit var state: PeopleLoadState
    private var activeStudentProfile: ParentProfileResponse? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_student_portal)

        initViews()
        state = PeopleLoadState(this) { loadDashboard() }
        setupApi()
        setupListeners()
        if (savedInstanceState != null && savedInstanceState.getBoolean("portal_authenticated")) {
            val role = getSharedPreferences("UserCreds", Context.MODE_PRIVATE).getString("USER_SUB_ROLE", null)
            authenticatedHere = role == "student" && SecureLoginStore.getToken(this).isNotBlank()
            if (authenticatedHere) loadDashboard()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        // No OTP, token, verified mobile or child list is persisted by this screen.
        outState.putBoolean("portal_authenticated", authenticatedHere)
        super.onSaveInstanceState(outState)
    }

    private fun initViews() {
        flipper = findViewById(R.id.portalFlipper)
        etMobile = findViewById(R.id.etStudentMobile)
        etOtp = findViewById(R.id.etOtpCode)
        btnRequestOtp = findViewById(R.id.btnRequestOtp)
        btnLoginPortal = findViewById(R.id.btnLoginPortal)
        llOtpContainer = findViewById(R.id.llOtpContainer)

        tvStudentName = findViewById(R.id.tvStudentName)
        tvStudentCode = findViewById(R.id.tvStudentCode)
        tvWalletBalance = findViewById(R.id.tvStudentWalletBalance)
        tvTotalDebt = findViewById(R.id.tvStudentTotalDebt)

        btnViewClasses = findViewById(R.id.btnViewClasses)
        btnViewAttendance = findViewById(R.id.btnViewAttendance)
        btnViewGrades = findViewById(R.id.btnViewGrades)
        btnViewHomework = findViewById(R.id.btnViewHomework)
        btnViewExams = findViewById(R.id.btnViewExams)
        btnViewInstallments = findViewById(R.id.btnViewInstallments)
        btnViewNotifications = findViewById(R.id.btnViewNotifications)
    }

    private fun setupApi() {
        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(StudentPortalApi::class.java)
    }

    private fun setupListeners() {
        findViewById<Button>(R.id.btnPortalLogout).setOnClickListener {
            if (!busy) redesignAlertDialog(this).setTitle(R.string.set_logout_title)
                .setMessage(R.string.redesign_settings_logout_scope)
                .setNegativeButton(R.string.common_cancel, null)
                .setPositiveButton(R.string.redesign_settings_logout) { _, _ -> endPortalSession() }
                .show()
        }
        etMobile.doAfterTextChanged {
            if (!busy && otpMobile != null && normalizedPortalInput(it) != otpMobile) {
                resetOtp()
                state.ready()
            }
        }
        btnRequestOtp.setOnClickListener {
            val mobile = normalizedPortalInput(etMobile.text)
            if (mobile.length !in 10..11 || !mobile.all { it in '0'..'9' }) {
                etMobile.error = getString(R.string.portal_mobile_invalid)
                return@setOnClickListener
            }
            requestOtp(mobile)
        }
        etOtp.setOnEditorActionListener { _, action, event ->
            if (action == android.view.inputmethod.EditorInfo.IME_ACTION_GO ||
                event?.keyCode == android.view.KeyEvent.KEYCODE_ENTER) {
                if (event == null || event.action == android.view.KeyEvent.ACTION_DOWN) btnLoginPortal.performClick()
                true
            } else false
        }
        btnLoginPortal.setOnClickListener {
            val mobile = otpMobile ?: return@setOnClickListener
            val otp = normalizedPortalInput(etOtp.text)
            if (otp.length != 6 || !otp.all { it in '0'..'9' }) {
                etOtp.error = getString(R.string.portal_code_length)
                return@setOnClickListener
            }
            getSystemService(android.view.inputmethod.InputMethodManager::class.java)
                ?.hideSoftInputFromWindow(etOtp.windowToken, 0)
            verifyOtp(mobile, otp)
        }

        listOf(btnViewClasses to PortalSection.CLASSES, btnViewAttendance to PortalSection.ATTENDANCE,
            btnViewGrades to PortalSection.GRADES, btnViewHomework to PortalSection.HOMEWORK,
            btnViewExams to PortalSection.EXAMS, btnViewInstallments to PortalSection.INSTALLMENTS).forEach { (button, section) ->
            button.setOnClickListener { activeStudentProfile?.let { showPortalDetails(this, it, section) } }
        }
        fun hasPortalSession(): Boolean = authenticatedHere && activeStudentProfile != null &&
            getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", null) == "student"
        val badge = findViewById<TextView>(R.id.unreadEntryBadge)
        observeUnreadCount(eligible = ::hasPortalSession, load = ::loadNotificationUnread) {
            badge.showUnreadBadge(it, btnViewNotifications)
        }
        btnViewNotifications.setOnClickListener {
            if (!busy && hasPortalSession() && SecureLoginStore.getToken(this).isNotBlank()) {
                startActivity(android.content.Intent(this, NotificationCenterActivity::class.java))
            }
        }
    }

    private fun endPortalSession() = runRequest(onFailure = {}) {
        try {
            kotlinx.coroutines.withTimeoutOrNull(3000) {
                RetrofitClient.getInstance(this@StudentPortalActivity).create(AuthApi::class.java)
                    .logout(PushTokenRegistration.currentToken(this@StudentPortalActivity))
            }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (_: Exception) {
            // Local exit still takes effect if the server is unreachable.
        } finally {
            SecureLoginStore.clearToken(this)
            getSharedPreferences("UserCreds", Context.MODE_PRIVATE).edit().remove("USER_SUB_ROLE").apply()
            returnToLogin()
            state.ready()
        }
    }

    private fun resetOtp() {
        otpMobile = null
        etOtp.text?.clear()
        llOtpContainer.visibility = View.GONE
        btnRequestOtp.setText(R.string.redesign_portal_send_code)
    }

    private fun returnToLogin() {
        findViewById<TextView>(R.id.unreadEntryBadge).showUnreadBadge(null, btnViewNotifications)
        authenticatedHere = false
        activeStudentProfile = null
        resetOtp()
        flipper.visibility = View.VISIBLE
        flipper.displayedChild = 0
    }

    private fun runRequest(onFailure: (Int?) -> Unit, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        listOf(etMobile, etOtp, btnRequestOtp, btnLoginPortal).forEach { it.isEnabled = false }
        state.loading()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                onFailure((error as? HttpException)?.code())
            } finally {
                busy = false
                listOf(etMobile, etOtp, btnRequestOtp, btnLoginPortal).forEach { it.isEnabled = true }
                if (flipper.visibility == View.VISIBLE && flipper.displayedChild == 0 && otpMobile != null)
                    etOtp.requestFocus()
            }
        }
    }

    private fun requestOtp(mobile: String) {
        if (busy) return
        resetOtp()
        runRequest(onFailure = { code -> state.show(portalOtpError(code, verifying = false), canRetry = false) }) {
            api.requestOtp(StudentOtpRequest(mobile))
            otpMobile = mobile
            llOtpContainer.visibility = View.VISIBLE
            btnRequestOtp.setText(R.string.redesign_portal_resend)
            state.show(R.string.redesign_portal_code_sent, canRetry = false)
        }
    }

    private fun verifyOtp(mobile: String, otp: String) =
        runRequest(onFailure = { code ->
            state.show(portalOtpError(code, verifying = true), canRetry = false)
        }) {
            val res = api.studentLogin(StudentLoginRequest(mobile, otp))
            check(res.status == "success")
            etOtp.text?.clear()
            if (saveSession(res.token)) renderDashboard()
        }

    private fun saveSession(token: String?): Boolean {
        if (token.isNullOrBlank()) {
            returnToLogin()
            state.show(R.string.redesign_portal_sign_in_again, canRetry = false)
            return false
        }
        try {
            SecureLoginStore.saveToken(this, token)
        } catch (_: Exception) {
            returnToLogin()
            state.show(R.string.common_session_save_fail, canRetry = false)
            return false
        }
        getSharedPreferences("UserCreds", Context.MODE_PRIVATE).edit().putString("USER_SUB_ROLE", "student").apply()
        authenticatedHere = true
        PushTokenRegistration.refreshAndRegister(applicationContext)
        return true
    }

    private fun loadDashboard() {
        if (!authenticatedHere || busy) return
        flipper.visibility = View.GONE
        runRequest(::showDashboardError) { renderDashboard() }
    }

    private fun showDashboardError(code: Int?) {
        if (code == 401 || code == 403) {
            returnToLogin()
            state.show(if (code == 401) R.string.redesign_portal_sign_in_again else R.string.redesign_portal_access_denied,
                canRetry = false)
        } else state.failed(R.string.redesign_portal_profile_error)
    }

    private suspend fun renderDashboard() {
        activeStudentProfile = null
        flipper.visibility = View.GONE
        setupApi()
        val profile = try {
            api.getStudentProfile()
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            showDashboardError((error as? HttpException)?.code())
            return
        }
        activeStudentProfile = profile
        tvStudentName.text = getString(R.string.portal_person_name, profile.info.name)
        tvStudentCode.text = getString(R.string.portal_national, profile.info.national_code)
        val formatter = DecimalFormat("#,###")
        tvWalletBalance.text = getString(R.string.portal_money, formatter.format(profile.wallet.balance))
        tvTotalDebt.text = getString(R.string.portal_money, formatter.format(profile.wallet.total_debt))
        flipper.displayedChild = 1
        flipper.visibility = View.VISIBLE
        state.ready()
    }
}
