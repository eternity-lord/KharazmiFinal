package com.example.kharazmiadmin

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.print.PrintAttributes
import android.print.PrintManager
import android.view.View
import android.webkit.WebView
import android.webkit.WebViewClient
import android.widget.*
import androidx.core.net.toUri
import androidx.core.widget.doAfterTextChanged
import androidx.lifecycle.lifecycleScope
import com.google.android.material.textfield.TextInputEditText
import com.google.android.material.textfield.TextInputLayout
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

// مدل‌های داده برای رتروفیت جدید گزارش‌گیری متمرکز
data class FinancialSummaryResponse(
    val user_type: String,
    val year: Int,
    val month: Int,
    val monthly: FinancialMetrics,
    val yearly: FinancialMetrics,
    // O-10: پرداخت‌های بی‌تاریخ در جمع‌های ماه/سال نمی‌آیند؛ این دو فیلد آن‌ها را آشکار می‌کنند.
    // nullable با پیش‌فرض تا اپ با پاسخ سرورِ قدیمی هم نشکند.
    val undated_count: Int? = null,
    val undated_amount: Long? = null,
    // توضیح «چرا صفر است؟» — nullable تا سرور قدیمی اپ را نشکند
    val diagnostics: ReportDiagnostics? = null
)

data class ReportDiagnostics(
    val session_charges_total: Int = 0,
    val session_charges_in_period: Int = 0,
    val session_charges_undated: Int = 0,
    val last_session_charge_date: String? = null,
    val prepaid_count: Int = 0,
    val prepaid_amount: Long = 0
)

data class FinancialMetrics(
    val total: Long,
    val collected: Long,
    val uncollected: Long
)

data class PaymentTimelineItem(
    val transaction_id: Int? = null, val date: String? = null,
    val amount: Long? = null, val target_wallet: String? = null,
    val payment_link: String? = null
)

data class NextInstallmentItem(
    val id: Int? = null, val amount: Long? = null, val due_date: String? = null,
    val remaining_amount: Long? = null, val payment_link: String? = null
)

data class StudentStatementTeacher(
    val enrollment_id: Int? = null,
    val teacher_id: Int? = null,
    val teacher_name: String? = null,
    val course_id: Int? = null,
    val course_title: String? = null,
    val course_code: String? = null,
    val branch_id: Int? = null,
    val paid_teacher: Long = 0,
    val paid_institute: Long = 0,
    val debt_teacher: Long = 0,
    val debt_institute: Long = 0,
    val debt: Long = 0,
    val tuition: Long = 0,
    val enrollment_status: String? = null,
    val teacher_profile_path: String? = null,
    val is_unassigned: Boolean = false
)

data class StudentStatementResponse(
    val student_id: Int,
    val student_name: String,
    val student_code: String,
    val total_paid_institute: Long,
    val total_debt_institute: Long,
    // Class-scoped totals are separate from the legacy aggregate wallet fields.
    val class_paid_institute: Long? = null,
    val class_debt_institute: Long? = null,
    val class_debt_total: Long? = null,
    val unassigned_debt: Long = 0,
    val teacher_name: String? = null,
    val teachers: List<StudentStatementTeacher> = emptyList(),
    val payment_timeline: List<PaymentTimelineItem> = emptyList(),
    val next_installment: NextInstallmentItem? = null,
    val payment_link: String? = null,
    val institute_card_number: String,
    val institute_name: String,
    val address: String,
    val phone: String,
    val footer_text: String
)

data class SearchStudentItem(
    val type: String,
    val id: Int,
    val title: String,
    val subtitle: String,
    val info: String,
    val student_id: Int? = null
)

data class TeacherItem(
    val id: Int,
    // FIX(null-data): نام legacy ممکن است null باشد — null‌پذیر تا فیلتر گزارش (لیست مربیان)
    // با یک رکورد ناقص نشکند؛ فال‌بک در محل نمایش.
    val first_name: String? = null,
    val last_name: String? = null
)


class ReportActivity : BaseActivity() {

    private lateinit var api: ReportNewApi
    
    // فیلترها و کامپوننت‌های محدوده
    private lateinit var rgReportScope: RadioGroup
    private lateinit var rbScopeInstitute: RadioButton
    private lateinit var rbScopeTeacher: RadioButton
    private lateinit var tilTeacherFilter: TextInputLayout
    private lateinit var acTeacherFilter: AutoCompleteTextView
    private lateinit var acYearFilter: AutoCompleteTextView
    private lateinit var acMonthFilter: AutoCompleteTextView
    private lateinit var btnFetchFinancialSummary: Button
    private lateinit var btnExportFinancial: Button
    // O-10: خط هشدار پول بی‌تاریخ (nullable: اگر چیدمان قدیمی بود، اپ نباید بشکند)
    private var tvUndatedWarning: TextView? = null
    private var tvReportStatus: TextView? = null
    private var tvReportHint: TextView? = null

    // مقادیر خروجی آمار مالی
    private lateinit var tvMonthlyTitle: TextView
    private lateinit var tvMonthlyTotal: TextView
    private lateinit var tvMonthlyCollected: TextView
    private lateinit var tvMonthlyUncollected: TextView
    
    private lateinit var cardYearlySummary: View
    private lateinit var tvYearlyTitle: TextView
    private lateinit var tvYearlyTotal: TextView
    private lateinit var tvYearlyCollected: TextView
    private lateinit var tvYearlyUncollected: TextView

    // بخش صورت‌حساب دانش‌آموز
    private lateinit var etStudentSearchName: TextInputEditText
    private lateinit var btnSearchStudentStatement: Button
    private lateinit var llStatementResult: View
    private lateinit var tvStatementStudentName: TextView
    private lateinit var tvStatementStudentCode: TextView
    private lateinit var tvStatementPaid: TextView
    private lateinit var tvStatementDebt: TextView
    private lateinit var tvStatementTeacher: TextView
    private lateinit var tvStatementNextDue: TextView
    private lateinit var tvStatementTimeline: TextView
    private lateinit var btnStatementPay: Button
    private lateinit var btnPrintStatement: Button

    // حالت‌ها و متغیرهای کمکی
    private data class ReportFilter(val scope: String, val teacherId: Int?, val label: String, val year: Int, val month: Int)
    private var teacherByLabel: Map<String, TeacherItem> = emptyMap()
    private var renderedFilter: ReportFilter? = null
    private var previewJob: Job? = null
    private var statementJob: Job? = null
    private lateinit var monthlyCard: View
    private lateinit var statementStatus: TextView
    private lateinit var reportScopeText: TextView
    private var canExport = false
    private var currentUserRole: String = ""
    private var currentStudentIdForPrint: Int? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_report)
        if (getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", null) == "admin") {
            findViewById<android.view.View>(R.id.btnOpenAnalyticalReports).apply {
                visibility = android.view.View.VISIBLE
                setOnClickListener { startActivity(android.content.Intent(this@ReportActivity, AnalyticalReportsActivity::class.java)) }
            }
        }

        // ۱. انتساب ویوها
        rgReportScope = findViewById(R.id.rgReportScope)
        rbScopeInstitute = findViewById(R.id.rbScopeInstitute)
        rbScopeTeacher = findViewById(R.id.rbScopeTeacher)
        tilTeacherFilter = findViewById(R.id.tilTeacherFilter)
        acTeacherFilter = findViewById(R.id.acTeacherFilter)
        acYearFilter = findViewById(R.id.acYearFilter)
        acMonthFilter = findViewById(R.id.acMonthFilter)
        btnFetchFinancialSummary = findViewById(R.id.btnFetchFinancialSummary)
        btnExportFinancial = findViewById(R.id.btnExportFinancial)
        tvUndatedWarning = findViewById(R.id.tvUndatedWarning)
        tvReportStatus = findViewById(R.id.tvReportStatus)
        reportScopeText = findViewById(R.id.tvReportAppliedScope)
        statementStatus = findViewById(R.id.tvReportStatementStatus)
        monthlyCard = findViewById(R.id.cardMonthlySummary)
        tvReportHint = findViewById(R.id.tvReportHint)

        tvMonthlyTitle = findViewById(R.id.tvMonthlyTitle)
        tvMonthlyTotal = findViewById(R.id.tvMonthlyTotal)
        tvMonthlyCollected = findViewById(R.id.tvMonthlyCollected)
        tvMonthlyUncollected = findViewById(R.id.tvMonthlyUncollected)

        cardYearlySummary = findViewById(R.id.cardYearlySummary)
        tvYearlyTitle = findViewById(R.id.tvYearlyTitle)
        tvYearlyTotal = findViewById(R.id.tvYearlyTotal)
        tvYearlyCollected = findViewById(R.id.tvYearlyCollected)
        tvYearlyUncollected = findViewById(R.id.tvYearlyUncollected)

        etStudentSearchName = findViewById(R.id.etStudentSearchName)
        btnSearchStudentStatement = findViewById(R.id.btnSearchStudentStatement)
        llStatementResult = findViewById(R.id.llStatementResult)
        tvStatementStudentName = findViewById(R.id.tvStatementStudentName)
        tvStatementStudentCode = findViewById(R.id.tvStatementStudentCode)
        tvStatementPaid = findViewById(R.id.tvStatementPaid)
        tvStatementDebt = findViewById(R.id.tvStatementDebt)
        tvStatementTeacher = findViewById(R.id.tvStatementTeacher)
        tvStatementNextDue = findViewById(R.id.tvStatementNextDue)
        tvStatementTimeline = findViewById(R.id.rvPaymentTimeline)
        btnStatementPay = findViewById(R.id.btnStatementPay)
        btnPrintStatement = findViewById(R.id.btnPrintStatement)
        

        // ۲. دریافت اطلاعات ورود و امنیت مربی
        val credsPrefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        currentUserRole = credsPrefs.getString("USER_ROLE", "") ?: ""
        val subRole = credsPrefs.getString("USER_SUB_ROLE", "")
        canExport = currentUserRole != "teacher" && subRole == "admin"
        btnExportFinancial.visibility = if (canExport) View.VISIBLE else View.GONE
        btnExportFinancial.isEnabled = false
        monthlyCard.visibility = View.GONE
        cardYearlySummary.visibility = View.GONE

        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(ReportNewApi::class.java)

        // ۳. پر کردن گزینه‌های سال و ماه شمسی
        setupDateDropdowns()

        // ۴. بررسی دسترسی‌ها
        if (currentUserRole == "teacher") {
            // مخفی‌سازی کامل بخش انتخاب آموزشگاه/معلم برای مربی لاگین شده
            findViewById<View>(R.id.cardReportTypeSelector).visibility = View.GONE
            tilTeacherFilter.visibility = View.GONE
            rbScopeTeacher.isChecked = true
        } else {
            fetchTeachersList()
            rgReportScope.setOnCheckedChangeListener { _, checkedId ->
                tilTeacherFilter.visibility = if (checkedId == R.id.rbScopeTeacher) View.VISIBLE else View.GONE
                clearPreview()
            }
        }
        listOf(acTeacherFilter, acYearFilter, acMonthFilter).forEach { dropDown ->
            dropDown.doAfterTextChanged { clearPreview() }
        }
        btnFetchFinancialSummary.setOnClickListener { fetchReport(if (rbScopeTeacher.isChecked) "teacher" else "institute") }
        btnExportFinancial.setOnClickListener { exportFinancialReport() }
        etStudentSearchName.doAfterTextChanged { clearStatement() }

        // ۶. دکمه جستجوی صورت‌حساب دانش‌آموز
        btnSearchStudentStatement.setOnClickListener {
            performStudentSearch()
        }

        // ۷. دکمه پرینت و چاپ رسمی صورت‌حساب
        btnPrintStatement.setOnClickListener {
            currentStudentIdForPrint?.let { studentId ->
                printStatementDirect(studentId)
            } ?: Toast.makeText(this, getString(R.string.rpt_no_student), Toast.LENGTH_SHORT).show()
        }
        // دکمهٔ پرداخت فقط پس از دریافت صورت‌حساب و با شناسهٔ واقعی دانش‌آموز فعال می‌شود.
        btnStatementPay.visibility = View.GONE
    }

    override fun onPostCreate(savedInstanceState: Bundle?) {
        super.onPostCreate(savedInstanceState)
        if (currentUserRole == "teacher") fetchReport("teacher")
    }

    private fun clearPreview() {
        previewJob?.cancel()
        renderedFilter = null
        monthlyCard.visibility = View.GONE
        cardYearlySummary.visibility = View.GONE
        reportScopeText.visibility = View.GONE
        tvReportHint?.visibility = View.GONE
        tvUndatedWarning?.visibility = View.GONE
        btnExportFinancial.isEnabled = false
        setReportStatus(null)
    }

    private fun setupDateDropdowns() {
        // سال‌های شمسی انتخابی
        val today = JalaliUtils.todayJalaliString().split("/")
        val jy = today[0].toInt()
        val jm = today[1].toInt()
        val years = (minOf(1404, jy - 3)..maxOf(1407, jy + 1)).map { it.toString() }
        val yearAdapter = ArrayAdapter(this, android.R.layout.simple_dropdown_item_1line, years)
        acYearFilter.setAdapter(yearAdapter)

        // ماه‌های شمسی انتخابی
        val months = arrayOf("01", "02", "03", "04", "05", "06", "07", "08", "09", "10", "11", "12")
        val monthAdapter = ArrayAdapter(this, android.R.layout.simple_dropdown_item_1line, months)
        acMonthFilter.setAdapter(monthAdapter)

        // سال و ماه جاری شمسی با مبدل دقیق پروژه (قبلاً تقریب «روز ۲۱ هر ماه» بود که در چند ماه
        // ۱–۲ روز آخر/اول ماه را به ماه قبل/بعد می‌برد و گزارش ماه اشتباه را نشان می‌داد).
        acYearFilter.setText(jy.toString(), false)
        acMonthFilter.setText(String.format(java.util.Locale.US, "%02d", jm), false)
    }

    private fun fetchTeachersList() {
        val retry = findViewById<Button>(R.id.btnReportRetryTeachers)
        retry.visibility = View.GONE
        lifecycleScope.launch {
            try {
                val fallback = getString(R.string.common_person_unknown)
                teacherByLabel = api.getTeachersList().associateBy {
                    val name = "${it.first_name.orEmpty()} ${it.last_name.orEmpty()}".trim().ifBlank { fallback }
                    "$name (${it.id})"
                }
                acTeacherFilter.setAdapter(ArrayAdapter(this@ReportActivity,
                    android.R.layout.simple_dropdown_item_1line, teacherByLabel.keys.toList()))
                acTeacherFilter.setOnClickListener { acTeacherFilter.showDropDown() }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                retry.setOnClickListener { fetchTeachersList() }
                retry.visibility = View.VISIBLE
            }
        }
    }

    private fun exportFinancialReport() {
        if (!canExport) return
        val filter = renderedFilter ?: return
        val month = String.format(java.util.Locale.US, "%02d", filter.month)
        val start = "${filter.year}/$month/01"
        val end = (31 downTo 28).map { "${filter.year}/$month/$it" }.firstOrNull {
            JalaliUtils.parseProjectDate(it) != null
        } ?: return
        val label = if (filter.teacherId == null) getString(R.string.redesign_report_export_branch) else filter.label
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_report_export)
            .setMessage(getString(R.string.redesign_report_export_confirm, start, end, label))
            .setNegativeButton(R.string.common_cancel, null)
            .setPositiveButton(R.string.redesign_report_export) { _, _ ->
                val endpoint = "reports/financial/excel".toUri().buildUpon()
                    .appendQueryParameter("start_date", start)
                    .appendQueryParameter("end_date", end)
                filter.teacherId?.let { endpoint.appendQueryParameter("teacher_id", it.toString()) }
                ReportExporter.exportToExcel(
                    context = this,
                    endpointUrl = endpoint.build().toString(),
                    fileName = "financial_report_${filter.year}_${month}_${System.currentTimeMillis()}.xlsx",
                    onStart = { Toast.makeText(this, R.string.txn_excel_start, Toast.LENGTH_SHORT).show() },
                    onComplete = { Toast.makeText(this, R.string.txn_excel_done, Toast.LENGTH_LONG).show() },
                    onError = { error -> Toast.makeText(this, getString(R.string.txn_excel_error, error), Toast.LENGTH_LONG).show() }
                )
            }
            .show()
    }

    private fun setReportStatus(message: String?, isError: Boolean = false) {
        tvReportStatus?.let { status ->
            if (message.isNullOrBlank()) {
                status.visibility = View.GONE
            } else {
                status.text = message
                status.setTextColor(
                    UiColors.resolve(
                        this,
                        if (isError) R.color.ds_danger else R.color.ds_text_secondary
                    )
                )
                status.visibility = View.VISIBLE
            }
        }
    }

    private fun fetchReport(scope: String) {
        clearPreview()
        val year = acYearFilter.text.toString().trim().toIntOrNull()
        val month = acMonthFilter.text.toString().trim().toIntOrNull()
        if (year == null || year !in 1000..1699 || month == null || month !in 1..12) {
            setReportStatus(getString(R.string.redesign_report_period_invalid), isError = true)
            return
        }
        val teacherLabel = acTeacherFilter.text.toString().trim()
        val teacherId = if (scope == "teacher" && currentUserRole != "teacher") teacherByLabel[teacherLabel]?.id else null
        if (scope == "teacher" && currentUserRole != "teacher" && teacherId == null) {
            setReportStatus(getString(R.string.rpt_pick_tutor), isError = true)
            return
        }
        val label = when {
            teacherId != null -> teacherLabel
            scope == "teacher" -> getString(R.string.redesign_report_own)
            else -> getString(R.string.redesign_report_institute)
        }
        val filter = ReportFilter(scope, teacherId, label, year, month)
        setReportStatus(getString(R.string.redesign_report_loading))
        previewJob = lifecycleScope.launch(Dispatchers.IO) {
            try {
                val summary = api.getFinancialSummary(filter.scope, filter.teacherId, filter.year, filter.month)
                withContext(Dispatchers.Main) {
                    ensureActive()
                    val samePeriod = summary.year == filter.year && summary.month == filter.month
                    renderedFilter = filter.takeIf { samePeriod }
                    setReportStatus(null)
                    reportScopeText.text = getString(R.string.redesign_report_scope, filter.label, summary.year, summary.month)
                    reportScopeText.visibility = View.VISIBLE
                    monthlyCard.visibility = View.VISIBLE
                    btnExportFinancial.isEnabled = canExport && samePeriod
                    tvMonthlyTitle.text = getString(R.string.rpt_monthly_title, summary.year.toString(), summary.month.toString())
                    tvMonthlyTotal.text = getString(R.string.common_toman_format, summary.monthly.total)
                    tvMonthlyCollected.text = getString(R.string.common_toman_format, summary.monthly.collected)
                    tvMonthlyUncollected.text = getString(R.string.common_toman_format, summary.monthly.uncollected)

                    // توضیح صفر بودن/پیش‌پرداخت‌ها (فقط نمایش؛ اعداد بالا دست‌نخورده‌اند)
                    ReportHints.bind(this@ReportActivity, tvReportHint, summary.monthly, summary.diagnostics)

                    // O-10: هشدار «پول بی‌تاریخ» — مبلغی که در جمع‌های ماه/سالِ بالا نیست.
                    val undatedAmount = summary.undated_amount ?: 0L
                    val undatedCount = summary.undated_count ?: 0
                    tvUndatedWarning?.let { warning ->
                        if (undatedAmount > 0) {
                            warning.text = getString(
                                R.string.rpt_undated_warning,
                                String.format("%,d", undatedCount),
                                String.format("%,d", undatedAmount)
                            )
                            warning.visibility = View.VISIBLE
                        } else {
                            warning.visibility = View.GONE
                        }
                    }

                    if (scope == "teacher") {
                        cardYearlySummary.visibility = View.VISIBLE
                        tvYearlyTitle.text = getString(R.string.rpt_yearly_title, summary.year.toString())
                        tvYearlyTotal.text = getString(R.string.common_toman_format, summary.yearly.total)
                        tvYearlyCollected.text = getString(R.string.common_toman_format, summary.yearly.collected)
                        tvYearlyUncollected.text = getString(R.string.common_toman_format, summary.yearly.uncollected)
                    } else {
                        cardYearlySummary.visibility = View.GONE
                    }
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    setReportStatus(getString(R.string.redesign_report_error), isError = true)
                }
            }
        }
    }

    private fun clearStatement() {
        statementJob?.cancel()
        currentStudentIdForPrint = null
        llStatementResult.visibility = View.GONE
        statementStatus.visibility = View.GONE
    }

    private fun setStatementStatus(message: Int) {
        statementStatus.setText(message)
        statementStatus.visibility = View.VISIBLE
    }

    private fun performStudentSearch() {
        val query = etStudentSearchName.text.toString().trim()
        clearStatement()
        if (query.isEmpty()) {
            etStudentSearchName.error = getString(R.string.rpt_enter_name)
            return
        }
        etStudentSearchName.error = null
        setStatementStatus(R.string.redesign_report_student_loading)
        statementJob = lifecycleScope.launch {
            try {
                val students = api.searchAdvanced(query).filter { it.type == "student" }
                ensureActive()
                when (students.size) {
                    0 -> setStatementStatus(R.string.rpt_student_nf)
                    1 -> fetchStudentStatement(students[0].student_id ?: students[0].id)
                    else -> {
                        statementStatus.visibility = View.GONE
                        showMultipleStudentsDialog(students)
                    }
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                setStatementStatus(R.string.rpt_search_error)
            }
        }
    }

    private fun showMultipleStudentsDialog(list: List<SearchStudentItem>) {
        val names = list.map { "${it.title} - ${it.subtitle}" }.toTypedArray()
        redesignAlertDialog(this)
            .setTitle(getString(R.string.rpt_pick_title))
            .setItems(names) { _, which ->
                val selected = list[which]
                val stId = selected.student_id ?: selected.id
                fetchStudentStatement(stId)
            }
            .setNegativeButton(getString(R.string.common_cancel), null)
            .show()
    }

    private fun fetchStudentStatement(studentId: Int) {
        clearStatement()
        setStatementStatus(R.string.redesign_report_statement_loading)
        statementJob = lifecycleScope.launch(Dispatchers.IO) {
            try {
                val stmt = api.getStudentStatement(studentId)
                withContext(Dispatchers.Main) {
                    ensureActive()
                    statementStatus.visibility = View.GONE
                    currentStudentIdForPrint = studentId
                    llStatementResult.visibility = View.VISIBLE
                    tvStatementStudentName.text = getString(R.string.rpt_stmt_name, stmt.student_name)
                    tvStatementStudentCode.text = getString(R.string.rpt_stmt_code, stmt.student_code)
                    tvStatementStudentName.setOnClickListener {
                        startActivity(Intent(this@ReportActivity, StudentProfileActivity::class.java).apply {
                            putExtra("STUDENT_ID", studentId)
                        })
                    }
                    // Prefer the new class-scoped totals; old servers fall back to
                    // the legacy aggregate fields without breaking the screen.
                    val classPaidInstitute = stmt.class_paid_institute ?: stmt.total_paid_institute
                    val classDebtInstitute = stmt.class_debt_institute ?: stmt.total_debt_institute
                    tvStatementPaid.text = getString(R.string.common_toman_format, classPaidInstitute)
                    tvStatementDebt.text = getString(R.string.common_toman_format, classDebtInstitute)
                    val teacherLines = stmt.teachers.joinToString("\n") { item ->
                        val teacher = item.teacher_name ?: "بدون معلم"
                        val course = item.course_title ?: "بدون کلاس / بدهی عمومی"
                        val teacherDebt = String.format(java.util.Locale.US, "%,d", item.debt_teacher)
                        val instituteDebt = String.format(java.util.Locale.US, "%,d", item.debt_institute)
                        val totalDebt = String.format(java.util.Locale.US, "%,d", item.debt)
                        "$teacher / $course — بدهی معلم: $teacherDebt، بدهی آموزشگاه: $instituteDebt، کل: $totalDebt تومان"
                    }
                    tvStatementTeacher.text = if (teacherLines.isNotBlank()) teacherLines else
                        "معلم بدهکار: ${stmt.teacher_name ?: "بدون معلم"}"
                    tvStatementTeacher.setOnClickListener {
                        val teacherRows = stmt.teachers.filter { it.teacher_id != null }
                        if (teacherRows.isEmpty()) return@setOnClickListener
                        val labels = teacherRows.map {
                            "${it.teacher_name ?: "بدون معلم"} | بدهی معلم: ${it.debt_teacher} | بدهی آموزشگاه: ${it.debt_institute}"
                        }.toTypedArray()
                        redesignAlertDialog(this@ReportActivity)
                            .setTitle(R.string.redesign_report_pick_teacher)
                            .setItems(labels) { _, which ->
                                teacherRows[which].teacher_id?.let { teacherId ->
                                    startActivity(Intent(this@ReportActivity, TeacherProfileActivity::class.java).apply {
                                        putExtra("TEACHER_ID", teacherId)
                                    })
                                }
                            }
                            .setNegativeButton(getString(R.string.common_cancel), null)
                            .show()
                    }
                    tvStatementNextDue.text = stmt.next_installment?.let {
                        "قسط بعدی: ${it.due_date ?: "نامشخص"} | ${it.remaining_amount ?: it.amount ?: 0} تومان"
                    } ?: "قسط بازی ندارد"
                    tvStatementTimeline.text = stmt.payment_timeline.joinToString("\n") {
                        "${it.date ?: "تاریخ نامشخص"} — ${it.amount ?: 0} تومان"
                    }.ifEmpty { "تاریخچه پرداختی وجود ندارد" }
                    btnStatementPay.visibility = if (stmt.next_installment != null) View.VISIBLE else View.GONE
                    btnStatementPay.setOnClickListener {
                        // گزارش می‌تواند چند enrollment داشته باشد؛ ابتدا کلاس را انتخاب می‌کنیم
                        // تا prefill بدهی و enrollment_id همیشه از همان ردیف بیاید.
                        val teacherRows = stmt.teachers.filter { !it.is_unassigned && (it.enrollment_id ?: 0) > 0 }
                        if (teacherRows.isEmpty()) {
                            Toast.makeText(this@ReportActivity, "برای پرداخت، کلاس فعالی وجود ندارد", Toast.LENGTH_LONG).show()
                            return@setOnClickListener
                        }
                        val labels = teacherRows.map { row ->
                            EnrollmentLabels.classIdentity(this@ReportActivity, row.course_title, row.course_code, row.teacher_name)
                        }.toTypedArray()
                        fun openSelected(row: StudentStatementTeacher) {
                            val enrollmentId = row.enrollment_id
                            if (enrollmentId == null || enrollmentId <= 0) {
                                Toast.makeText(this@ReportActivity, "برای بدهی بدون کلاس امکان ثبت پرداخت کلاس‌محور وجود ندارد", Toast.LENGTH_LONG).show()
                                return
                            }
                            startActivity(Intent(this@ReportActivity, InvoiceActivity::class.java).apply {
                                putExtra(InvoiceActivity.EXTRA_IS_ADMIN, true)
                                putExtra(InvoiceActivity.EXTRA_PREFILL_STUDENT_ID, studentId)
                                putExtra(InvoiceActivity.EXTRA_PREFILL_STUDENT_NAME, stmt.student_name)
                                putExtra(InvoiceActivity.EXTRA_PREFILL_CLASS_NAME, labels[teacherRows.indexOf(row)])
                                putExtra(InvoiceActivity.EXTRA_PREFILL_DEBT, row.debt)
                                putExtra(InvoiceActivity.EXTRA_PREFILL_DEBT_TEACHER, row.debt_teacher)
                                putExtra(InvoiceActivity.EXTRA_PREFILL_DEBT_INSTITUTE, row.debt_institute)
                                putExtra(InvoiceActivity.EXTRA_PREFILL_ENROLLMENT_ID, enrollmentId)
                                putExtra(InvoiceActivity.EXTRA_PREFILL_COURSE_ID, row.course_id ?: -1)
                            })
                        }
                        if (teacherRows.size == 1) {
                            openSelected(teacherRows[0])
                        } else {
                            redesignAlertDialog(this@ReportActivity)
                                .setTitle(R.string.redesign_report_pick_class)
                                .setItems(labels) { _, which -> openSelected(teacherRows[which]) }
                                .setNegativeButton(getString(R.string.common_cancel), null)
                                .show()
                        }
                    }
                }
            } catch (e: Exception) {
                // FIX: Bug 19 - cancellation is not a network/UI error.
                if (e is kotlinx.coroutines.CancellationException) throw e;
                withContext(Dispatchers.Main) {
                    setStatementStatus(R.string.rpt_stmt_error)
                }
            }
        }
    }

    private fun printStatementDirect(studentId: Int) {
        Toast.makeText(this, getString(R.string.rpt_rendering), Toast.LENGTH_SHORT).show()
        
        val webView = WebView(this)
        webView.webViewClient = object : WebViewClient() {
            override fun onPageFinished(view: WebView, url: String) {
                val printManager = getSystemService(Context.PRINT_SERVICE) as PrintManager
                val printAdapter = webView.createPrintDocumentAdapter("Kharazmi_Student_Statement")
                val jobName = getString(R.string.rpt_job_name)
                printManager.print(jobName, printAdapter, PrintAttributes.Builder().build())
            }
        }

        val token = SecureLoginStore.getToken(this)  // FIX M22: توکن از حافظه‌ی رمزشده.
        val headers = HashMap<String, String>()
        if (token.isNotEmpty()) {
            headers["Authorization"] = "Bearer $token"
        }

        val retrofit = RetrofitClient.getInstance(this)
        val baseUrl = retrofit.baseUrl().toString()
        val url = "${baseUrl}reports/student_statement/print?student_id=$studentId"

        webView.loadUrl(url, headers)
    }
}
