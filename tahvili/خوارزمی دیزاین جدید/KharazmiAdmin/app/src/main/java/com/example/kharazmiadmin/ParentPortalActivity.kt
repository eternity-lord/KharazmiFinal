package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import com.google.android.material.textfield.TextInputEditText
import androidx.core.widget.doAfterTextChanged
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.text.DecimalFormat

// API Models for Parent Portal
data class ParentOtpRequest(val mobile: String)

data class ParentLoginResponse(
    val status: String,
    val multiple_children: Boolean,
    val token: String? = null,
    val temp_token: String? = null,
    val student_name: String? = null,
    val children: List<ParentSimpleStudentItem>? = null
)

data class ParentSimpleStudentItem(
    val id: Int,
    val name: String
)

data class ParentLoginRequest(val mobile: String, val otp: String)
data class ChildSelectRequest(val temp_token: String, val student_id: Int)

data class ParentProfileResponse(
    val info: ParentStudentInfo,
    val classes: List<String>,
    val wallet: ParentWalletInfo,
    val grades: List<ParentGradeItem>,
    val attendance: List<ParentAttendanceItem>,
    val installments: List<ParentInstallmentItem>,
    val homework: List<ParentHomeworkItem>,
    val exams: List<ParentExamItem>,
    val upcoming_sessions: List<ParentUpcomingSessionItem>,
    val notifications: List<ParentNotificationItem>
)

data class ParentStudentInfo(val name: String, val national_code: String, val parent_mobile: String, val profile_image: String?, val id: Int? = null)
data class ParentWalletInfo(val balance: Long, val total_debt: Long)
data class ParentGradeItem(val course_name: String, val exam_title: String, val score: Float, val max_score: Float, val date: String, val description: String?)
data class ParentAttendanceItem(val date: String, val course_title: String, val status: String)
data class ParentInstallmentItem(val course_title: String, val amount: Long, val due_date: String, val is_paid: Boolean, val status: String, val paid_at: String)
data class ParentHomeworkItem(val course_title: String, val title: String, val due_date: String, val status: String)
data class ParentExamItem(val course_title: String, val title: String, val date: String, val max_score: Float)
data class ParentUpcomingSessionItem(val course_title: String, val date: String, val time: String)
data class ParentNotificationItem(val title: String, val body: String, val date: String)


class ParentPortalActivity : BaseActivity() {

    private lateinit var flipper: ViewFlipper
    private lateinit var etMobile: TextInputEditText
    private lateinit var etOtp: TextInputEditText
    private lateinit var btnRequestOtp: Button
    private lateinit var btnLoginPortal: Button
    private lateinit var llOtpContainer: View
    private lateinit var rvChildren: RecyclerView

    // Dashboard Views
    private lateinit var tvChildName: TextView
    private lateinit var tvChildCode: TextView
    private lateinit var btnSwitchChild: Button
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

    private lateinit var api: ParentPortalApi
    private var otpMobile: String? = null
    private var busy = false
    private var authenticatedHere = false
    private lateinit var state: PeopleLoadState
    private lateinit var childStatus: TextView
    private var childProfileName: String? = null
    private var canSwitchChild = false
    private lateinit var cancelChild: Button
    private var tempToken: String = ""
    private var activeChildProfile: ParentProfileResponse? = null
    private var multipleChildrenList: List<ParentSimpleStudentItem> = emptyList()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_parent_portal)

        initViews()
        state = PeopleLoadState(this) { loadDashboard() }
        setupApi()
        setupListeners()
        if (savedInstanceState != null && savedInstanceState.getBoolean("portal_authenticated")) {
            val role = getSharedPreferences("UserCreds", Context.MODE_PRIVATE).getString("USER_SUB_ROLE", null)
            authenticatedHere = role == "parent" && SecureLoginStore.getToken(this).isNotBlank()
            canSwitchChild = savedInstanceState.getBoolean("portal_can_switch")
            if (authenticatedHere) loadDashboard()
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        // No OTP, token, verified mobile or child list is persisted by this screen.
        outState.putBoolean("portal_authenticated", authenticatedHere)
        outState.putBoolean("portal_can_switch", authenticatedHere && canSwitchChild)
        super.onSaveInstanceState(outState)
    }

    private fun initViews() {
        flipper = findViewById(R.id.portalFlipper)
        etMobile = findViewById(R.id.etParentMobile)
        etOtp = findViewById(R.id.etOtpCode)
        btnRequestOtp = findViewById(R.id.btnRequestOtp)
        btnLoginPortal = findViewById(R.id.btnLoginPortal)
        llOtpContainer = findViewById(R.id.llOtpContainer)
        rvChildren = findViewById(R.id.rvChildren)
        childStatus = findViewById(R.id.tvPortalChildContext)
        cancelChild = findViewById(R.id.btnPortalChildCancel)

        tvChildName = findViewById(R.id.tvChildName)
        tvChildCode = findViewById(R.id.tvChildCode)
        btnSwitchChild = findViewById(R.id.btnSwitchChild)
        tvWalletBalance = findViewById(R.id.tvParentWalletBalance)
        tvTotalDebt = findViewById(R.id.tvParentTotalDebt)

        btnViewClasses = findViewById(R.id.btnViewClasses)
        btnViewAttendance = findViewById(R.id.btnViewAttendance)
        btnViewGrades = findViewById(R.id.btnViewGrades)
        btnViewHomework = findViewById(R.id.btnViewHomework)
        btnViewExams = findViewById(R.id.btnViewExams)
        btnViewInstallments = findViewById(R.id.btnViewInstallments)
        btnViewNotifications = findViewById(R.id.btnViewNotifications)

        rvChildren.layoutManager = LinearLayoutManager(this)
    }

    private fun setupApi() {
        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(ParentPortalApi::class.java)
    }

    private fun setupListeners() {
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
        btnSwitchChild.setOnClickListener {
            // select_child consumes temp_token. Switching requires a new OTP, not the old selection token.
            val mobile = otpMobile ?: normalizedPortalInput(etMobile.text)
            returnToLogin()
            etMobile.setText(mobile)
            state.show(R.string.redesign_portal_child_reverify, canRetry = false)
        }
        cancelChild.setOnClickListener {
            if (!busy) {
                returnToLogin()
                state.ready()
            }
        }

        listOf(btnViewClasses to PortalSection.CLASSES, btnViewAttendance to PortalSection.ATTENDANCE,
            btnViewGrades to PortalSection.GRADES, btnViewHomework to PortalSection.HOMEWORK,
            btnViewExams to PortalSection.EXAMS, btnViewInstallments to PortalSection.INSTALLMENTS).forEach { (button, section) ->
            button.setOnClickListener { activeChildProfile?.let { showPortalDetails(this, it, section) } }
        }
        fun hasPortalSession(): Boolean = authenticatedHere && activeChildProfile != null &&
            getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", null) == "parent"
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

    private fun resetOtp() {
        otpMobile = null
        etOtp.text?.clear()
        llOtpContainer.visibility = View.GONE
        btnRequestOtp.setText(R.string.redesign_portal_send_code)
    }

    private fun returnToLogin() {
        findViewById<TextView>(R.id.unreadEntryBadge).showUnreadBadge(null, btnViewNotifications)
        authenticatedHere = false
        activeChildProfile = null
        tempToken = ""
        multipleChildrenList = emptyList()
        rvChildren.adapter = null
        childProfileName = null
        canSwitchChild = false
        findViewById<View>(R.id.tvPortalAccountContext).visibility = View.GONE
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
            api.requestOtp(ParentOtpRequest(mobile))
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
            val res = api.parentLogin(ParentLoginRequest(mobile, otp))
            check(res.status == "success")
            etOtp.text?.clear()
            canSwitchChild = res.multiple_children
            if (res.multiple_children) {
                val token = res.temp_token.orEmpty()
                val children = res.children.orEmpty()
                check(token.isNotBlank() && children.isNotEmpty())
                tempToken = token
                multipleChildrenList = children
                rvChildren.adapter = ChildrenAdapter(children, ::selectChild)
                rvChildren.visibility = View.VISIBLE
                cancelChild.isEnabled = true
                childStatus.setText(R.string.redesign_portal_child_choose)
                flipper.displayedChild = 1
                state.ready()
            } else {
                childProfileName = res.student_name
                if (saveSession(res.token)) renderDashboard()
            }
        }

    private fun selectChild(child: ParentSimpleStudentItem) {
        if (busy || tempToken.isBlank() || child !in multipleChildrenList) return
        val selectionToken = tempToken
        activeChildProfile = null
        childProfileName = child.name
        runRequest(onFailure = { code ->
            if (authenticatedHere) showDashboardError(code)
            else if (code == 401 || code == null) {
                // The server may have consumed the single-use token before the response was lost.
                returnToLogin()
                state.show(R.string.redesign_portal_child_reverify, canRetry = false)
            } else {
                rvChildren.visibility = View.VISIBLE
                cancelChild.isEnabled = true
                childStatus.setText(R.string.redesign_portal_child_choose)
                state.show(R.string.pportal_child_error, canRetry = false)
            }
        }) {
            childStatus.text = getString(R.string.redesign_portal_child_loading, child.name)
            rvChildren.visibility = View.GONE
            cancelChild.isEnabled = false
            val res = api.selectChild(ChildSelectRequest(selectionToken, child.id))
            check(res.status == "success")
            tempToken = ""
            multipleChildrenList = emptyList()
            rvChildren.adapter = null
            if (saveSession(res.token)) renderDashboard()
        }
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
        getSharedPreferences("UserCreds", Context.MODE_PRIVATE).edit().putString("USER_SUB_ROLE", "parent").apply()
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
        activeChildProfile = null
        flipper.visibility = View.GONE
        childProfileName?.let { name ->
            val context = findViewById<TextView>(R.id.tvPortalAccountContext)
            context.text = getString(R.string.portal_person_name, name)
            context.visibility = View.VISIBLE
        }
        setupApi()
        val profile = try {
            api.getChildProfile()
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            showDashboardError((error as? HttpException)?.code())
            return
        }
        activeChildProfile = profile
        tvChildName.text = getString(R.string.portal_person_name, profile.info.name)
        tvChildCode.text = getString(R.string.portal_national, profile.info.national_code)
        val formatter = DecimalFormat("#,###")
        tvWalletBalance.text = getString(R.string.portal_money, formatter.format(profile.wallet.balance))
        tvTotalDebt.text = getString(R.string.portal_money, formatter.format(profile.wallet.total_debt))
        btnSwitchChild.visibility = if (canSwitchChild) View.VISIBLE else View.GONE
        findViewById<View>(R.id.tvPortalSwitchChildHint).visibility = btnSwitchChild.visibility
        flipper.displayedChild = 2
        flipper.visibility = View.VISIBLE
        state.ready()
        findViewById<View>(R.id.tvPortalAccountContext).visibility = View.GONE
    }
}

class ChildrenAdapter(
    private val list: List<ParentSimpleStudentItem>,
    private val onClick: (ParentSimpleStudentItem) -> Unit
) : RecyclerView.Adapter<ChildrenAdapter.VH>() {

    class VH(val button: MaterialButton) : RecyclerView.ViewHolder(button)

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH = VH(
        LayoutInflater.from(parent.context).inflate(R.layout.item_portal_child, parent, false) as MaterialButton
    )

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        holder.button.text = item.name
        holder.button.contentDescription = holder.button.context.getString(R.string.redesign_portal_choose_named, item.name)
        holder.button.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}
