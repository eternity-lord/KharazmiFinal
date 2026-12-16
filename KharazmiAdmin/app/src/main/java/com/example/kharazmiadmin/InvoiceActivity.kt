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
import androidx.appcompat.app.AlertDialog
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
    private var pendingPaymentKey: String? = null // FIX (audit-v2/idempotency): کلید پرداختِ درراه — تا موفقیت زنده، بعد بازنشسته
    // وضعیت مالیِ «کلاسِ انتخاب‌شده» (فقط همان یک کلاس) + آخرین رسید سرور برای چاپ
    private var classStatus: StudentClassStatus? = null
    private var classStatusJob: Job? = null
    private var selectionGeneration = 0
    private var previewShares: Pair<Long, Long>? = null
    private var lastAutomaticAmounts = "" to ""
    private var currentClassTitle: String = ""
    private var lastReceipt: ReceiptDetailsResponse? = null
    private var pendingPaymentSig: String? = null // FIX (audit-v2/idempotency): امضای فرمِ همان پرداخت — تغییر فرم یعنی پرداخت تازه و کلید تازه

    // Logic Variables
    private lateinit var api: NewInvoiceApi
    private var searchJob: Job? = null
    private var selectedStudentId: Int = -1
    private var isAdmin: Boolean = false
    private var currentPersianDate: String = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_invoice)

        isAdmin = intent.getBooleanExtra(EXTRA_IS_ADMIN, false)

        initViews()
        setupApi()
        setupSearch()
        setupFormLogic()
        applyPrefill(intent)

        if (intent.getStringExtra("MODE") == "REPRINT") {
            // FIX H16: فقط شناسه از Intent؛ بقیه تازه از سرور (ضد-جعل + ضد-stale). IS_MODIFIED فقط مهر نمایشی است.
            val id = intent.getStringExtra("RECEIPT_ID") ?: ""
            val isModified = intent.getBooleanExtra("IS_MODIFIED", false)
            loadAndShowReceipt(id, getString(R.string.invoice_reprint_title), isModified)
        }
    }

    private fun initViews() {
        etSearch = findViewById(R.id.etSearch)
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
        etSearch.addTextChangedListener(object : TextWatcher {
            override fun afterTextChanged(s: Editable?) {
                searchJob?.cancel()
                val query = s?.toString()?.trim().orEmpty()
                rvResults.visibility = View.GONE
                if (query.isBlank()) return

                // FIX: Bug 19 - cancel screen work when this Activity is destroyed.

                searchJob = lifecycleScope.launch(Dispatchers.IO) {
                    delay(500)
                    try {
                        val results = api.searchAdvanced(query)
                        withContext(Dispatchers.Main) {
                            if (results.isNotEmpty()) {
                                rvResults.visibility = View.VISIBLE
                                rvResults.adapter = SearchAdapter(results) { item ->
                                    onItemSelected(item)
                                }
                            } else {
                                rvResults.visibility = View.GONE
                            }
                        }
                    } catch (e: Exception) {
                        // FIX: Bug 19 - cancellation is not a network/UI error.
                        if (e is kotlinx.coroutines.CancellationException) throw e
                        android.util.Log.e("InvoiceActivity", "afterTextChanged failed", e)
                    }
                }
            }
            override fun beforeTextChanged(s: CharSequence?, start: Int, count: Int, after: Int) {}
            override fun onTextChanged(s: CharSequence?, start: Int, before: Int, count: Int) {}
        })
    }

    private fun onItemSelected(item: AdvancedSearchItem) {
        rvResults.visibility = View.GONE
        etSearch.setText("")

        resetPaymentSelection()
        if (item.type == "student") {
            fetchStudentClasses(item.id, item.title)
        } else {
            showClassStudentsDialog(item.title, item.students_in_class, item.id)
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
                            AlertDialog.Builder(this@InvoiceActivity)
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
    private fun loadStudentClassStatus(studentId: Int, studentName: String, className: String, courseId: Int? = null, courseCode: String? = null) {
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
        resolveEnrollmentIdAsync(studentId, courseId, courseCode)
    }

    private fun resetPaymentSelection() {
        selectionGeneration++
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
        currentClassTitle = className
        val teacherName = status.teacher_name?.trim().orEmpty()
        val formattedPaidTeacher = String.format("%,d", status.paid_to_teacher)
        val signTeacher = if (status.due_to_teacher > 0) "−" else if (status.due_to_teacher < 0) "+" else ""
        val signInstitute = if (status.due_to_institute > 0) "−" else if (status.due_to_institute < 0) "+" else ""

        val formattedDueTeacher = String.format("%,d", abs(status.due_to_teacher))
        val formattedDueInstitute = String.format("%,d", abs(status.due_to_institute))
        tvSelectedClass.text = getString(R.string.invoice_selected_class, className)
        tvUnpaid.text = getString(R.string.invoice_paid_teacher, formattedPaidTeacher)
        tvStClass.text = className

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

    private fun resolveEnrollmentIdAsync(studentId: Int, courseId: Int?, courseCode: String? = null) {
        classStatusJob?.cancel()
        val generation = selectionGeneration
        classStatusJob = lifecycleScope.launch {
            try {
                val status = api.getStudentClassStatus(studentId, courseId, courseCode)
                ensureActive()
                if (generation != selectionGeneration || selectedStudentId != studentId) return@launch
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

        AlertDialog.Builder(this)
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

    private fun applyPrefill(intent: Intent) {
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
            if (classStatusJob?.isActive == true) {
                Toast.makeText(this, getString(R.string.invoice_loading_dues), Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val amountStr = etAmount.text.toString()
            if (selectedStudentId == -1 || amountStr.isEmpty()) {
                Toast.makeText(this, getString(R.string.invoice_amount_empty), Toast.LENGTH_SHORT).show()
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
                    Toast.makeText(this, getString(R.string.invoice_institute_missing), Toast.LENGTH_SHORT).show()
                    return@setOnClickListener
                }
                // FIX: Bug 22 - each explicit share is nonnegative; an empty/invalid share is not silently zero.
                amountInstitute = InputValidation.nonNegativeAmount(instituteStr)
                if (amountInstitute == null) {
                    etAmountInstitute.error = getString(R.string.invoice_institute_invalid)
                    return@setOnClickListener
                }
                amountTeacher = amount
            }

            // FIX: Bug 22 - the payment total, rather than every individual share, must be positive.
            val totalForDisplay = InputValidation.paymentTotal(amount, if (targetWallet == "both") amountInstitute ?: 0 else 0)
            if (totalForDisplay == null) {
                etAmount.error = getString(R.string.invoice_total_invalid)
                return@setOnClickListener
            }
            val teacherPayMethod = if (targetWallet == "both" && (amountTeacher ?: 0) > 0)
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
        val generation = selectionGeneration
        val walletDisplay = when(targetWallet) {
            "teacher" -> getString(R.string.invoice_wallet_teacher)
            "institute" -> getString(R.string.invoice_wallet_institute)
            "both" -> getString(R.string.invoice_wallet_both, String.format("%,d", amountTeacher ?: 0), String.format("%,d", amountInstitute ?: 0), String.format("%,d", totalForDisplay))
            else -> targetWallet
        }

        // کلاس + معلم + تعداد جلسه در پنجرهٔ تأیید، تا ادمین قبل از ثبت نهایی ببیند حواله برای کدام کلاس/معلم است
        val teacherForConfirm = classStatus?.teacher_name?.trim().orEmpty().ifEmpty { getString(R.string.common_unknown_class) }
        val classLine = if (classStatus != null && currentClassTitle.isNotEmpty())
            getString(R.string.invoice_confirm_class, currentClassTitle, teacherForConfirm) else ""
        val sessionsLine = if (sessionsCovered != null) getString(R.string.invoice_confirm_sessions, sessionsCovered.toString()) else ""
        val paymentLines = if (targetWallet == "both") buildList {
            if (teacherPayMethod != null) add(getString(R.string.invoice_confirm_teacher_method, teacherPayMethod))
            if ((amountInstitute ?: 0) > 0) add(getString(R.string.invoice_confirm_institute_method, payMethod))
        } else listOf(getString(R.string.invoice_confirm_paymethod, payMethod))
        val confirmationMessage = (listOf(
            getString(R.string.invoice_confirm_amount, String.format("%,d", totalForDisplay), tvStName.text),
            "",
            classLine,
            sessionsLine,
            getString(R.string.invoice_confirm_wallet, walletDisplay)
        ) + paymentLines).filterIndexed { index, line -> index == 1 || line.isNotEmpty() }.joinToString("\n")

        AlertDialog.Builder(this)
            .setTitle(getString(R.string.invoice_confirm_title))
            .setMessage(confirmationMessage)
            .setPositiveButton(getString(R.string.invoice_confirm_yes)) { _, _ ->
                if (generation != selectionGeneration) return@setPositiveButton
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
            .setNegativeButton(getString(R.string.common_cancel), null)
            .show()
    }

    // FIX(invoice): اگر enrollment_id تنظیم نشده (مثلاً فیش از پروفایل روی کلاینت قدیمی باز شده)،
    // enrollmentهای فعال را می‌آورد: یکی → خودکار وصل می‌شود (هم‌راستا با قانون سرور)؛ چند → متوقف و
    // پیکر انتخاب کلاس؛ صفر → پرداخت عمومی (قانون سرور). خطای fetch (شبکه) → fail-soft؛ خطای کنترل‌شده
    // سرور موقع submit نمایش داده می‌شود.
    private fun ensureEnrollmentForSubmit(onResolved: (Boolean) -> Unit) {
        val studentId = selectedStudentId
        val generation = selectionGeneration
        lifecycleScope.launch(Dispatchers.IO) {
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
        AlertDialog.Builder(this)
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
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        // FIX: Show loading on the existing button, without changing the request.
        (btnSubmit as? GoldButton)?.setLoading(true)
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val res = api.submitPayment(data)
                withContext(Dispatchers.Main) {
                    // FIX: Restore the button on both success and failure.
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
                    // FIX: Restore the button on both success and failure.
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
                    Toast.makeText(this@InvoiceActivity, friendly, Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    // FIX H16: loader واحد رسید — تنها مسیر ساخت دیالوگ چاپ (post-submit و REPRINT هر دو).
    // جزئیات از GET /finance/receipt/{id} می‌آید و در ویوها ست می‌شود؛ دیالوگ مودال است پس بین ست و نمایش، کاربر نمی‌تواند فیلد را لمس کند.
    private fun loadAndShowReceipt(receiptId: String, message: String, isModified: Boolean = false, additionalIds: List<Int> = emptyList()) {
        val txnId = receiptId.toLongOrNull()
        if (txnId == null || txnId <= 0) {
            Toast.makeText(this, getString(R.string.invoice_receipt_invalid), Toast.LENGTH_LONG).show()
            return
        }
        val retrofit = RetrofitClient.getInstance(this)
        val receiptApi = retrofit.create(ReceiptDetailsApi::class.java)
        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.
        lifecycleScope.launch(Dispatchers.IO) {
            try {
                val d = receiptApi.getReceiptDetails(txnId)
                val additional = (additionalIds + d.related_receipt_ids.orEmpty()).distinct().filter { it > 0 && it.toLong() != txnId }
                    .map { receiptApi.getReceiptDetails(it.toLong()) }
                withContext(Dispatchers.Main) {
                    lastReceipt = d   // چاپ/PDF از همین رسید سرور (معلم، جلسه، کیف پول) ساخته می‌شود
                    tvStName.text = d.student_name ?: "-"
                    tvStClass.text = d.course_name ?: "-"
                    etAmount.setText((d.amount ?: 0).toString())
                    etDesc.setText(d.description ?: "-")
                    tvDate.text = d.date ?: "-"
                    showRemittanceSuccessDialog(d, additional, receiptId, message, isModified)
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e
                withContext(Dispatchers.Main) {
                    val msg = if (e is HttpException && e.code() == 404)
                        getString(R.string.invoice_receipt_missing)
                    else
                        getString(R.string.invoice_receipt_error, e.message)
                    Toast.makeText(this@InvoiceActivity, msg, Toast.LENGTH_LONG).show()
                }
            }
        }
    }

    private fun showRemittanceSuccessDialog(receipt: ReceiptDetailsResponse, additional: List<ReceiptDetailsResponse>,
                                           receiptId: String, message: String, isModified: Boolean) {
        val dialogView = LayoutInflater.from(this).inflate(R.layout.dialog_remittance_success, null)

        val imgSuccessIcon = dialogView.findViewById<ImageView>(R.id.imgSuccessIcon)
        if (imgSuccessIcon != null) {
            imgSuccessIcon.alpha = 0f
            imgSuccessIcon.scaleX = 0f
            imgSuccessIcon.scaleY = 0f
            imgSuccessIcon.animate()
                .alpha(1f)
                .scaleX(1f)
                .scaleY(1f)
                .setDuration(AnimationConstants.ANIM_TRANSITION)
                .setInterpolator(android.view.animation.OvershootInterpolator())
                .start()
        }

        val dialog = AlertDialog.Builder(this)
            .setView(dialogView)
            .setCancelable(false)
            .create()

        val tvMessage = dialogView.findViewById<TextView>(R.id.tvSuccessMessage)
        tvMessage.text = message
        if (intent.getStringExtra("MODE") == "REPRINT") {
            dialogView.findViewById<TextView>(R.id.tvReceiptSuccessTitle).setText(R.string.receipt_remittance_title)
        }

        val btnPrint = dialogView.findViewById<Button>(R.id.btnPrintRemittance)
        btnPrint.setOnClickListener {
            val amountVal = etAmount.text.toString().toLongOrNull() ?: 0
            printReceiptClientSide(
                studentName = tvStName.text.toString(),
                className = tvStClass.text.toString(),
                amount = amountVal,
                date = tvDate.text.toString(),
                desc = etDesc.text.toString(),
                receiptId = receiptId,
                isModified = isModified,
                additional = additional
            )
        }

        val details = (listOf(receipt) + additional).flatMapIndexed { index, item ->
            val lines = receiptDetailLines(item, isModified)
            if (index == 0) lines else listOf("") + lines
        }
        dialogView.findViewById<TextView>(R.id.tvReceiptDetails).apply {
            text = details.joinToString("\n")
            visibility = View.VISIBLE
        }
        val btnSavePdf = dialogView.findViewById<Button>(R.id.btnSaveAsPdf)
        receiptPdf.bind(btnSavePdf, "Receipt_$receiptId.pdf") {
            val settings = RetrofitClient.getInstance(this).create(InstituteSettingsApi::class.java).getSettings()
            listOf(settings.name, getString(R.string.invoice_pdf_address, settings.address),
                getString(R.string.invoice_pdf_phone, settings.phone), "") + details +
                listOf("", settings.footer_text ?: getString(R.string.common_thanks))
        }

        val btnRegisterAgain = dialogView.findViewById<Button>(R.id.btnRegisterAgain)
        if (intent.getStringExtra("MODE") == "REPRINT") btnRegisterAgain.visibility = View.GONE
        btnRegisterAgain.setOnClickListener {
            dialog.dismiss()
            resetPaymentSelection()
            etSearch.setText("")
            etDesc.setText("")
            etSearch.requestFocus()
        }

        val btnClose = dialogView.findViewById<Button>(R.id.btnClose)
        btnClose.setOnClickListener {
            dialog.dismiss()
            if (intent.getStringExtra("MODE") == "REPRINT") {
                finish()
            } else {
                resetPaymentSelection()
                etSearch.setText("")
                etDesc.setText("")
            }
        }

        dialog.show()
    }

    private fun printReceiptClientSide(studentName: String, className: String, amount: Long, date: String, desc: String, receiptId: String, isModified: Boolean, additional: List<ReceiptDetailsResponse>) {
        val retrofit = RetrofitClient.getInstance(this)
        val settingsApi = retrofit.create(InstituteSettingsApi::class.java)

        // FIX: Bug 19 - cancel screen work when this Activity is destroyed.

        lifecycleScope.launch(Dispatchers.Main) {
            try {
                val settings = withContext(Dispatchers.IO) { settingsApi.getSettings() }
                
                val instName = settings.name
                val instAddress = settings.address
                val instPhone = settings.phone
                val instFooter = settings.footer_text ?: getString(R.string.invoice_thanks_payment)

                val webView = WebView(this@InvoiceActivity)
                val additionalHtml = additional.joinToString("") { item ->
                    val rows = receiptDetailLines(item, isModified).joinToString("") { line ->
                        "<div class=\"row\">${line.htmlEncode()}</div>"
                    }
                    "<hr><div class=\"box\">$rows</div>"
                }
                val htmlContent = """
                    <html>
                    <head>
                        <style>
                            body { width: 80mm; font-family: Tahoma, sans-serif; direction: rtl; padding: 10px; margin: 0; font-size: 11px; }
                            .header { text-align: center; border-bottom: 1px dashed #333; padding-bottom: 8px; margin-bottom: 15px; }
                            .title { font-size: 15px; font-weight: bold; }
                            .row { margin-bottom: 5px; font-size: 11px; }
                            .label { font-weight: bold; }
                            .footer { margin-top: 15px; text-align: center; font-size: 9px; color: #555; border-top: 1px dashed #333; padding-top: 6px; }
                            .box { padding: 5px; }
                            .stamp { color: #D32F2F; font-size: 16px; font-weight: bold; border: 2px solid #D32F2F; padding: 4px; display: inline-block; margin-top: 6px; }
                        </style>
                    </head>
                    <body>
                        <div class="header">
                            <div class="title">$instName</div>
                            <div style="font-size: 9px; margin-top: 4px;">${getString(R.string.invoice_html_address, instAddress)}</div>
                            <div style="font-size: 9px; margin-top: 2px;">${getString(R.string.invoice_html_phone, instPhone)}</div>
                            <div style="font-size: 11px; font-weight: bold; margin-top: 8px;">${getString(R.string.invoice_html_title)}</div>
                            ${if (isModified) getString(R.string.invoice_html_stamp) else ""}
                        </div>

                        <div class="box">
                            <div class="row"><span class="label">${getString(R.string.invoice_lbl_student)}</span> $studentName</div>
                            <div class="row"><span class="label">${getString(R.string.invoice_lbl_class)}</span> ${android.text.TextUtils.htmlEncode(receiptClassLabel(className))}</div>
                            ${receiptHtmlExtraRows()}
                            <div class="row"><span class="label">${getString(R.string.invoice_lbl_amount)}</span> ${String.format("%,d", amount)} ${getString(R.string.attendance_toman)}</div>
                            <div class="row"><span class="label">${getString(R.string.invoice_lbl_date)}</span> $date</div>
                            <div class="row"><span class="label">${getString(R.string.invoice_lbl_desc)}</span> $desc</div>
                            <div class="row"><span class="label">${getString(R.string.invoice_lbl_receipt)}</span> $receiptId</div>
                        </div>

                        $additionalHtml
                        <div class="footer">
                            $instFooter
                        </div>
                    </body>
                    </html>
                """.trimIndent()

                webView.loadDataWithBaseURL(null, htmlContent, "text/html", "UTF-8", null)

                val printManager = getSystemService(Context.PRINT_SERVICE) as PrintManager
                val printAdapter = webView.createPrintDocumentAdapter("Receipt_$receiptId")

                val printAttributes = PrintAttributes.Builder()
                    .setMediaSize(PrintAttributes.MediaSize.ISO_A5)
                    .build()

                printManager.print("Kharazmi_Receipt_$receiptId", printAdapter, printAttributes)
                
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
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
        val number = receipt.remittance_number
        addLine(R.string.receipt_remittance_number, if (number is Number) number.toLong().toString() else number as? String)
        addLine(R.string.invoice_pdf_student, receipt.student_name)
        addLine(R.string.invoice_pdf_class, receipt.course_name?.let { receiptClassLabel(it, receipt) })
        addLine(R.string.invoice_pdf_teacher, receipt.teacher_name)
        addLine(R.string.invoice_pdf_sessions, receipt.sessions_covered?.toString())
        addLine(R.string.invoice_pdf_paid_to, receiptPaidToLabel(receipt))
        addLine(R.string.invoice_pdf_amount, receipt.amount?.let { String.format(Locale.getDefault(), "%,d", it) })
        addLine(R.string.receipt_payment_method, receipt.payment_method)
        addLine(R.string.invoice_pdf_date, receipt.date)
        addLine(R.string.invoice_pdf_receipt, receipt.tracking_code)
        addLine(R.string.invoice_pdf_desc, receipt.description)
    }

    /** «ریاضی (کد: 100002)» — کد کلاس از رسید سرور، تا دو کلاس هم‌نام روی حواله قابل‌تشخیص باشند. */
    private fun receiptClassLabel(className: String, receipt: ReceiptDetailsResponse? = lastReceipt): String {
        val r = receipt ?: return className
        val code = r.course_code?.trim().orEmpty()
        return if (code.isNotEmpty() && !className.contains(code)) getString(R.string.enroll_label_class, className, code) else className
    }

    /** «سهم معلم — علی احمدی» یا «سهم آموزشگاه»؛ null برای رسید قدیمی. */
    private fun receiptPaidToLabel(r: ReceiptDetailsResponse): String? {
        val wallet = r.wallet_label?.trim().orEmpty()
        if (wallet.isEmpty()) return null
        val who = r.paid_to_name?.trim().orEmpty()
        return if (who.isNotEmpty() && who != wallet) getString(R.string.invoice_paid_to_value, wallet, who) else wallet
    }

    /** ردیف‌های اضافهٔ حوالهٔ چاپی: معلم، تعداد جلسه، واریز به، مانده بدهی کلاس (همه اختیاری). */
    private fun receiptHtmlExtraRows(): String {
        val r = lastReceipt ?: return ""
        val sb = StringBuilder()
        fun row(label: String, value: String) {
            sb.append("<div class=\"row\"><span class=\"label\">").append(label).append("</span> ")
                .append(android.text.TextUtils.htmlEncode(value)).append("</div>")
        }
        r.teacher_name?.takeIf { it.isNotBlank() }?.let { row(getString(R.string.invoice_lbl_teacher), it) }
        r.sessions_covered?.let { row(getString(R.string.invoice_lbl_sessions), it.toString()) }
        receiptPaidToLabel(r)?.let { row(getString(R.string.invoice_lbl_paid_to), it) }
        r.payment_method?.takeIf { it.isNotBlank() }?.let {
            row(getString(R.string.invoice_lbl_payment_method), it)
        }
        if (r.class_remaining_teacher != null && r.class_remaining_institute != null) {
            row(
                getString(R.string.invoice_lbl_remaining),
                String.format("%,d / %,d", r.class_remaining_teacher, r.class_remaining_institute) + " " + getString(R.string.attendance_toman)
            )
        }
        return sb.toString()
    }

    private fun getSimplePersianDate(): String {
        // FIX H3-B2: real Gregorian→Jalali conversion via JalaliUtils (was year-621 approximation).
        return JalaliUtils.todayJalaliString()
    }

    companion object {
        const val EXTRA_PREFILL_STUDENT_ID = "EXTRA_PREFILL_STUDENT_ID"
        const val EXTRA_PREFILL_STUDENT_NAME = "EXTRA_PREFILL_STUDENT_NAME"
        const val EXTRA_PREFILL_CLASS_NAME = "EXTRA_PREFILL_CLASS_NAME"
        const val EXTRA_PREFILL_DEBT = "EXTRA_PREFILL_DEBT"
        const val EXTRA_PREFILL_DEBT_TEACHER = "EXTRA_PREFILL_DEBT_TEACHER"
        const val EXTRA_PREFILL_DEBT_INSTITUTE = "EXTRA_PREFILL_DEBT_INSTITUTE"
        const val EXTRA_PREFILL_UNPAID_SESSIONS = "EXTRA_PREFILL_UNPAID_SESSIONS"
        const val EXTRA_PREFILL_SEARCH_NAME = "EXTRA_PREFILL_SEARCH_NAME"
        const val EXTRA_IS_ADMIN = "IS_ADMIN"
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
        holder.title.text = "$icon ${item.title}"

        // جستجوی دانش‌آموز هنوز enrollment مشخص ندارد؛ بدهی کل/کیف کلی اینجا نمایش داده نمی‌شود.
        // بدهی فقط بعد از انتخاب کلاس در picker و student_class_status می‌آید.
        holder.subtitle.text = "${item.subtitle} | ${item.info}"
        holder.itemView.setOnClickListener { onClick(item) }
    }

    override fun getItemCount() = list.size
}
