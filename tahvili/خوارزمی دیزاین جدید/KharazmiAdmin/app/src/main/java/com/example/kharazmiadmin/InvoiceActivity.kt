package com.example.kharazmiadmin

import android.content.Intent
import android.content.Context
import android.os.Bundle
import android.print.PrintAttributes
import android.print.PrintManager
import android.webkit.WebView
import android.text.Editable
import android.text.TextWatcher
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.*
import androidx.core.text.htmlEncode
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.textfield.TextInputEditText
import kotlin.math.abs
import kotlinx.coroutines.*
import java.util.Locale
import java.util.UUID // FIX (audit-v2/idempotency): تولید کلید retry
import retrofit2.HttpException


class InvoiceActivity : BaseActivity() {

    private val receiptPdf = ReceiptPdfAction(this)

    // UI Components
    private lateinit var etSearch: TextInputEditText
    private lateinit var rvResults: RecyclerView
    private lateinit var cardInfo: View
    private lateinit var cardForm: View
    private lateinit var tvStName: TextView
    private lateinit var tvStClass: TextView
    private lateinit var tvUnpaid: TextView
    private lateinit var tvSelectedClass: TextView
    private lateinit var tvDebtTeacher: TextView
    private lateinit var tvDebtInstitute: TextView
    private lateinit var tvSessionInfo: TextView
    private lateinit var layoutSessions: View
    private lateinit var etSessionsCount: TextInputEditText
    private lateinit var tvSessionsHint: TextView
    private lateinit var etAmount: TextInputEditText
    private lateinit var etAmountInstitute: TextInputEditText
    private lateinit var tvSplitPaymentTotal: TextView
    private lateinit var tilAmount1: View
    private lateinit var tilAmount2: View
    private lateinit var etDesc: TextInputEditText
    private lateinit var rgPayment: RadioGroup
    private lateinit var rgTeacherPayment: RadioGroup
    private lateinit var layoutTeacherPaymentMethod: View
    private lateinit var tvPaymentMethodLabel: TextView
    private lateinit var layoutWallet: LinearLayout
    private lateinit var rgWallet: RadioGroup
    private lateinit var btnSubmit: Button
    private lateinit var tvDate: TextView
    private lateinit var paymentContent: View
    private lateinit var paymentError: TextView
    private lateinit var receiptState: PeopleLoadState
    private lateinit var receiptExit: Button
    private var retryReceipt: (() -> Unit)? = null
    private var paymentInProgress = false
    private var confirmationOpen = false
    private var enrollmentResolution: Job? = null
    private lateinit var searchStatus: TextView
    private lateinit var retrySearch: Button
    private var receiptReviewId: String? = null
    private var receiptReviewAdditional: IntArray = intArrayOf()
    private var pendingPaymentKey: String? = null // FIX (audit-v2/idempotency): کلید پرداختِ درراه — تا موفقیت زنده، بعد بازنشسته
    // وضعیت مالیِ «کلاسِ انتخاب‌شده» (فقط همان یک کلاس) + آخرین رسید سرور برای چاپ
    private var classStatus: StudentClassStatus? = null
    private var classStatusJob: Job? = null
    private var selectionGeneration = 0
    private var previewShares: Pair<Long, Long>? = null
    private var lastAutomaticAmounts = "" to ""
    private var currentClassTitle: String = ""
    private var pendingPaymentSig: String? = null // FIX (audit-v2/idempotency): امضای فرمِ همان پرداخت — تغییر فرم یعنی پرداخت تازه و کلید تازه

    // Logic Variables
    private lateinit var api: NewInvoiceApi
    private var searchJob: Job? = null
    private val lockedCourseId by lazy { intent.getIntExtra(EXTRA_LOCKED_COURSE_ID, -1) }
    private lateinit var rosterStatus: TextView
    private lateinit var rosterButton: Button
    private lateinit var rosterList: RecyclerView
    private val rosterAdapter = ClassInvoiceRosterAdapter(::selectScopedStudent)
    private var rosterGeneration = 0
    private var rosterClassTitle = ""
    private var requestedRosterEnrollmentId: Int? = null
    private var rosterJob: Job? = null
    private var selectedStudentId: Int = -1
    private var isAdmin: Boolean = false
    private var currentPersianDate: String = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_invoice)

        isAdmin = intent.getBooleanExtra(EXTRA_IS_ADMIN, false)

        initViews()
        setupApi()
        if (lockedCourseId > 0) {
            findViewById<View>(R.id.invoiceGeneralSearch).visibility = View.GONE
            findViewById<View>(R.id.invoiceScopedRoster).visibility = View.VISIBLE
        } else setupSearch()
        setupFormLogic()
        val restoredReceipt = savedInstanceState?.getString("invoice_review_receipt")
        if (isReprint()) {
            // FIX H16: فقط شناسه از Intent؛ بقیه تازه از سرور (ضد-جعل + ضد-stale). IS_MODIFIED فقط مهر نمایشی است.
            val id = intent.getStringExtra("RECEIPT_ID") ?: ""
            val isModified = intent.getBooleanExtra("IS_MODIFIED", false)
            loadAndShowReceipt(id, getString(R.string.invoice_reprint_title), isModified)
        } else if (restoredReceipt != null) {
            loadAndShowReceipt(restoredReceipt, getString(R.string.receipt_payment_success),
                additionalIds = savedInstanceState?.getIntArray("invoice_review_additional")?.toList().orEmpty())
        } else {
            applyPrefill(intent, savedInstanceState?.getInt(STATE_ROSTER_ENROLLMENT)?.takeIf { it > 0 })
        }
    }

    override fun onSaveInstanceState(outState: Bundle) {
        requestedRosterEnrollmentId?.let { outState.putInt(STATE_ROSTER_ENROLLMENT, it) }
        receiptReviewId?.let { outState.putString("invoice_review_receipt", it) }
        outState.putIntArray("invoice_review_additional", receiptReviewAdditional)
        super.onSaveInstanceState(outState)
    }

    private fun initViews() {
        etSearch = findViewById(R.id.etSearch)
        rosterStatus = findViewById(R.id.tvInvoiceRosterStatus)
        rosterButton = findViewById(R.id.btnInvoiceRoster)
        rosterList = findViewById(R.id.rvInvoiceClassRoster)
        rosterList.layoutManager = LinearLayoutManager(this)
        rosterList.adapter = rosterAdapter
        rosterList.itemAnimator = null
        searchStatus = findViewById(R.id.tvInvoiceSearchStatus)
        retrySearch = findViewById(R.id.btnInvoiceSearchRetry)
        rvResults = findViewById(R.id.rvSearchResults)
        cardInfo = findViewById(R.id.cardStudentInfo)
        cardForm = findViewById(R.id.cardPaymentForm)
        tvStName = findViewById(R.id.tvStName)
        tvStClass = findViewById(R.id.tvStClass)
        tvUnpaid = findViewById(R.id.tvUnpaidSessions)
        tvSelectedClass = findViewById(R.id.tvSelectedClass)
        tvDebtTeacher = findViewById(R.id.tvDebtTeacher)
        tvDebtInstitute = findViewById(R.id.tvDebtInstitute)
        tvSessionInfo = findViewById(R.id.tvSessionInfo)
        layoutSessions = findViewById(R.id.layoutSessions)
        etSessionsCount = findViewById(R.id.etSessionsCount)
        tvSessionsHint = findViewById(R.id.tvSessionsHint)
        etAmount = findViewById(R.id.etAmount)
        etAmountInstitute = findViewById(R.id.etAmountInstitute)
        tvSplitPaymentTotal = findViewById(R.id.tvSplitPaymentTotal)
        tilAmount1 = findViewById(R.id.tilAmount1)
        tilAmount2 = findViewById(R.id.tilAmount2)
        etDesc = findViewById(R.id.etDesc)
        rgPayment = findViewById(R.id.rgPaymentMethod)
        rgTeacherPayment = findViewById(R.id.rgTeacherPaymentMethod)
        layoutTeacherPaymentMethod = findViewById(R.id.layoutTeacherPaymentMethod)
        tvPaymentMethodLabel = findViewById(R.id.tvPaymentMethodLabel)
        layoutWallet = findViewById(R.id.layoutWalletSelector)
        rgWallet = findViewById(R.id.rgTargetWallet)
        btnSubmit = findViewById(R.id.btnSubmit)
        tvDate = findViewById(R.id.tvDate)
        paymentContent = findViewById(R.id.invoicePaymentContent)
        paymentError = findViewById(R.id.tvInvoiceSubmitError)
        receiptExit = findViewById(R.id.btnLeaveInvoiceReceipt)
        receiptState = PeopleLoadState(this) { retryReceipt?.invoke() }
        receiptExit.setText(if (isReprint()) R.string.common_cancel else R.string.redesign_invoice_new)
        receiptExit.setOnClickListener { finishReceiptReview() }
        findViewById<TextView>(R.id.tvInvoicePageTitle).setText(
            if (isReprint()) R.string.invoice_reprint_title else R.string.ds_inv_page_title)

        rvResults.layoutManager = LinearLayoutManager(this)

        currentPersianDate = getSimplePersianDate()
        tvDate.text = getString(R.string.invoice_date, currentPersianDate)

        if (isAdmin) {
            layoutWallet.visibility = View.VISIBLE
            layoutSessions.visibility = View.VISIBLE   // «ثبت حواله برای چند جلسه» فقط برای ادمین
            etAmount.doAfterTextChanged { updateSplitPaymentTotal() }
            etAmountInstitute.doAfterTextChanged { updateSplitPaymentTotal() }
            setupWalletBothLogic()
            rgWallet.check(R.id.rbWalletInstitute)
            etSessionsCount.addTextChangedListener(object : TextWatcher {
                override fun afterTextChanged(s: Editable?) { recomputeAmountsFromSessions() }
                override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
                override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
            })
        } else {
            layoutWallet.visibility = View.GONE
            layoutSessions.visibility = View.GONE
        }
    }

    private fun setupWalletBothLogic() {
        rgWallet.setOnCheckedChangeListener { _, checkedId ->
            val isBoth = checkedId == R.id.rbWalletBoth
            tilAmount2.visibility = if (isBoth) View.VISIBLE else View.GONE
            layoutTeacherPaymentMethod.visibility = tilAmount2.visibility
            tvPaymentMethodLabel.setText(if (isBoth) R.string.invoice_method_institute_label else R.string.ds_inv_method_label)
            val label = if (checkedId == R.id.rbWalletInstitute) R.string.invoice_hint_institute else R.string.invoice_hint_teacher
            (tilAmount1 as? com.google.android.material.textfield.TextInputLayout)?.hint = getString(label)
            recomputeAmountsFromSessions()
        }
    }

    private fun updateSplitPaymentTotal() {
        val teacher = InputValidation.nonNegativeAmount(etAmount.text.toString())
        val institute = InputValidation.nonNegativeAmount(etAmountInstitute.text.toString())
        val total = if (teacher != null && institute != null) {
            if (teacher == 0L && institute == 0L) 0L else InputValidation.paymentTotal(teacher, institute)
        } else null
        if (rgWallet.checkedRadioButtonId == R.id.rbWalletBoth && total != null) {
            tvSplitPaymentTotal.text = getString(R.string.invoice_split_total, String.format(Locale.getDefault(), "%,d", total))
            tvSplitPaymentTotal.visibility = View.VISIBLE
        } else tvSplitPaymentTotal.visibility = View.GONE
    }

    private fun applyWalletAmounts(shares: Pair<Long, Long>?) {
        val teacher = shares?.first?.coerceAtLeast(0L)?.toString().orEmpty()
        val institute = shares?.second?.coerceAtLeast(0L)?.toString().orEmpty()
        val wallet = if (isAdmin) rgWallet.checkedRadioButtonId else R.id.rbWalletTeacher
        lastAutomaticAmounts = when (wallet) {
            R.id.rbWalletInstitute -> institute to ""
            R.id.rbWalletBoth -> teacher to institute
            else -> teacher to ""
        }
        etAmount.setText(lastAutomaticAmounts.first)
        etAmountInstitute.setText(lastAutomaticAmounts.second)
        etAmount.error = null
        etAmountInstitute.error = null
        if (isAdmin) updateSplitPaymentTotal()
    }

    private fun applyClassDueAmounts() {
        val status = classStatus
        applyWalletAmounts(if (status == null) previewShares else status.due_to_teacher to status.due_to_institute)
    }

    /**
     * «حواله برای N جلسه»: مبلغ از فهرست جلسه‌های پرداخت‌نشدهٔ همین کلاس (قدیمی‌ترین اول) محاسبه می‌شود؛
     * اگر N بیشتر از جلسه‌های مانده باشد، مازاد پیش‌پرداخت با نرخ آخرین جلسه حساب می‌شود.
     * فقط فیلدهای مبلغ را پر می‌کند؛ ادمین می‌تواند دستی اصلاح کند. سرور مبلغ را بر اساس همان چیزی که
     * فرستاده می‌شود ثبت می‌کند (تعداد جلسه فقط توضیح گزارشی است).
     */
    private fun recomputeAmountsFromSessions() {
        if (!isAdmin) return
        val n = etSessionsCount.text?.toString()?.trim()?.toIntOrNull()
        val status = classStatus
        if (n == null || n !in 1..1000 || status == null || status.sessions_billed == null) {
            tvSessionsHint.text = getString(R.string.invoice_sessions_help_default)
            applyClassDueAmounts()
            return
        }
        val items = status.unpaid_session_items.orEmpty()
        val used = items.take(n)
        var teacherSum = used.sumOf { it.remaining_teacher }
        var instituteSum = used.sumOf { it.remaining_institute }
        val extra = n - used.size
        if (extra > 0) {
            teacherSum += extra * (status.session_unit_teacher ?: 0L)
            instituteSum += extra * (status.session_unit_institute ?: 0L)
        }
        applyWalletAmounts(teacherSum to instituteSum)
        val walletName = when (rgWallet.checkedRadioButtonId) {
            R.id.rbWalletTeacher -> getString(R.string.invoice_wallet_teacher)
            R.id.rbWalletBoth -> getString(R.string.invoice_wallet_both, String.format("%,d", teacherSum),
                String.format("%,d", instituteSum), String.format("%,d", teacherSum + instituteSum))
            else -> getString(R.string.invoice_wallet_institute)
        }
        var hint = getString(
            R.string.invoice_sessions_help_calc, n.toString(),
            String.format("%,d", teacherSum), String.format("%,d", instituteSum), String.format("%,d", teacherSum + instituteSum)
        )
        if (extra > 0) hint += getString(R.string.invoice_sessions_help_prepay, extra.toString())
        hint += "\n" + getString(R.string.invoice_sessions_help_wallet, walletName)
        tvSessionsHint.text = hint
    }

    private fun setupApi() {
        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(NewInvoiceApi::class.java)
    }

    private fun setupSearch() {
        etSearch.doAfterTextChanged { text -> searchStudentsAndClasses(text?.toString().orEmpty().trim(), debounce = true) }
        retrySearch.setOnClickListener { searchStudentsAndClasses(etSearch.text?.toString().orEmpty().trim(), debounce = false) }
    }

    private fun searchStudentsAndClasses(query: String, debounce: Boolean) {
        searchJob?.cancel()
        rvResults.visibility = View.GONE
        retrySearch.visibility = View.GONE
        searchStatus.visibility = if (query.isBlank()) View.GONE else View.VISIBLE
        if (query.isBlank()) return
        searchStatus.setText(R.string.redesign_people_loading)
        searchJob = lifecycleScope.launch {
            try {
                if (debounce) delay(400)
                val results = api.searchAdvanced(query)
                ensureActive()
                if (results.isEmpty()) {
                    searchStatus.setText(R.string.redesign_invoice_search_empty)
                } else {
                    searchStatus.visibility = View.GONE
                    rvResults.adapter = SearchAdapter(results) { item -> onItemSelected(item) }
                    rvResults.visibility = View.VISIBLE
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                searchStatus.setText(R.string.redesign_invoice_search_error)
                retrySearch.visibility = View.VISIBLE
            }
        }
    }

    private fun onItemSelected(item: AdvancedSearchItem) {
        if (paymentInProgress) return
        rvResults.visibility = View.GONE
        etSearch.setText("")

        resetPaymentSelection()
        if (item.type == "student") {
            fetchStudentClasses(item.id, item.title)
        } else {
            val label = EnrollmentLabels.classTitle(this, item.title, item.course_code)
            showClassStudentsDialog(label, item.students_in_class, item.id)
        }
    }

    private fun fetchStudentClasses(studentId: Int, studentName: String) {
        val generation = selectionGeneration
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val fullProfile = api.getFullStudentProfile(studentId)
                // The profile is the picker source, but the authoritative amount is
                // the class-status endpoint. Refresh each active enrollment by its
                // own course before rendering the popup so another class' wallet
                // can never be copied into this row (and a stale/legacy profile
                // cannot turn every row into zero).
                val enrollments = fullProfile.enrollments.map { enrollment ->
                    try {
                        val status = api.getStudentClassStatus(studentId, enrollment.course_id, null)
                        enrollment.copy(
                            debt = status.remaining_tuition
                                ?: (status.due_to_teacher + status.due_to_institute),
                            total_debt = status.remaining_tuition
                                ?: (status.due_to_teacher + status.due_to_institute),
                            debt_teacher = status.due_to_teacher,
                            debt_institute = status.due_to_institute,
                            teacher_name = status.teacher_name ?: enrollment.teacher_name,
                            // شمارش جلسه‌ی همین کلاس؛ null (سرور قدیمی) عمداً null می‌ماند تا اپ هشدار بدهد
                            sessions_billed = status.sessions_billed,
                            sessions_held = status.sessions_held,
                            unpaid_sessions = status.unpaid_sessions,
                            contract_only = status.contract_only,
                        )
                    } catch (error: Exception) {
                        if (error is kotlinx.coroutines.CancellationException) throw error
                        // Keep the profile row as a fail-soft fallback; the exact
                        // status is loaded again after the user picks the class.
                        enrollment
                    }
                }
                withContext(Dispatchers.Main) {
                    if (generation != selectionGeneration) return@withContext
                    // سرور قدیمی شمارش جلسه/نام معلم هر کلاس را نمی‌فرستد و ممکن است بدهی را هنوز
                    // جمع دو کلاس حساب کند؛ به‌جای نمایش بی‌صدا، صریح هشدار بده.
                    if (enrollments.isNotEmpty() && enrollments.any { it.sessions_billed == null }) {
                        Toast.makeText(this@InvoiceActivity, getString(R.string.invoice_stale_server), Toast.LENGTH_LONG).show()
                    }
                    when {
                        // FIX(invoice): انتخاب از داده‌ی واقعی (enrollment_id/course_id) — دیگر متن نمایشی parse نمی‌شود
                        enrollments.size == 1 -> {
                            val en = enrollments[0]
                            loadStudentClassStatus(studentId, studentName, EnrollmentLabels.classTitle(this@InvoiceActivity, en), courseId = en.course_id)
                        }
                        enrollments.size > 1 -> {
                            showEnrollmentPickerDialog(studentName, enrollments) { en ->
                                loadStudentClassStatus(studentId, studentName, EnrollmentLabels.classTitle(this@InvoiceActivity, en), courseId = en.course_id)
                            }
                        }
                        fullProfile.classes.isEmpty() -> {
                            Toast.makeText(this@InvoiceActivity, getString(R.string.invoice_no_enrollment), Toast.LENGTH_SHORT).show()
                        }
                        else -> {
                            // مسیر قدیمی (سرور بدون فیلد enrollments): نام نمایشی + کد داخل پرانتز
                            val classNames = fullProfile.classes.toTypedArray()
                            redesignAlertDialog(this@InvoiceActivity)
                                .setTitle(getString(R.string.invoice_pick_class, studentName))
                                .setItems(classNames) { _, which ->
                                    val selectedClassStr = classNames[which]
                                    // استخراج کد کلاس از داخل پرانتز
                                    val courseCode = selectedClassStr.substringAfter("کد: ").substringBefore(")")
                                    loadStudentClassStatus(studentId, studentName, selectedClassStr, courseCode = courseCode)
                                }
                                .show()
                        }
                    }
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                android.util.Log.e("InvoiceActivity", "fetchStudentClasses failed", e)
            }
        }
    }

    private var selectedCourseId: Int = -1
    private var selectedEnrollmentId: Int? = null

    // FIX(invoice): یکی از دو مسیر — courseId واقعی (داده‌ی جدید سرور) یا courseCode قدیمی (سازگاری)
    private fun loadStudentClassStatus(studentId: Int, studentName: String, className: String,
        courseId: Int? = null, courseCode: String? = null, expectedEnrollmentId: Int? = null) {
        resetPaymentSelection()
        selectedStudentId = studentId
        selectedCourseId = courseId ?: -1
        cardInfo.visibility = View.VISIBLE
        cardForm.visibility = View.VISIBLE
        tvStName.text = studentName
        tvStClass.text = className
        currentClassTitle = className
        tvSelectedClass.text = getString(R.string.invoice_selected_class, className)
        tvUnpaid.text = ""
        tvDebtTeacher.text = ""
        tvDebtInstitute.text = ""
        if (expectedEnrollmentId != null) cardForm.visibility = View.GONE
        resolveEnrollmentIdAsync(studentId, courseId, courseCode, expectedEnrollmentId)
    }

    private fun resetPaymentSelection() {
        selectionGeneration++
        enrollmentResolution?.cancel()
        classStatusJob?.cancel()
        selectedEnrollmentId = null
        selectedStudentId = -1
        selectedCourseId = -1
        classStatus = null
        previewShares = null
        currentClassTitle = ""
        tvSessionInfo.visibility = View.GONE
        cardInfo.visibility = View.GONE
        cardForm.visibility = View.GONE
        etSessionsCount.setText("")
        applyWalletAmounts(null)
    }

    /**
     * نمایش وضعیت مالیِ «همین یک کلاس»: پرداخت‌شده، بدهی به معلم (با نام معلم) و آموزشگاه، و
     * «این مبلغ برای چند جلسه است؟» بالای بدهی‌ها. هیچ عددی از کلاس دیگر یا کیف کل وارد نمی‌شود.
     */
    private fun renderClassStatus(status: StudentClassStatus, className: String, setDefaultAmount: Boolean) {
        classStatus = status
        val teacherName = status.teacher_name?.trim().orEmpty()
        val title = status.course_title?.takeIf { it.isNotBlank() }
        currentClassTitle = if (title != null) EnrollmentLabels.classTitle(this, title, status.course_code) else className
        val formattedPaidTeacher = String.format("%,d", status.paid_to_teacher)
        val signTeacher = if (status.due_to_teacher > 0) "−" else if (status.due_to_teacher < 0) "+" else ""
        val signInstitute = if (status.due_to_institute > 0) "−" else if (status.due_to_institute < 0) "+" else ""

        val formattedDueTeacher = String.format("%,d", abs(status.due_to_teacher))
        val formattedDueInstitute = String.format("%,d", abs(status.due_to_institute))
        val identity = if (title != null) EnrollmentLabels.classIdentity(this, title, status.course_code, teacherName)
            else EnrollmentLabels.classIdentity(this, className, null, teacherName)
        tvSelectedClass.text = getString(R.string.invoice_selected_class, identity)
        tvUnpaid.text = getString(R.string.invoice_paid_teacher, formattedPaidTeacher)
        tvStClass.text = identity

        tvDebtTeacher.text = if (teacherName.isNotEmpty())
            getString(R.string.invoice_due_teacher_named, signTeacher, formattedDueTeacher, teacherName)
        else getString(R.string.invoice_due_teacher, signTeacher, formattedDueTeacher)
        tvDebtInstitute.text = getString(R.string.invoice_due_institute, signInstitute, formattedDueInstitute)

        // «برای چند جلسه؟» — بالای بدهی‌ها. سرور قدیمی (sessions_billed == null) → هشدار به‌جای حدس.
        val whoTeacher = teacherName.ifEmpty { getString(R.string.common_unknown_class) }
        tvSessionInfo.text = when {
            status.sessions_billed == null -> getString(R.string.invoice_stale_server)
            status.contract_only -> getString(R.string.invoice_session_info_contract, className, whoTeacher)
            status.sessions_billed == 0 -> getString(R.string.invoice_session_info_none, className, whoTeacher)
            (status.unpaid_sessions ?: 0) == 0 ->
                getString(R.string.invoice_session_info_settled, status.sessions_billed.toString(), className, whoTeacher)
            else -> getString(
                R.string.invoice_session_info, status.unpaid_sessions.toString(), className, whoTeacher,
                status.sessions_billed.toString()
            )
        }
        tvSessionInfo.visibility = View.VISIBLE

        if (setDefaultAmount) {
            if (isAdmin) recomputeAmountsFromSessions() else applyClassDueAmounts()
        }
    }

    private fun resolveEnrollmentIdAsync(studentId: Int, courseId: Int?, courseCode: String? = null,
        expectedEnrollmentId: Int? = null) {
        classStatusJob?.cancel()
        val generation = selectionGeneration
        classStatusJob = lifecycleScope.launch {
            try {
                val status = api.getStudentClassStatus(studentId, courseId, courseCode)
                ensureActive()
                if (generation != selectionGeneration || selectedStudentId != studentId) return@launch
                if (expectedEnrollmentId != null) {
                    if (!ClassInvoiceSelection.matches(status, lockedCourseId, expectedEnrollmentId)) {
                        showScopedRosterStatus(R.string.invoice_roster_due_error)
                        return@launch
                    }
                    val payable = status.copy(
                        due_to_teacher = status.payable_teacher ?: status.due_to_teacher,
                        due_to_institute = status.payable_institute ?: status.due_to_institute,
                    )
                    selectedEnrollmentId = expectedEnrollmentId
                    if (isAdmin) {
                        rgWallet.check(when {
                            payable.due_to_teacher > 0 && payable.due_to_institute > 0 -> R.id.rbWalletBoth
                            payable.due_to_teacher > 0 -> R.id.rbWalletTeacher
                            else -> R.id.rbWalletInstitute
                        })
                    }
                    val unpaid = payable.unpaid_sessions ?: 0
                    etDesc.setText(if (unpaid > 0) getString(R.string.invoice_desc_settle, unpaid)
                        else getString(R.string.invoice_desc_tuition))
                    renderClassStatus(payable, rosterClassTitle, setDefaultAmount = true)
                    rosterStatus.text = getString(R.string.invoice_selected_class, rosterClassTitle)
                    cardForm.visibility = View.VISIBLE
                    return@launch
                }
                if (courseId != null && status.course_id != null && status.course_id != courseId) {
                    selectedEnrollmentId = null
                    return@launch
                }
                selectedEnrollmentId = status.enrollment_id ?: selectedEnrollmentId
                selectedCourseId = status.course_id ?: selectedCourseId
                val currentAmounts = etAmount.text.toString() to etAmountInstitute.text.toString()
                renderClassStatus(status, currentClassTitle, setDefaultAmount = currentAmounts == lastAutomaticAmounts)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                if (expectedEnrollmentId != null && generation == selectionGeneration) {
                    showScopedRosterStatus(R.string.invoice_roster_due_error)
                }
                android.util.Log.e("InvoiceActivity", "Class dues lookup failed", e)
            }
        }
    }

    private fun showClassStudentsDialog(className: String, students: List<SimpleStudentItem>?, courseId: Int) {
        if (students.isNullOrEmpty()) {
            Toast.makeText(this, getString(R.string.invoice_class_empty), Toast.LENGTH_SHORT).show()
            return
        }

        val names = students.map { student ->
            val teacherDebt = student.debtTeacher
            val instituteDebt = student.debtInstitute
            val teacher = student.teacher_name?.trim().orEmpty()
            // نام معلم جلوی «بدهی به معلم» و تعداد جلسهٔ پرداخت‌نشدهٔ همین کلاس (اگر سرور فرستاده باشد)
            val base = if (teacher.isNotEmpty())
                getString(R.string.invoice_student_row_named, student.name, teacher, String.format("%,d", teacherDebt), String.format("%,d", instituteDebt))
            else getString(R.string.invoice_student_row, student.name, String.format("%,d", teacherDebt), String.format("%,d", instituteDebt))
            val unpaid = student.unpaid_sessions
            if (unpaid != null && unpaid > 0) base + getString(R.string.invoice_student_row_sessions, unpaid.toString()) else base
        }.toTypedArray()

        redesignAlertDialog(this)
            .setTitle(getString(R.string.invoice_pick_student, className))
            .setItems(names) { _, which ->
                val selected = students[which]
                // عنوان کلاس همراه با کد (نه فقط «کلاس: ریاضی») تا دو کلاس هم‌نام از هم جدا بمانند
                val classLabel = if (!selected.course_title.isNullOrBlank())
                    EnrollmentLabels.classTitle(this, selected.course_title, selected.course_code)
                else className
                fillStudentData(
                    selected.id,
                    selected.name,
                    classLabel,
                    0,
                    selected.debtTeacher,
                    selected.debtInstitute,
                    courseId
                )
            }
            .show()
    }

    private fun fillStudentData(id: Int, name: String, className: String, unpaid: Int, debtTeacherVal: Long = 0, debtInstituteVal: Long = 0, courseId: Int = -1) {
        resetPaymentSelection()
        selectedStudentId = id
        selectedCourseId = courseId
        cardInfo.visibility = View.VISIBLE
        cardForm.visibility = View.VISIBLE

        tvStName.text = name
        tvStClass.text = className
        currentClassTitle = className
        // در ثبت سریع هم بدهی کل نمایش داده نمی‌شود؛ فقط دو سهم همین کلاس نمایش داده می‌شوند.
        tvSelectedClass.text = getString(R.string.invoice_selected_class, className)
        previewShares = debtTeacherVal to debtInstituteVal
        tvDebtTeacher.visibility = View.VISIBLE
        tvDebtTeacher.text = getString(R.string.invoice_debt_teacher, String.format("%,d", debtTeacherVal))
        tvDebtInstitute.visibility = View.VISIBLE
        tvDebtInstitute.text = getString(R.string.invoice_debt_institute, String.format("%,d", debtInstituteVal))
        tvUnpaid.text = getString(R.string.invoice_unpaid, unpaid)

        applyClassDueAmounts()
        val defaultDesc = if (unpaid > 0) getString(R.string.invoice_desc_settle, unpaid) else getString(R.string.invoice_desc_tuition)
        etDesc.setText(defaultDesc)
        // اگر کلاس مشخص است، enrollment دقیق را برای لینک پرداخت resolve می‌کنیم (fail-soft)
        if (courseId != -1) resolveEnrollmentIdAsync(id, courseId)
    }

    private fun loadScopedRoster(preferredEnrollmentId: Int? = null) {
        rosterJob?.cancel()
        val generation = ++rosterGeneration
        resetPaymentSelection()
        requestedRosterEnrollmentId = preferredEnrollmentId
        showScopedRosterStatus(R.string.invoice_roster_loading)
        setScopedRosterEnabled(false)
        rosterJob = lifecycleScope.launch {
            try {
                val roster = RetrofitClient.getInstance(this@InvoiceActivity).create(ClassDetailApi::class.java)
                    .getClassStudentsFull(lockedCourseId)
                ensureActive()
                check(roster.course_info.id == lockedCourseId)
                rosterClassTitle = EnrollmentLabels.classTitle(this@InvoiceActivity, roster.course_info.title, roster.course_info.code)
                val rows = ClassInvoiceSelection.rank(roster.students)
                val selected = ClassInvoiceSelection.default(rows, preferredEnrollmentId)
                rosterButton.setText(R.string.invoice_roster_refresh)
                rosterButton.setOnClickListener { loadScopedRoster(requestedRosterEnrollmentId) }
                rosterAdapter.submitList(rows) {
                    if (generation != rosterGeneration || isDestroyed) return@submitList
                    rosterList.visibility = if (rows.isEmpty()) View.GONE else View.VISIBLE
                    rosterAdapter.setInteractive(true)
                    if (selected == null) showScopedRosterStatus(R.string.invoice_class_empty)
                    else selectScopedStudent(selected)
                }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                rosterList.visibility = View.GONE
                showScopedRosterStatus(R.string.invoice_roster_load_error)
                rosterButton.setText(R.string.invoice_roster_retry)
                rosterButton.setOnClickListener { loadScopedRoster(preferredEnrollmentId) }
            } finally {
                if (isActive) rosterButton.isEnabled = true
            }
        }
    }

    private fun showScopedRosterStatus(message: Int) {
        rosterStatus.text = if (rosterClassTitle.isBlank()) getString(message)
            else getString(R.string.invoice_roster_state_with_class, rosterClassTitle, getString(message))
    }

    private fun selectScopedStudent(student: StudentFullItem) {
        requestedRosterEnrollmentId = student.enrollment_id
        rosterAdapter.select(student.enrollment_id)
        showScopedRosterStatus(R.string.invoice_roster_checking)
        loadStudentClassStatus(student.student_id, student.student_name, rosterClassTitle,
            courseId = lockedCourseId, expectedEnrollmentId = student.enrollment_id)
    }

    private fun setScopedRosterEnabled(enabled: Boolean) {
        rosterButton.isEnabled = enabled
        rosterAdapter.setInteractive(enabled)
    }

    private fun applyPrefill(intent: Intent, preferredEnrollmentId: Int?) {
        if (lockedCourseId > 0 && intent.getStringExtra("MODE") != "REPRINT") {
            rosterClassTitle = intent.getStringExtra(EXTRA_PREFILL_CLASS_NAME).orEmpty()
            loadScopedRoster(preferredEnrollmentId)
            return
        }
        val prefillStudentId = intent.getIntExtra(EXTRA_PREFILL_STUDENT_ID, -1)
        if (prefillStudentId != -1) {
            val name = intent.getStringExtra(EXTRA_PREFILL_STUDENT_NAME) ?: ""
            val className = intent.getStringExtra(EXTRA_PREFILL_CLASS_NAME) ?: getString(R.string.common_unknown_class)
            val debtTeacherVal = intent.getLongExtra(EXTRA_PREFILL_DEBT_TEACHER, 0L)
            val debtInstituteVal = intent.getLongExtra(EXTRA_PREFILL_DEBT_INSTITUTE, 0L)
            val unpaid = intent.getIntExtra(EXTRA_PREFILL_UNPAID_SESSIONS, 0)
            val prefillEnrollmentId = intent.getIntExtra(EXTRA_PREFILL_ENROLLMENT_ID, -1)
            val prefillCourseId = intent.getIntExtra(EXTRA_PREFILL_COURSE_ID, -1)
            fillStudentData(prefillStudentId, name, className, unpaid, debtTeacherVal, debtInstituteVal)
            // FIX(invoice): پروفایل شناسه‌ی واقعی enrollment را می‌فرستد (تک‌کلاسه) یا نتیجه‌ی
            // پیکر انتخاب کلاس را (چندکلاسه) — فیش به همین enrollment وصل می‌شود.
            if (prefillEnrollmentId > 0) {
                selectedEnrollmentId = prefillEnrollmentId
                if (prefillCourseId > 0) selectedCourseId = prefillCourseId
            }
            // بدهی دقیق + «برای چند جلسه» + نام معلم همان کلاس (نه اعداد خام Intent)
            if (prefillCourseId > 0) resolveEnrollmentIdAsync(prefillStudentId, prefillCourseId)
        }

        intent.getStringExtra(EXTRA_PREFILL_SEARCH_NAME)?.takeIf { it.isNotBlank() }?.let { query ->
            etSearch.post {
                etSearch.setText(query)
                etSearch.setSelection(query.length)
            }
        }
    }

    private fun setupFormLogic() {
        btnSubmit.setOnClickListener {
            if (paymentInProgress || confirmationOpen) return@setOnClickListener
            paymentError.visibility = View.GONE
            if (classStatusJob?.isActive == true || enrollmentResolution?.isActive == true) {
                Toast.makeText(this, getString(R.string.invoice_loading_dues), Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            if (lockedCourseId > 0 && (selectedCourseId != lockedCourseId || selectedEnrollmentId == null
                        || selectedEnrollmentId != requestedRosterEnrollmentId)) {
                Toast.makeText(this, R.string.invoice_class_lookup_failed, Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            val amountStr = etAmount.text.toString()
            if (selectedStudentId == -1 || amountStr.isEmpty()) {
                etAmount.error = getString(R.string.invoice_amount_empty)
                etAmount.requestFocus()
                return@setOnClickListener
            }

            val payMethod = paymentMethod(rgPayment.checkedRadioButtonId)

            // ✅ باگ 2 فیکس: هندل صریح rbWalletBoth -> targetWallet = "both"
            var targetWallet = "teacher"
            var amountTeacher: Long? = null
            var amountInstitute: Long? = null

            if (isAdmin) {
                targetWallet = when(rgWallet.checkedRadioButtonId) {
                    R.id.rbWalletInstitute -> "institute"
                    R.id.rbWalletTeacher -> "teacher"
                    R.id.rbWalletBoth -> "both"
                    else -> "teacher"
                }
            }

            // FIX: Bug 22 - reject malformed/negative/overflowing amounts before confirmation or network IO.
            val amount = InputValidation.nonNegativeAmount(amountStr)
            if (amount == null) {
                etAmount.error = getString(R.string.invoice_amount_invalid)
                return@setOnClickListener
            }
            var desc = etDesc.text.toString()

            // «حواله برای N جلسه» (فقط ادمین): اختیاری؛ اگر پر باشد باید عددی معتبر و کلاس مشخص باشد
            var sessionsCovered: Int? = null
            val sessionsRaw = if (isAdmin) etSessionsCount.text?.toString()?.trim().orEmpty() else ""
            if (sessionsRaw.isNotEmpty()) {
                val parsed = sessionsRaw.toIntOrNull()
                if (parsed == null || parsed < 1 || parsed > 1000) {
                    etSessionsCount.error = getString(R.string.invoice_sessions_invalid)
                    return@setOnClickListener
                }
                if (classStatus == null && selectedEnrollmentId == null) {
                    Toast.makeText(this, getString(R.string.invoice_sessions_need_class), Toast.LENGTH_SHORT).show()
                    return@setOnClickListener
                }
                sessionsCovered = parsed
                if (!desc.contains("جلسه")) desc = getString(R.string.invoice_desc_sessions, desc.ifBlank { getString(R.string.invoice_desc_tuition) }, parsed.toString())
            }

            // اگر both انتخاب شده، سهم آموزشگاه را هم بخوان
            if (targetWallet == "both") {
                val instituteStr = etAmountInstitute.text.toString()
                if (instituteStr.isEmpty()) {
                    etAmountInstitute.error = getString(R.string.invoice_institute_missing)
                    etAmountInstitute.requestFocus()
                    return@setOnClickListener
                }
                // FIX: Bug 22 - each explicit share is nonnegative; an empty/invalid share is not silently zero.
                amountInstitute = InputValidation.nonNegativeAmount(instituteStr)
                if (amountInstitute == null) {
                    etAmountInstitute.error = getString(R.string.invoice_institute_invalid)
                    return@setOnClickListener
                }
                if (amount == 0L || amountInstitute == 0L) {
                    Toast.makeText(this, R.string.invoice_split_requires_positive_shares, Toast.LENGTH_LONG).show()
                    return@setOnClickListener
                }
                amountTeacher = amount
            }

            // Validate the sum even when the two individual shares are valid.
            val totalForDisplay = InputValidation.paymentTotal(amount, if (targetWallet == "both") amountInstitute ?: 0 else 0)
            if (totalForDisplay == null) {
                etAmount.error = getString(R.string.invoice_total_invalid)
                return@setOnClickListener
            }
            val teacherPayMethod = if (targetWallet == "both")
                paymentMethod(rgTeacherPayment.checkedRadioButtonId) else null
            // FIX(invoice): دانش‌آموز چندکلاسه باید همیشه با enrollment واقعی پرداخت کند. اگر
            // enrollment_id تنظیم نشده، پرداخت را متوقف کن: تک‌کلاسه خودکار وصل می‌شود (قانون سرور)،
            // چندکلاسه پیکر انتخاب کلاس را می‌بیند و submit تا انتخاب واقعی متوقف می‌ماند.
            if (selectedEnrollmentId == null) {
                if (currentClassTitle.isNotEmpty() && classStatus == null && (selectedCourseId > 0 || previewShares == null)) {
                    Toast.makeText(this, R.string.invoice_class_lookup_failed, Toast.LENGTH_LONG).show()
                    return@setOnClickListener
                }
                ensureEnrollmentForSubmit { ok ->
                    if (ok) showPaymentConfirmation(payMethod, teacherPayMethod, targetWallet, desc, amountTeacher, amountInstitute, totalForDisplay, sessionsCovered)
                }
                return@setOnClickListener
            }
            showPaymentConfirmation(payMethod, teacherPayMethod, targetWallet, desc, amountTeacher, amountInstitute, totalForDisplay, sessionsCovered)
        }
    }

    private fun paymentMethod(checkedId: Int): String = when (checkedId) {
        R.id.rbCard, R.id.rbTeacherCard -> "کارتخوان"
        R.id.rbCash, R.id.rbTeacherCash -> "نقدی"
        R.id.rbCheque, R.id.rbTeacherTransfer -> "کارت به کارت"
        else -> "کارتخوان"
    }

    // FIX(invoice): دیالوگ تأیید پرداخت (جدا شده تا بعد از resolve هم از همان مسیر اصلی continue شود)
    private fun showPaymentConfirmation(payMethod: String, teacherPayMethod: String?, targetWallet: String, desc: String, amountTeacher: Long?, amountInstitute: Long?, totalForDisplay: Long, sessionsCovered: Int? = null) {
        if (paymentInProgress || confirmationOpen) return
        val generation = selectionGeneration
        val walletDisplay = when(targetWallet) {
            "teacher" -> getString(R.string.invoice_wallet_teacher)
            "institute" -> getString(R.string.invoice_wallet_institute)
            "both" -> getString(R.string.invoice_wallet_both, String.format("%,d", amountTeacher ?: 0), String.format("%,d", amountInstitute ?: 0), String.format("%,d", totalForDisplay))
            else -> targetWallet
        }

        // کلاس + معلم + تعداد جلسه در پنجرهٔ تأیید، تا ادمین قبل از ثبت نهایی ببیند حواله برای کدام کلاس/معلم است
        val teacher = classStatus?.teacher_name?.trim().orEmpty()
        val enrollmentId = selectedEnrollmentId
        val classLine = when {
            enrollmentId == null -> getString(R.string.redesign_invoice_review_general)
            currentClassTitle.isNotBlank() && teacher.isNotBlank() -> getString(R.string.invoice_confirm_class, currentClassTitle, teacher)
            currentClassTitle.isNotBlank() -> getString(R.string.redesign_invoice_review_class, currentClassTitle)
            else -> getString(R.string.redesign_invoice_review_enrollment, enrollmentId)
        }
        val sessionsLine = if (sessionsCovered != null) getString(R.string.invoice_confirm_sessions, sessionsCovered.toString()) else ""
        val paymentLines = if (targetWallet == "both") buildList {
            if (teacherPayMethod != null) add(getString(R.string.invoice_confirm_teacher_method, teacherPayMethod))
            if ((amountInstitute ?: 0) > 0) add(getString(R.string.invoice_confirm_institute_method, payMethod))
        } else listOf(getString(R.string.invoice_confirm_paymethod, payMethod))
        val reviewScope = listOf(
            getString(R.string.redesign_invoice_review_student, tvStName.text),
            classLine
        ).joinToString("\n")
        val confirmationMessage = (listOf(
            getString(R.string.invoice_date, currentPersianDate),
            getString(R.string.invoice_confirm_wallet, walletDisplay),
            sessionsLine
        ) + paymentLines + listOf(desc.takeIf { it.isNotBlank() }?.let {
            getString(R.string.redesign_invoice_review_desc, it)
        }.orEmpty())).filter { it.isNotBlank() }.joinToString("\n\n")
        val builder = redesignAlertDialog(this)
        val view = LayoutInflater.from(builder.context).inflate(R.layout.dialog_invoice_review, null)
        view.findViewById<TextView>(R.id.tvInvoiceReviewTotal).text =
            getString(R.string.redesign_invoice_review_total, String.format(Locale.getDefault(), "%,d", totalForDisplay))
        view.findViewById<TextView>(R.id.tvInvoiceReviewScope).text = reviewScope
        view.findViewById<TextView>(R.id.tvInvoiceReviewDetails).text = confirmationMessage
        confirmationOpen = true
        val dialog = builder.setTitle(R.string.invoice_confirm_title)
            .setView(view)
            .setPositiveButton(R.string.invoice_confirm_yes) { _, _ ->
                if (generation != selectionGeneration || paymentInProgress) return@setPositiveButton
                // FIX (audit-v2/idempotency): همان کلید برای همه‌ی retryها (نه تازه)؛ ولی اگر کاربر بعد از
                // خطا فرم را عوض کرد (پرداخت تازه)، امضا عوض می‌شود و کلید تازه ساخته می‌شود — وگرنه replay
                // اشتباهِ رسید قبلی یا گیرکردن روی 422 رخ می‌داد. چرخش صفحه کلید را می‌اندازد (رفتار قبلی).
                val formSig = "$selectedStudentId|$totalForDisplay|$targetWallet|$desc|$payMethod|$teacherPayMethod|$amountTeacher|$amountInstitute|$selectedEnrollmentId|$currentPersianDate|$sessionsCovered"
                val idemKey = if (pendingPaymentKey != null && pendingPaymentSig == formSig) pendingPaymentKey!! else UUID.randomUUID().toString().also { pendingPaymentKey = it; pendingPaymentSig = formSig }
                sendData(FinanceSubmitData(
                    student_id = selectedStudentId,
                    amount = totalForDisplay,
                    target_wallet = targetWallet,
                    description = desc,
                    payment_method = payMethod,
                    payment_method_teacher = teacherPayMethod,
                    date = currentPersianDate,
                    amount_institute = amountInstitute,
                    amount_teacher = amountTeacher,
                    enrollment_id = selectedEnrollmentId,
                    idempotency_key = idemKey,
                    sessions_covered = sessionsCovered
                ))
            }
            .setNegativeButton(R.string.redesign_invoice_review_back, null)
            .show()
        dialog.setOnDismissListener { confirmationOpen = false }
    }

    // FIX(invoice): اگر enrollment_id تنظیم نشده (مثلاً فیش از پروفایل روی کلاینت قدیمی باز شده)،
    // enrollmentهای فعال را می‌آورد: یکی → خودکار وصل می‌شود (هم‌راستا با قانون سرور)؛ چند → متوقف و
    // پیکر انتخاب کلاس؛ صفر → پرداخت عمومی (قانون سرور). خطای fetch (شبکه) → fail-soft؛ خطای کنترل‌شده
    // سرور موقع submit نمایش داده می‌شود.
    private fun ensureEnrollmentForSubmit(onResolved: (Boolean) -> Unit) {
        val studentId = selectedStudentId
        val generation = selectionGeneration
        enrollmentResolution = lifecycleScope.launch(Dispatchers.IO) {
            val active: List<ActiveStudentEnrollment> = try {
                api.getFullStudentProfile(studentId).enrollments
            } catch (e: Exception) {
                if (e is kotlinx.coroutines.CancellationException) throw e
                android.util.Log.e("InvoiceActivity", "ensureEnrollmentForSubmit failed (fail-soft)", e)
                emptyList()
            }
            withContext(Dispatchers.Main) {
                if (generation != selectionGeneration || selectedStudentId != studentId) return@withContext
                when {
                    selectedCourseId > 0 -> {
                        val enrollment = active.singleOrNull { it.course_id == selectedCourseId }
                        if (enrollment != null) selectedEnrollmentId = enrollment.enrollment_id
                        else Toast.makeText(this@InvoiceActivity, R.string.invoice_class_lookup_failed, Toast.LENGTH_LONG).show()
                        onResolved(enrollment != null)
                    }
                    active.size == 1 -> {
                        selectedEnrollmentId = active[0].enrollment_id
                        currentClassTitle = EnrollmentLabels.classTitle(this@InvoiceActivity, active[0])
                        onResolved(true)
                    }
                    active.size > 1 -> {
                        // چند enrollment فعال: پرداخت متوقف — فقط بعد از انتخاب واقعی کلاس ادامه پیدا می‌کند
                        showEnrollmentPickerDialog(tvStName.text.toString(), active) { en ->
                            loadStudentClassStatus(studentId, tvStName.text.toString(),
                                EnrollmentLabels.classTitle(this@InvoiceActivity, en), en.course_id)
                        }
                        onResolved(false)
                    }
                    else -> onResolved(true)
                }
            }
        }
    }

    // FIX(invoice): پیکر انتخاب کلاس از enrollmentهای واقعی (برچسب فقط برای UI — شناسه از داده می‌آید)
    private fun showEnrollmentPickerDialog(studentName: String, active: List<ActiveStudentEnrollment>, onPicked: (ActiveStudentEnrollment) -> Unit) {
        // هر ردیف: کلاس (کد) / معلم / بدهی به معلم (نام معلم) / بدهی به آموزشگاه / برای چند جلسه
        val labels = active.map { EnrollmentLabels.pickerLabel(this, it) }.toTypedArray()
        redesignAlertDialog(this)
            .setTitle(getString(R.string.invoice_pick_class, studentName))
            .setItems(labels) { _, which -> onPicked(active[which]) }
            .setNegativeButton(getString(R.string.common_cancel), null)
            .show()
    }

    // FIX(invoice): «detail» کنترل‌شده‌ی سرور از بدنه‌ی خطا (پیام فارسی قابل فهم)؛ بدنه‌ی غیرJSON → null
    private fun serverDetail(e: HttpException): String? = try {
        e.response()?.errorBody()?.string()?.let { body ->
            org.json.JSONObject(body).optString("detail").takeIf { it.isNotBlank() }
        }
    } catch (ignored: Exception) {
        null
    }

    private fun sendData(data: FinanceSubmitData) {
        if (lockedCourseId > 0) setScopedRosterEnabled(false)
        if (paymentInProgress) return
        paymentInProgress = true
        etSearch.isEnabled = false
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        // FIX: Show loading on the existing button, without changing the request.
        (btnSubmit as? GoldButton)?.setLoading(true)
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val res = api.submitPayment(data)
                withContext(Dispatchers.Main) {
                    // Move to receipt-only UI before making the payment action available again.
                    paymentContent.visibility = View.GONE
                    paymentInProgress = false
                    etSearch.isEnabled = true
                    (btnSubmit as? GoldButton)?.setLoading(false)
                    // FIX (audit-v2/idempotency): موفقیت (تازه یا replay) → کلید بازنشسته؛ پرداخت بعدی کلید تازه می‌گیرد. خطا کلید را نگه می‌دارد تا retry همان را بفرستد.
                    pendingPaymentKey = null
                    pendingPaymentSig = null
                    if (res.duplicate) Toast.makeText(this@InvoiceActivity, getString(R.string.invoice_duplicate), Toast.LENGTH_LONG).show()
                    // ابطال کش تراز و پروفایل دانش‌آموز به همراه لیست کلاس‌ها
                    CacheManager.clear(this@InvoiceActivity, "student_full_profile_${data.student_id}")
                    CacheManager.clearByPrefix(this@InvoiceActivity, "class_students_full")
                    // FIX (کلاس-مالی/تازگی): «درآمد وصول شده / بدهی به معلم / بدهی به آموزشگاه» صفحهٔ کلاس
                    // هم با هر پرداخت عوض می‌شود؛ کش گزارش کلاس هم باید باطل شود (قبلاً فقط کش لیست
                    // دانش‌آموزان پاک می‌شد و اعداد صفحهٔ کلاس می‌توانست قدیمی بماند).
                    CacheManager.clearByPrefix(this@InvoiceActivity, "class_report")
                    CacheManager.clearByPrefix(this@InvoiceActivity, "today_summary_admin_")
                    
                    // بازخورد لمسی برای ثبت نهایی تراکنش موفقیت‌آمیز
                    window.decorView.performHapticFeedback(android.view.HapticFeedbackConstants.VIRTUAL_KEY)

                    loadAndShowReceipt(res.receipt_id.toString(), res.message, additionalIds = res.receipt_ids.orEmpty())
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    paymentInProgress = false
                    if (lockedCourseId > 0) setScopedRosterEnabled(true)
                    etSearch.isEnabled = true
                    (btnSubmit as? GoldButton)?.setLoading(false)
                    // FIX (F-D4): پیام فارسی مشخص به‌جای e.message خام (الگوی LoginActivity).
                    val friendly = when {
                        e is HttpException && e.code() == 429 -> getString(R.string.invoice_err_too_many)
                        e is HttpException && e.code() >= 500 -> getString(R.string.invoice_err_server)
                        e is java.io.IOException -> getString(R.string.invoice_err_network)
                        e is HttpException -> {
                            // FIX(invoice): 4xx → detail کنترل‌شده‌ی سرور (مثلاً «چند ثبت‌نام فعال دارد»)
                            // قابل فهم نمایش می‌شود، نه «HTTP 400» خام
                            val detail = serverDetail(e)
                            if (detail != null) getString(R.string.invoice_submit_error, detail)
                            else getString(R.string.invoice_submit_error, e.message)
                        }
                        else -> getString(R.string.invoice_submit_error, e.message)
                    }
                    paymentError.text = friendly
                    paymentError.visibility = View.VISIBLE
                }
            }
        }
    }

    // FIX H16: loader واحد رسید — تنها مسیر ساخت دیالوگ چاپ (post-submit و REPRINT هر دو).
    // جزئیات از GET /finance/receipt/{id} می‌آید و در ویوها ست می‌شود؛ دیالوگ مودال است پس بین ست و نمایش، کاربر نمی‌تواند فیلد را لمس کند.
    private fun loadAndShowReceipt(receiptId: String, message: String, isModified: Boolean = false, additionalIds: List<Int> = emptyList()) {
        receiptReviewId = receiptId
        receiptReviewAdditional = additionalIds.toIntArray()
        paymentContent.visibility = View.GONE
        receiptExit.visibility = View.GONE
        receiptState.show(if (isReprint()) R.string.redesign_invoice_receipt_loading else R.string.redesign_invoice_saved_loading, canRetry = false)
        val txnId = receiptId.toLongOrNull()
        if (txnId == null || txnId <= 0) {
            receiptState.show(if (isReprint()) R.string.invoice_receipt_invalid else R.string.redesign_invoice_saved_no_receipt, canRetry = false)
            receiptExit.visibility = View.VISIBLE
            return
        }
        retryReceipt = { loadAndShowReceipt(receiptId, message, isModified, additionalIds) }
        val retrofit = RetrofitClient.getInstance(this)
        val receiptApi = retrofit.create(ReceiptDetailsApi::class.java)
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val d = receiptApi.getReceiptDetails(txnId)
                val additional = (additionalIds + d.related_receipt_ids.orEmpty()).distinct().filter { it > 0 && it.toLong() != txnId }
                    .mapNotNull { id ->
                        // Do not block the primary receipt when its sibling has since been reversed.
                        try { receiptApi.getReceiptDetails(id.toLong()) }
                        catch (e: HttpException) { if (e.code() == 404) null else throw e }
                    }
                withContext(Dispatchers.Main) {
                    receiptState.ready()
                    retryReceipt = null
                    showRemittanceSuccessDialog(d, additional, message, isModified)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) {
                    val missing = e is HttpException && e.code() == 404
                    val reason = when {
                        !isReprint() -> R.string.redesign_invoice_saved_no_receipt
                        missing -> R.string.invoice_receipt_missing
                        else -> R.string.redesign_invoice_receipt_retry
                    }
                    if (missing) receiptState.show(reason, canRetry = false) else receiptState.failed(reason)
                    receiptExit.visibility = View.VISIBLE
                }
            }
        }
    }

    private fun showRemittanceSuccessDialog(receipt: ReceiptDetailsResponse, additional: List<ReceiptDetailsResponse>,
                                           message: String, isModified: Boolean) {
        val builder = redesignAlertDialog(this)
        val dialogView = LayoutInflater.from(builder.context).inflate(R.layout.dialog_invoice_receipt, null)
        val dialog = builder
            .setView(dialogView)
            .setCancelable(false)
            .create()

        val tvMessage = dialogView.findViewById<TextView>(R.id.tvSuccessMessage)
        tvMessage.text = message
        tvMessage.visibility = if (message.isBlank()) View.GONE else View.VISIBLE
        if (intent.getStringExtra("MODE") == "REPRINT") {
            dialogView.findViewById<TextView>(R.id.tvReceiptSuccessTitle).setText(R.string.receipt_remittance_title)
        }

        val extraReceipts = dialogView.findViewById<LinearLayout>(R.id.additionalReceipts)
        (listOf(receipt) + additional).forEachIndexed { index, item ->
            val section: View = if (index == 0) dialogView.findViewById(R.id.primaryReceipt) else
                LayoutInflater.from(builder.context).inflate(R.layout.item_invoice_receipt, extraReceipts, false).also { extraReceipts.addView(it) }
            val details = receiptDetailLines(item, isModified)
            val number = receiptNumber(item)
            section.findViewById<TextView>(R.id.tvReceiptIdentifier).text = if (number != null)
                getString(R.string.receipt_remittance_number, number)
            else getString(R.string.receipt_record_id, item.transaction_id.toString())
            section.findViewById<TextView>(R.id.tvReceiptAmount).text = item.amount?.let {
                getString(R.string.receipt_amount_value, String.format(Locale.getDefault(), "%,d", it))
            } ?: getString(R.string.receipt_amount_unavailable)
            val scope = listOfNotNull(item.student_name, item.course_name, receiptPaidToLabel(item))
                .map { it.trim() }.filter { it.isNotEmpty() && it != "---" && it != "-" }
            section.findViewById<TextView>(R.id.tvReceiptScope).apply {
                text = scope.joinToString("\n")
                visibility = if (scope.isEmpty()) View.GONE else View.VISIBLE
            }
            if (item.is_reversed == true) {
                section.findViewById<TextView>(R.id.tvReceiptWarning).apply {
                    setText(R.string.receipt_reversed)
                    visibility = View.VISIBLE
                }
            }
            val detailText = section.findViewById<TextView>(R.id.tvReceiptDetails)
            detailText.text = details.joinToString("\n")
            section.findViewById<Button>(R.id.btnReceiptDetails).apply {
                setOnClickListener {
                    val expand = detailText.visibility != View.VISIBLE
                    detailText.visibility = if (expand) View.VISIBLE else View.GONE
                    setText(if (expand) R.string.receipt_hide_details else R.string.receipt_show_details)
                }
            }
            val btnPrint = section.findViewById<Button>(R.id.btnPrintRemittance)
            val btnSavePdf = section.findViewById<Button>(R.id.btnSaveAsPdf)
            item.wallet_label?.takeIf { it.isNotBlank() }?.let { wallet ->
                btnPrint.contentDescription = getString(R.string.receipt_print_share, wallet)
                btnSavePdf.contentDescription = getString(R.string.receipt_pdf_save_share, wallet)
            }
            val fileName = receiptFileName(item)
            btnPrint.setOnClickListener { printReceiptClientSide(item, isModified, fileName) }
            receiptPdf.bind(btnSavePdf, "$fileName.pdf") {
                val settings = RetrofitClient.getInstance(this).create(InstituteSettingsApi::class.java).getSettings()
                listOf(settings.name, getString(R.string.invoice_pdf_address, settings.address),
                    getString(R.string.invoice_pdf_phone, settings.phone), "") + details +
                    listOf("", settings.footer_text ?: getString(R.string.common_thanks))
            }
        }

        val btnRegisterAgain = dialogView.findViewById<Button>(R.id.btnRegisterAgain)
        if (isReprint()) btnRegisterAgain.visibility = View.GONE
        btnRegisterAgain.setOnClickListener {
            dialog.dismiss()
            finishReceiptReview()
            etSearch.requestFocus()
        }

        dialogView.findViewById<Button>(R.id.btnClose).setOnClickListener {
            dialog.dismiss()
            finishReceiptReview()
        }
        dialog.show()
    }

    private fun isReprint() = intent.getStringExtra("MODE") == "REPRINT"

    private fun finishReceiptReview() {
        retryReceipt = null
        receiptReviewId = null
        receiptReviewAdditional = intArrayOf()
        if (isReprint()) {
            finish()
            return
        }
        resetPaymentSelection()
        etSearch.setText("")
        etDesc.setText("")
        receiptState.ready()
        receiptExit.visibility = View.GONE
        paymentError.visibility = View.GONE
        paymentContent.visibility = View.VISIBLE
        if (lockedCourseId > 0) loadScopedRoster()
    }

    private fun receiptNumber(receipt: ReceiptDetailsResponse): String? = when (val number = receipt.remittance_number) {
        is Number -> number.toLong().toString()
        is String -> number.takeIf { it.isNotBlank() && it != "---" }
        else -> null
    }

    private fun receiptFileName(receipt: ReceiptDetailsResponse): String {
        val wallet = when (receipt.target_wallet) {
            "teacher" -> "Teacher_"
            "institute" -> "Institute_"
            else -> ""
        }
        val number = receiptNumber(receipt)?.toLongOrNull()?.toString() ?: receipt.transaction_id.toString()
        return "Receipt_$wallet$number"
    }

    private fun printReceiptClientSide(receipt: ReceiptDetailsResponse, isModified: Boolean, fileName: String) {
        lifecycleScope.launch {
            try {
                val settings = RetrofitClient.getInstance(this@InvoiceActivity)
                    .create(InstituteSettingsApi::class.java).getSettings()
                val rows = receiptDetailLines(receipt, isModified).toMutableList()
                if (receipt.class_remaining_teacher != null && receipt.class_remaining_institute != null) {
                    rows.add(getString(R.string.invoice_lbl_remaining) + " " +
                        String.format("%,d / %,d", receipt.class_remaining_teacher, receipt.class_remaining_institute) +
                        " " + getString(R.string.attendance_toman))
                }
                val detailHtml = rows.joinToString("") { "<div class=\"row\">${it.htmlEncode()}</div>" }
                val footer = settings.footer_text ?: getString(R.string.invoice_thanks_payment)
                val html = """
                    <html><head><style>
                        body { direction: rtl; font-family: Tahoma, sans-serif; font-size: 11px; }
                        header, footer { text-align: center; padding: 8px 0; }
                        header { border-bottom: 1px dashed #333; margin-bottom: 12px; }
                        footer { border-top: 1px dashed #333; margin-top: 12px; }
                        .row { margin-bottom: 5px; }
                    </style></head><body>
                        <header>
                            <strong>${settings.name.htmlEncode()}</strong>
                            <div>${getString(R.string.invoice_html_address, settings.address).htmlEncode()}</div>
                            <div>${getString(R.string.invoice_html_phone, settings.phone).htmlEncode()}</div>
                            <strong>${getString(R.string.invoice_html_title).htmlEncode()}</strong>
                        </header>
                        $detailHtml
                        <footer>${footer.htmlEncode()}</footer>
                    </body></html>
                """.trimIndent()
                val webView = WebView(this@InvoiceActivity)
                webView.loadDataWithBaseURL(null, html, "text/html", "UTF-8", null)
                val printManager = getSystemService(Context.PRINT_SERVICE) as PrintManager
                printManager.print(fileName, webView.createPrintDocumentAdapter(fileName), PrintAttributes.Builder()
                    .setMediaSize(PrintAttributes.MediaSize.ISO_A5).build())
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                android.util.Log.e("InvoiceActivity", "printReceiptClientSide failed", e)
            }
        }
    }

    private fun receiptDetailLines(receipt: ReceiptDetailsResponse, isModified: Boolean): List<String> = buildList {
        fun addLine(label: Int, value: String?) {
            value?.trim()?.takeIf { it.isNotEmpty() && it != "---" && it != "-" }?.let { add(getString(label, it)) }
        }
        if (isModified) add(getString(R.string.invoice_pdf_modified))
        if (receipt.is_reversed == true) add(getString(R.string.receipt_reversed))
        addLine(R.string.receipt_record_id, receipt.transaction_id.toString())
        addLine(R.string.receipt_remittance_number, receiptNumber(receipt))
        addLine(R.string.invoice_pdf_student, receipt.student_name)
        addLine(R.string.invoice_pdf_class, receipt.course_name)
        addLine(R.string.receipt_class_code, receipt.course_code)
        addLine(R.string.receipt_class_student_count, receipt.class_student_count?.toString())
        addLine(R.string.invoice_pdf_teacher, receipt.teacher_name)
        addLine(R.string.invoice_pdf_sessions, receipt.sessions_covered?.toString())
        addLine(R.string.invoice_pdf_paid_to, receiptPaidToLabel(receipt))
        addLine(R.string.invoice_pdf_amount, receipt.amount?.let { String.format(Locale.getDefault(), "%,d", it) })
        addLine(R.string.receipt_payment_method, receipt.payment_method)
        addLine(R.string.invoice_pdf_date, receipt.date)
        addLine(R.string.invoice_pdf_receipt, receipt.tracking_code)
        addLine(R.string.invoice_pdf_desc, receipt.description)
    }

    /** «سهم معلم — علی احمدی» یا «سهم آموزشگاه»؛ null برای رسید قدیمی. */
    private fun receiptPaidToLabel(r: ReceiptDetailsResponse): String? {
        val wallet = r.wallet_label?.trim().orEmpty()
        if (wallet.isEmpty()) return null
        val who = r.paid_to_name?.trim().orEmpty()
        return if (who.isNotEmpty() && who != wallet) getString(R.string.invoice_paid_to_value, wallet, who) else wallet
    }

    private fun getSimplePersianDate(): String {
        // FIX H3-B2: real Gregorian→Jalali conversion via JalaliUtils (was year-621 approximation).
        return JalaliUtils.todayJalaliString()
    }

    companion object {
        fun forClass(context: Context, courseId: Int, title: String?, code: String?): Intent =
            Intent(context, InvoiceActivity::class.java).apply {
                putExtra(EXTRA_LOCKED_COURSE_ID, courseId)
                putExtra(EXTRA_PREFILL_CLASS_NAME, EnrollmentLabels.classTitle(context, title, code))
                putExtra(EXTRA_IS_ADMIN, true)
            }

        const val EXTRA_PREFILL_STUDENT_ID = "EXTRA_PREFILL_STUDENT_ID"
        const val EXTRA_PREFILL_STUDENT_NAME = "EXTRA_PREFILL_STUDENT_NAME"
        const val EXTRA_PREFILL_CLASS_NAME = "EXTRA_PREFILL_CLASS_NAME"
        const val EXTRA_PREFILL_DEBT = "EXTRA_PREFILL_DEBT"
        const val EXTRA_PREFILL_DEBT_TEACHER = "EXTRA_PREFILL_DEBT_TEACHER"
        const val EXTRA_PREFILL_DEBT_INSTITUTE = "EXTRA_PREFILL_DEBT_INSTITUTE"
        const val EXTRA_PREFILL_UNPAID_SESSIONS = "EXTRA_PREFILL_UNPAID_SESSIONS"
        const val EXTRA_PREFILL_SEARCH_NAME = "EXTRA_PREFILL_SEARCH_NAME"
        const val EXTRA_IS_ADMIN = "IS_ADMIN"
        const val EXTRA_LOCKED_COURSE_ID = "CLASS_ID"
        private const val STATE_ROSTER_ENROLLMENT = "invoice_roster_enrollment"
        // FIX(invoice): شناسه‌های واقعی از پروفایل/پیکر انتخاب‌شده (نه متن نمایشی)
        const val EXTRA_PREFILL_ENROLLMENT_ID = "EXTRA_PREFILL_ENROLLMENT_ID"
        const val EXTRA_PREFILL_COURSE_ID = "EXTRA_PREFILL_COURSE_ID"
    }
}

class SearchAdapter(
    private val list: List<AdvancedSearchItem>,
    private val onClick: (AdvancedSearchItem) -> Unit
) : RecyclerView.Adapter<SearchAdapter.VH>() {

    class VH(v: View) : RecyclerView.ViewHolder(v) {
        val title: TextView = v.findViewById(android.R.id.text1)
        val subtitle: TextView = v.findViewById(android.R.id.text2)
        init {
            subtitle.textSize = 12f
            subtitle.setTextColor(UiColors.resolve(v.context, R.color.text_secondary))
        }
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH {
        val v = LayoutInflater.from(parent.context).inflate(android.R.layout.simple_list_item_2, parent, false)
        return VH(v)
    }

    override fun onBindViewHolder(holder: VH, position: Int) {
        val item = list[position]
        val icon = if (item.type == "class") holder.itemView.context.getString(R.string.invoice_icon_class) else holder.itemView.context.getString(R.string.invoice_icon_person)
        val title = if (item.type == "class") EnrollmentLabels.classTitle(holder.itemView.context, item.title, item.course_code) else item.title
        holder.title.text = "$icon $title"

        // جستجوی دانش‌آموز هنوز enrollment مشخص ندارد؛ بدهی کل/کیف کلی اینجا نمایش داده نمی‌شود.
        // بدهی فقط بعد از انتخاب کلاس در picker و student_class_status می‌آید.
        val teacher = item.teacher_name?.takeIf { item.type == "class" && it.isNotBlank() }
        val subtitle = teacher?.let { holder.itemView.context.getString(R.string.enroll_label_teacher, it) } ?: item.subtitle
        holder.subtitle.text = "$subtitle | ${item.info}"
        holder.itemView.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}
