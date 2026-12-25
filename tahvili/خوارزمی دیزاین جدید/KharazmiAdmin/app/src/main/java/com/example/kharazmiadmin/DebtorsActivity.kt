package com.example.kharazmiadmin

import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.view.LayoutInflater
import android.os.Bundle
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import androidx.lifecycle.lifecycleScope
import androidx.recyclerview.widget.LinearLayoutManager
import androidx.recyclerview.widget.RecyclerView
import com.google.android.material.button.MaterialButton
import androidx.core.view.isVisible
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import retrofit2.http.GET
import retrofit2.http.Query
import java.util.Locale

private fun formatMoney(value: Long): String = String.format(Locale.US, "%,d", value)

/** نمای مدیریتی بدهکاران؛ اعداد و ردیف‌ها از همان منبع /finance/reports/debtors_grouped می‌آیند. */
data class DebtorTeacherSummary(
    val teacher_id: Int? = null,
    val teacher_name: String = "بدون معلم",
    val debt: Long = 0,
    val students_count: Int = 0,
    val courses: List<String> = emptyList()
)

data class DebtorAgeSummary(
    val bucket: String = "",
    val debt: Long = 0,
    val students_count: Int = 0
)

data class DebtorTeacherRow(
    val teacher_id: Int? = null,
    val teacher_name: String? = "بدون معلم",
    val course_id: Int? = null,
    val course_title: String? = null,
    val enrollment_id: Int? = null,
    val debt: Long = 0,
    val debt_teacher: Long = 0,
    val debt_institute: Long = 0,
    val is_unassigned: Boolean = false
)

data class DebtorRow(
    val student_id: Int,
    val student_name: String = "نامشخص",
    val parent_mobile: String? = null,
    val student_mobile: String? = null,
    val contact_mobile: String? = null,
    val debt_teacher: Long = 0,
    val debt_institute: Long = 0,
    val wallet_debt_teacher: Long = 0,
    val wallet_debt_institute: Long = 0,
    val total_debt: Long = 0,
    val active_courses: List<String> = emptyList(),
    val last_payment_date: String? = null,
    val debt_age_days: Int? = null,
    val debt_age_bucket: String? = null,
    val teachers: List<DebtorTeacherRow>? = null
)

data class DebtorsGroupedResponse(
    val total_debt: Long = 0,
    val debtors_count: Int = 0,
    val wallet_debt_teacher: Long = 0,
    val wallet_debt_institute: Long = 0,
    val by_teacher: List<DebtorTeacherSummary>? = null,
    val by_age: List<DebtorAgeSummary>? = null,
    val unassigned_debt: Long = 0,
    val rows: List<DebtorRow>? = null
)


class DebtorsActivity : BaseActivity() {
    private lateinit var etSearch: EditText
    private lateinit var btnSearch: MaterialButton
    private lateinit var btnExport: MaterialButton
    private lateinit var btnRefresh: MaterialButton
    private lateinit var tvSummary: TextView
    private lateinit var state: PeopleLoadState
    private lateinit var btnDetails: MaterialButton
    private lateinit var btnSms: MaterialButton
    private var loadJob: Job? = null
    private var report: DebtorsGroupedResponse? = null
    private var appliedQuery: String? = null
    private lateinit var rvRows: RecyclerView
    private lateinit var adapter: DebtorsAdapter
    private lateinit var api: DebtorsApi

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_debtors)
        etSearch = findViewById(R.id.etDebtorsSearch)
        btnSearch = findViewById(R.id.btnDebtorsSearch)
        btnExport = findViewById(R.id.btnDebtorsExport)
        btnRefresh = findViewById(R.id.btnDebtorsRefresh)
        tvSummary = findViewById(R.id.tvDebtorsSummary)
        btnDetails = findViewById(R.id.btnDebtorsDetails)
        btnSms = findViewById(R.id.btnDebtorsSms)
        btnSms.isVisible = getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", "") == "admin"
        btnSms.setOnClickListener { chooseDebtorSms() }
        findViewById<MaterialButton>(R.id.btnDebtorsSmsHistory).apply {
            isVisible = btnSms.isVisible
            setOnClickListener { PhoneSmsDrafts.showReminderHistory(this@DebtorsActivity) }
        }
        state = PeopleLoadState(this) { load(appliedQuery) }
        rvRows = findViewById(R.id.rvDebtors)
        api = RetrofitClient.getInstance(this).create(DebtorsApi::class.java)
        adapter = DebtorsAdapter(
            onStudentClick = { id -> startActivity(Intent(this, StudentProfileActivity::class.java).putExtra("STUDENT_ID", id)) },
            onContactClick = ::dial
        )
        rvRows.layoutManager = LinearLayoutManager(this)
        rvRows.adapter = adapter
        btnSearch.setOnClickListener { load() }
        btnRefresh.setOnClickListener { etSearch.setText(""); load() }
        btnExport.setOnClickListener { exportAllDebtors() }
        btnDetails.setOnClickListener { report?.let(::showBreakdown) }
        load()
    }

    private fun load(search: String? = etSearch.text.toString().trim().ifEmpty { null }) {
        loadJob?.cancel()
        val queryChanged = appliedQuery != search
        if (queryChanged) {
            report = null
            adapter.replace(emptyList())
        }
        appliedQuery = search
        btnDetails.isEnabled = false
        btnSms.isEnabled = false
        if (report == null) tvSummary.isVisible = false
        state.show(R.string.redesign_debtors_loading, canRetry = false)
        loadJob = lifecycleScope.launch {
            try {
                val result = api.getGrouped(search)
                ensureActive()
                report = result
                val rows = result.rows.orEmpty().sortedWith(compareByDescending<DebtorRow> { it.total_debt }.thenBy { it.student_id })
                val scope = search?.let { getString(R.string.redesign_debtors_filter, it) }
                    ?: getString(R.string.redesign_debtors_all)
                tvSummary.text = getString(R.string.redesign_debtors_summary, result.debtors_count, formatMoney(result.total_debt), scope)
                tvSummary.isVisible = true
                btnDetails.isEnabled = true
                btnSms.isEnabled = rows.isNotEmpty()
                adapter.replace(rows)
                if (queryChanged && rows.isNotEmpty()) rvRows.scrollToPosition(0)
                if (rows.isEmpty()) state.show(R.string.redesign_debtors_empty, canRetry = false) else state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                state.failed(if (report == null) R.string.redesign_debtors_error else R.string.redesign_debtors_stale)
            }
        }
    }

    private fun chooseDebtorSms() {
        if (!btnSms.isVisible || !btnSms.isEnabled) return
        val drafts = report?.rows.orEmpty().filter { it.total_debt > 0 }.map { row ->
            val body = getString(R.string.phone_sms_debt_body, row.student_name)
            val phone = listOf(row.parent_mobile, row.contact_mobile, row.student_mobile)
                .firstNotNullOfOrNull(PhoneSmsDrafts::normalize)
            PhoneSmsDraft("debtor:${row.student_id}", row.student_name, phone, body)
        }
        PhoneSmsDrafts.select(this, drafts)
    }

    private fun showBreakdown(result: DebtorsGroupedResponse) {
        val details = buildList {
            add(getString(R.string.redesign_debtors_wallet, formatMoney(result.wallet_debt_teacher), formatMoney(result.wallet_debt_institute)))
            add(getString(R.string.redesign_debtors_unassigned, formatMoney(result.unassigned_debt)))
            if (!result.by_age.isNullOrEmpty()) add("")
            result.by_age.orEmpty().forEach { group ->
                val bucket = when (group.bucket) {
                    "0-7" -> getString(R.string.redesign_debtors_age_week)
                    "8-30" -> getString(R.string.redesign_debtors_age_month)
                    "over_30" -> getString(R.string.redesign_debtors_age_old)
                    "no_payment" -> getString(R.string.redesign_debtors_no_payment)
                    else -> getString(R.string.class_finance_count_unknown)
                }
                add(getString(R.string.redesign_debtors_age_line, bucket, group.students_count, formatMoney(group.debt)))
            }
        }
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_debtors_details)
            .setMessage(details.joinToString("\n"))
            .setPositiveButton(R.string.common_understood, null)
            .show()
    }

    private fun dial(phone: String) {
        try {
            startActivity(Intent(Intent.ACTION_DIAL, Uri.fromParts("tel", phone, null)))
        } catch (_: ActivityNotFoundException) {
            Toast.makeText(this, R.string.redesign_parent_no_handler, Toast.LENGTH_LONG).show()
        }
    }

    private fun exportAllDebtors() {
        val base = RetrofitClient.getInstance(this).baseUrl().toString()
        ReportExporter.exportToExcel(
            context = this,
            endpointUrl = "${base}exports/debtors",
            fileName = "debtors_${System.currentTimeMillis()}.csv",
            onStart = { Toast.makeText(this, "در حال ساخت خروجی بدهکاران…", Toast.LENGTH_SHORT).show() },
            onComplete = { Toast.makeText(this, "خروجی بدهکاران آماده شد", Toast.LENGTH_LONG).show() },
            onError = { Toast.makeText(this, "خروجی بدهکاران ناموفق بود: $it", Toast.LENGTH_LONG).show() },
            mimeType = "text/csv"
        )
    }
}

private class DebtorsAdapter(
    private val onStudentClick: (Int) -> Unit,
    private val onContactClick: (String) -> Unit
) : RecyclerView.Adapter<DebtorsAdapter.VH>() {
    private var rows: List<DebtorRow> = emptyList()

    class VH(view: View) : RecyclerView.ViewHolder(view) {
        val name: TextView = view.findViewById(R.id.tvDebtorName)
        val amount: TextView = view.findViewById(R.id.tvDebtorAmount)
        val details: TextView = view.findViewById(R.id.tvDebtorDetails)
        val open: MaterialButton = view.findViewById(R.id.btnOpenDebtorProfile)
        val contact: MaterialButton = view.findViewById(R.id.btnContactDebtor)
    }

    override fun onCreateViewHolder(parent: ViewGroup, viewType: Int): VH = VH(
        LayoutInflater.from(parent.context).inflate(R.layout.item_debtor, parent, false)
    )

    override fun onBindViewHolder(holder: VH, position: Int) {
        val row = rows[position]
        val context = holder.itemView.context
        val phone = listOfNotNull(row.contact_mobile, row.parent_mobile, row.student_mobile)
            .firstOrNull { it.isNotBlank() }?.trim()
        val classes = row.teachers.orEmpty().map { item ->
            val scope = if (item.is_unassigned) context.getString(R.string.redesign_debtors_unassigned_label)
                else EnrollmentLabels.classIdentity(context, item.course_title, null, item.teacher_name).replace("\n", " · ")
            context.getString(R.string.redesign_debtors_class_row, scope,
                formatMoney(item.debt_teacher), formatMoney(item.debt_institute), formatMoney(item.debt))
        }
        holder.name.text = row.student_name
        holder.amount.text = context.getString(R.string.redesign_debtors_amount, formatMoney(row.total_debt))
        holder.details.text = (classes.ifEmpty { listOf(context.getString(R.string.redesign_debtors_unknown_classes)) } + listOf(
            context.getString(R.string.redesign_debtors_wallet, formatMoney(row.wallet_debt_teacher), formatMoney(row.wallet_debt_institute)),
            context.getString(R.string.redesign_debtors_contact_line,
                row.last_payment_date ?: context.getString(R.string.redesign_debtors_no_payment),
                phone ?: context.getString(R.string.pcon_unset))
        )).joinToString("\n\n")
        holder.open.contentDescription = context.getString(R.string.redesign_debtors_open_named, row.student_name)
        holder.open.setOnClickListener { onStudentClick(row.student_id) }
        holder.contact.isEnabled = phone != null
        holder.contact.contentDescription = context.getString(R.string.redesign_debtors_contact_named, row.student_name)
        holder.contact.setOnClickListener { phone?.let(onContactClick) }
    }

    override fun getItemCount(): Int = rows.size
    fun replace(value: List<DebtorRow>) { rows = value; notifyDataSetChanged() }
}
