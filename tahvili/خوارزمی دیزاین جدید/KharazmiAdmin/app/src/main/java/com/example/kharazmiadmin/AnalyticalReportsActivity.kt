package com.example.kharazmiadmin

import android.net.Uri
import android.os.Bundle
import android.view.View
import android.widget.LinearLayout
import android.widget.TextView
import androidx.activity.result.contract.ActivityResultContracts
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.lifecycleScope
import com.google.android.material.button.MaterialButton
import com.google.android.material.tabs.TabLayout
import com.google.android.material.textfield.TextInputEditText
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import retrofit2.HttpException

class AnalyticalReportsActivity : AppCompatActivity() {
    class ExportState : ViewModel() { var bytes: ByteArray? = null }

    private lateinit var exportState: ExportState
    private lateinit var api: AnalyticalReportsApi
    private lateinit var state: PeopleLoadState
    private lateinit var text: AnalyticalReportText
    private lateinit var tabs: TabLayout
    private lateinit var start: TextInputEditText
    private lateinit var end: TextInputEditText
    private lateinit var metrics: LinearLayout
    private var applied: Map<String, String>? = null
    private var result: AnalyticalReport? = null
    private var branch: AnalyticalOption? = null
    private var course: AnalyticalOption? = null
    private var teacher: AnalyticalOption? = null
    private var busy = false
    private var tabQueued = false
    private val keys = listOf("class", "teacher", "finance")
    private val xlsxPicker = registerForActivityResult(ActivityResultContracts.CreateDocument(XLSX)) { save(it) }
    private val pdfPicker = registerForActivityResult(ActivityResultContracts.CreateDocument("application/pdf")) { save(it) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (getSharedPreferences("UserCreds", MODE_PRIVATE).getString("USER_SUB_ROLE", null) != "admin" ||
            SecureLoginStore.getToken(this).isBlank()) {
            finish()
            return
        }
        exportState = ViewModelProvider(this)[ExportState::class.java]
        setContentView(R.layout.activity_analytical_reports)
        api = RetrofitClient.getInstance(this).create(AnalyticalReportsApi::class.java)
        state = PeopleLoadState(this) { applyDraft() }
        text = AnalyticalReportText(this)
        start = findViewById(R.id.analyticsStart)
        end = findViewById(R.id.analyticsEnd)
        metrics = findViewById(R.id.analyticsMetrics)
        tabs = findViewById(R.id.analyticsTabs)
        val today = JalaliUtils.todayJalaliString(java.util.TimeZone.getTimeZone("Asia/Tehran"))
        start.setText(savedInstanceState?.getString("analyticsStart") ?: today.substringBeforeLast('/') + "/01")
        end.setText(savedInstanceState?.getString("analyticsEnd") ?: today)
        branch = loadOption(savedInstanceState, "branch")
        course = loadOption(savedInstanceState, "course")
        teacher = loadOption(savedInstanceState, "teacher")
        showDraftScope()
        listOf(R.string.analytics_class, R.string.analytics_teacher, R.string.analytics_finance).forEach {
            tabs.addTab(tabs.newTab().setText(it))
        }
        tabs.getTabAt(savedInstanceState?.getInt("analyticsTab") ?: 0)?.select()
        tabs.addOnTabSelectedListener(object : TabLayout.OnTabSelectedListener {
            override fun onTabReselected(tab: TabLayout.Tab) = Unit
            override fun onTabUnselected(tab: TabLayout.Tab) = Unit
            override fun onTabSelected(tab: TabLayout.Tab) {
                clearReport()
                if (busy) tabQueued = true else applied?.let(::load) ?: applyDraft()
            }
        })
        findViewById<View>(R.id.analyticsFilters).setOnClickListener { filterChooser() }
        findViewById<View>(R.id.analyticsApply).setOnClickListener { applyDraft() }
        findViewById<View>(R.id.analyticsExcel).setOnClickListener { export(pdf = false) }
        findViewById<View>(R.id.analyticsPdf).setOnClickListener { export(pdf = true) }
        applyDraft()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        if (!::start.isInitialized) { super.onSaveInstanceState(outState); return }
        outState.putString("analyticsStart", start.text?.toString())
        outState.putString("analyticsEnd", end.text?.toString())
        outState.putInt("analyticsTab", tabs.selectedTabPosition)
        listOf("branch" to branch, "course" to course, "teacher" to teacher).forEach { (name, option) ->
            option?.let { outState.putInt("${name}Id", it.id); outState.putString("${name}Label", it.label) }
        }
        super.onSaveInstanceState(outState)
    }

    private fun loadOption(state: Bundle?, name: String): AnalyticalOption? {
        val id = state?.getInt("${name}Id") ?: 0
        return if (id > 0) AnalyticalOption(id, state?.getString("${name}Label").orEmpty()) else null
    }

    private fun showDraftScope() {
        val all = getString(R.string.analytics_all)
        findViewById<TextView>(R.id.analyticsDraftScope).text = listOf(
            getString(R.string.analytics_filter_value, getString(R.string.analytics_branch_filter), branch?.label ?: all),
            getString(R.string.analytics_filter_value, getString(R.string.analytics_class), course?.label ?: all),
            getString(R.string.analytics_filter_value, getString(R.string.analytics_teacher), teacher?.label ?: all),
        ).joinToString("\n")
    }

    private fun filterChooser(): Unit = work {
        val options = api.filterOptions(branch?.id)
        val choices = if (options.branch_locked) listOf(R.string.analytics_class, R.string.analytics_teacher)
            else listOf(R.string.analytics_branch_filter, R.string.analytics_class, R.string.analytics_teacher)
        redesignAlertDialog(this).setTitle(R.string.analytics_filters)
            .setItems(choices.map { getString(it) }.toTypedArray()) { _, item ->
                val choice = choices[item]
                val values = when (choice) {
                    R.string.analytics_branch_filter -> options.branches
                    R.string.analytics_class -> options.courses
                    else -> options.teachers
                }
                selectOption(choice, values)
            }.setNegativeButton(R.string.common_cancel, null).show()
        state.ready()
    }

    private fun selectOption(label: Int, values: List<AnalyticalOption>) {
        val choices = listOf(getString(R.string.analytics_all)) + values.map { "${it.label} · ${it.id}" }
        redesignAlertDialog(this).setTitle(label).setItems(choices.toTypedArray()) { _, index ->
            val choice = values.getOrNull(index - 1)
            when (label) {
                R.string.analytics_branch_filter -> { branch = choice; course = null; teacher = null }
                R.string.analytics_class -> course = choice
                else -> teacher = choice
            }
            showDraftScope()
        }.setNegativeButton(R.string.common_cancel, null).show()
    }

    private fun tab() = keys[tabs.selectedTabPosition.coerceIn(0, keys.lastIndex)]

    private fun applyDraft() {
        if (busy) return
        val filters = buildMap {
            put("start", start.text?.toString().orEmpty().trim())
            put("end", end.text?.toString().orEmpty().trim())
            branch?.let { put("branch_id", it.id.toString()) }
            course?.let { put("course_id", it.id.toString()) }
            teacher?.let { put("teacher_id", it.id.toString()) }
        }
        load(filters)
    }

    private fun load(filters: Map<String, String>): Unit = work {
        val page = api.readReport(tab(), filters)
        applied = filters
        if (page.tab == tab()) bind(page)
        state.ready()
    }

    private fun clearReport() {
        result = null
        metrics.removeAllViews()
        findViewById<TextView>(R.id.analyticsAppliedScope).text = ""
        updateControls()
    }

    private fun bind(page: AnalyticalReport) {
        result = page
        findViewById<TextView>(R.id.analyticsAppliedScope).text = text.header(page)
        metrics.removeAllViews()
        for (metric in page.metrics) {
            val view = layoutInflater.inflate(R.layout.item_analytical_metric, metrics, false)
            view.findViewById<TextView>(R.id.analyticsMetricTitle).text = metric.title
            view.findViewById<TextView>(R.id.analyticsMetricValue).text = text.summary(metric)
            view.findViewById<MaterialButton>(R.id.analyticsMetricDetails).apply {
                setText(getString(R.string.analytics_details, metric.row_count))
                visibility = if (metric.available) View.VISIBLE else View.GONE
                setOnClickListener { detail(page, metric.key, 0) }
            }
            metrics.addView(view)
        }
    }

    private fun detail(page: AnalyticalReport, key: String, offset: Int): Unit = work {
        val scope = applied ?: return@work
        if (result?.revision != page.revision) return@work
        val report = api.readReport(page.tab, scope + mapOf("metric" to key, "offset" to offset.toString(),
            "limit" to PAGE_SIZE.toString(), "revision" to page.revision))
        val metric = report.detail ?: return@work
        if (result?.revision != page.revision) return@work
        val rows = metric.rows.orEmpty()
        val message = buildString {
            appendLine(text.header(page))
            appendLine(text.summary(metric))
            appendLine()
            if (rows.isEmpty()) append(getString(R.string.analytics_empty)) else {
                appendLine(getString(R.string.analytics_page, offset + 1, offset + rows.size, metric.row_count))
                rows.forEach { appendLine(); appendLine(text.witness(metric, it)) }
            }
        }
        val builder = redesignAlertDialog(this).setTitle(metric.title).setMessage(message)
            .setNegativeButton(R.string.btn_dismiss, null)
        if (offset > 0) builder.setNeutralButton(R.string.analytics_previous) { _, _ -> detail(page, key, offset - PAGE_SIZE) }
        if (offset + rows.size < metric.row_count) builder.setPositiveButton(R.string.analytics_next) { _, _ -> detail(page, key, offset + PAGE_SIZE) }
        builder.show()
        state.ready()
    }

    private fun export(pdf: Boolean): Unit = work(R.string.analytics_file_failed) {
        val page = result ?: return@work
        val filters = (applied ?: return@work) + mapOf("revision" to page.revision, "format" to if (pdf) "pdf_data" else "xlsx")
        exportState.bytes = if (pdf) {
            val payload = api.getPdfData(page.tab, filters)
            withContext(Dispatchers.Default) { AnalyticalPdf.render(this@AnalyticalReportsActivity, text.exportLines(payload)) }
        } else {
            val body = api.downloadWorkbook(page.tab, filters)
            withContext(Dispatchers.IO) { body.use { it.bytes() } }
        }
        val filename = "analytics-${page.tab}-${page.scope.end.replace('/', '-')}"
        if (pdf) pdfPicker.launch("$filename.pdf") else xlsxPicker.launch("$filename.xlsx")
        state.ready()
    }

    private fun save(uri: Uri?) {
        if (!::exportState.isInitialized) return
        val bytes = exportState.bytes
        exportState.bytes = null
        if (uri == null || bytes == null) return
        work(R.string.analytics_file_failed) {
            withContext(Dispatchers.IO) {
                val stream = contentResolver.openOutputStream(uri, "w") ?: error("No output stream")
                stream.use { it.write(bytes) }
            }
            state.show(R.string.analytics_saved, canRetry = false)
        }
    }

    private fun updateControls() {
        findViewById<View>(R.id.analyticsApply).isEnabled = !busy
        findViewById<View>(R.id.analyticsFilters).isEnabled = !busy
        findViewById<View>(R.id.analyticsExcel).isEnabled = !busy && result != null
        findViewById<View>(R.id.analyticsPdf).isEnabled = !busy && result != null
    }

    private fun work(error: Int = R.string.analytics_load_failed, action: suspend () -> Unit) {
        if (busy) return
        busy = true
        updateControls()
        state.loading()
        lifecycleScope.launch {
            try {
                action()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (failure: HttpException) {
                if (failure.code() == 409) clearReport()
                val message = when (failure.code()) {
                    409 -> R.string.analytics_stale
                    413 -> R.string.analytics_limit
                    422 -> R.string.analytics_bad_filter
                    else -> error
                }
                state.show(message, canRetry = false)
            } catch (_: Exception) {
                state.show(error, canRetry = false)
            } finally {
                busy = false
                updateControls()
                if (tabQueued && !isFinishing && !isDestroyed) {
                    tabQueued = false
                    applied?.let(::load) ?: applyDraft()
                }
            }
        }
    }

    private companion object {
        const val PAGE_SIZE = 25
        const val XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    }
}
