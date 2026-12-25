package com.example.kharazmiadmin

import android.content.Context
import android.os.Bundle
import android.view.View
import android.widget.Button
import android.widget.TextView
import androidx.lifecycle.lifecycleScope
import com.github.mikephil.charting.charts.BarChart
import com.github.mikephil.charting.charts.LineChart
import com.github.mikephil.charting.charts.PieChart
import com.github.mikephil.charting.components.XAxis
import com.github.mikephil.charting.data.BarData
import com.github.mikephil.charting.data.BarDataSet
import com.github.mikephil.charting.data.BarEntry
import com.github.mikephil.charting.data.Entry
import com.github.mikephil.charting.data.LineData
import com.github.mikephil.charting.data.LineDataSet
import com.github.mikephil.charting.data.PieData
import com.github.mikephil.charting.data.PieDataSet
import com.github.mikephil.charting.data.PieEntry
import com.github.mikephil.charting.formatter.IndexAxisValueFormatter
import com.github.mikephil.charting.formatter.ValueFormatter
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.launch
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Locale

// ۱. ساختار پویای مدل پاسخ برای چارت‌های جدید
data class ChartDataResponse(
    val income_chart: List<IncomeData>,
    val student_chart: List<StudentStat>,
    val attendance_trend: List<AttendanceTrendItem>?,
    val shares_chart: SharesData?
)

data class IncomeData(val day: String, val amount: Long)
data class StudentStat(val label: String, val count: Float)

data class AttendanceTrendItem(
    val date: String,
    val present: Int,
    val absent: Int,
    val percentage: Double
)

data class SharesData(
    val teacher: Long,
    val institute: Long
)

data class FunnelPeriod(
    val start_date: String,
    val end_date: String
)

data class EnrollmentFunnelResponse(
    val period: FunnelPeriod,
    val branch_id: Int,
    val total_leads: Int,
    val converted_leads: Int,
    val conversion_rate: Double,
    val average_conversion_hours: Double,
    val average_conversion_days: Double,
    val timed_conversions: Int
)


class ChartActivity : BaseActivity() {

    private var classId: Int = -1
    private lateinit var api: ChartApi
    private var isAdmin: Boolean = false
    private var branchId: Int = 1
    private var selectedRange = 30
    private var chartJob: Job? = null
    private var funnelJob: Job? = null
    private lateinit var state: PeopleLoadState
    private lateinit var charts: View
    private lateinit var rangeLabel: TextView
    private var chartData: ChartDataResponse? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_chart)

        val prefs = getSharedPreferences("UserCreds", Context.MODE_PRIVATE)
        isAdmin = prefs.getString("USER_SUB_ROLE", null) == "admin"
        branchId = intent.getIntExtra(
            "BRANCH_ID",
            prefs.getInt("USER_BRANCH_ID", 1)
        )
        findViewById<View>(R.id.cardEnrollmentFunnel).visibility =
            if (isAdmin) View.VISIBLE else View.GONE

        // دریافت آی‌دی کلاس اختیاری در صورتی که از جزئیات کلاس آمده باشیم
        classId = intent.getIntExtra("CLASS_ID", -1)
        val className = intent.getStringExtra("CLASS_NAME")

        if (classId > 0) {
            val name = className?.takeIf { it.isNotBlank() } ?: classId.toString()
            findViewById<TextView>(R.id.tvAttendanceChartTitle).text = getString(R.string.chart_att_title, name)
            findViewById<TextView>(R.id.tvChartScope).text = getString(R.string.redesign_chart_class_scope, name)
        }

        val retrofit = RetrofitClient.getInstance(this)
        api = retrofit.create(ChartApi::class.java)
        state = PeopleLoadState(this) { loadAnalyticsForRange(selectedRange) }
        charts = findViewById(R.id.analyticsChartResults)
        rangeLabel = findViewById(R.id.tvChartRange)
        findViewById<Button>(R.id.btnChartTextDetails).setOnClickListener { showChartValues() }

        // فیلترهای بالا
        findViewById<Button>(R.id.btnFilterWeek).setOnClickListener {
            loadAnalyticsForRange(7)
        }
        findViewById<Button>(R.id.btnFilterMonth).setOnClickListener {
            loadAnalyticsForRange(30)
        }
        findViewById<Button>(R.id.btnFilterQuarter).setOnClickListener {
            loadAnalyticsForRange(90)
        }

        // بارگذاری اولیه چارت‌ها با فیلتر ماه اخیر
        loadAnalyticsForRange(savedInstanceState?.getInt("chart_range_days") ?: 30)
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putInt("chart_range_days", selectedRange)
        super.onSaveInstanceState(outState)
    }

    private fun loadAnalyticsForRange(daysAgo: Int) {
        selectedRange = daysAgo
        chartJob?.cancel()
        funnelJob?.cancel()
        chartData = null
        charts.visibility = View.GONE
        state.loading()
        val start = getPastDateString(daysAgo)
        val end = getTodayDateString()
        rangeLabel.text = getString(R.string.redesign_chart_range, start, end)
        listOf(R.id.btnFilterWeek to 7, R.id.btnFilterMonth to 30, R.id.btnFilterQuarter to 90).forEach { (id, span) ->
            val button = findViewById<Button>(id)
            button.isSelected = daysAgo == span
            button.contentDescription = if (button.isSelected)
                getString(R.string.redesign_chart_selected, button.text) else button.text
        }
        loadChartData(start, end)
        if (isAdmin) loadEnrollmentFunnel(getGregorianDateString(daysAgo), getGregorianDateString(0))
    }

    private fun loadEnrollmentFunnel(startDate: String, endDate: String) {
        val total = findViewById<TextView>(R.id.tvFunnelTotal)
        val converted = findViewById<TextView>(R.id.tvFunnelConverted)
        val rate = findViewById<TextView>(R.id.tvFunnelRate)
        val average = findViewById<TextView>(R.id.tvFunnelAverage)
        val chart = findViewById<BarChart>(R.id.enrollmentFunnelChart)
        val retry = findViewById<Button>(R.id.btnChartFunnelRetry)
        listOf(total, converted, rate).forEach { it.setText(R.string.ds_value_placeholder) }
        chart.visibility = View.GONE
        retry.visibility = View.GONE
        average.setText(R.string.chart_funnel_loading)
        funnelJob = lifecycleScope.launch {
            try {
                val funnel = api.getEnrollmentFunnel(startDate, endDate, branchId)
                ensureActive()
                total.text = funnel.total_leads.toString()
                converted.text = funnel.converted_leads.toString()
                rate.text = if (funnel.total_leads > 0) String.format(Locale.getDefault(), "%.2f%%", funnel.conversion_rate)
                    else getString(R.string.ds_value_placeholder)
                average.text = when {
                    funnel.total_leads == 0 -> getString(R.string.redesign_chart_funnel_empty)
                    funnel.timed_conversions == 0 -> getString(R.string.chart_conv_none)
                    funnel.average_conversion_hours < 24.0 -> getString(R.string.chart_conv_hours, String.format(Locale.getDefault(), "%.1f", funnel.average_conversion_hours))
                    else -> getString(R.string.chart_conv_days, String.format(Locale.getDefault(), "%.1f", funnel.average_conversion_days))
                }
                if (funnel.total_leads > 0) {
                    setupEnrollmentFunnelChart(funnel)
                    chart.visibility = View.VISIBLE
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                average.setText(R.string.chart_funnel_error)
                retry.setOnClickListener { loadEnrollmentFunnel(startDate, endDate) }
                retry.visibility = View.VISIBLE
            }
        }
    }

    private fun setupEnrollmentFunnelChart(data: EnrollmentFunnelResponse) {
        val chart = findViewById<BarChart>(R.id.enrollmentFunnelChart)
        val entries = arrayListOf(
            BarEntry(0f, data.total_leads.toFloat()),
            BarEntry(1f, data.converted_leads.toFloat())
        )
        val dataSet = BarDataSet(entries, getString(R.string.chart_ds_count))
        dataSet.colors = listOf(
            UiColors.resolve(this@ChartActivity, R.color.status_info),
            UiColors.resolve(this@ChartActivity, R.color.gaj_green_dark)
        )
        dataSet.valueTextSize = 12f
        dataSet.valueTextColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_primary)
        dataSet.valueFormatter = object : ValueFormatter() {
            override fun getFormattedValue(value: Float): String = value.toInt().toString()
        }

        chart.data = BarData(dataSet).apply { barWidth = 0.55f }
        chart.description.isEnabled = false
        chart.setNoDataText(getString(R.string.chart_no_data))
        chart.setNoDataTextColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary))
        chart.legend.isEnabled = false
        chart.axisRight.isEnabled = false
        chart.axisLeft.axisMinimum = 0f
        chart.axisLeft.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        chart.xAxis.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        chart.xAxis.valueFormatter =
            IndexAxisValueFormatter(listOf(getString(R.string.chart_funnel_in), getString(R.string.chart_funnel_done)))
        chart.xAxis.position = XAxis.XAxisPosition.BOTTOM
        chart.xAxis.granularity = 1f
        chart.xAxis.setDrawGridLines(false)
        chart.setFitBars(true)
        chart.invalidate()
    }

    private fun getGregorianDateString(daysAgo: Int): String {
        val calendar = Calendar.getInstance()
        calendar.add(Calendar.DAY_OF_YEAR, -daysAgo)
        return SimpleDateFormat("yyyy/MM/dd", Locale.US).format(calendar.time)
    }

    private fun loadChartData(startDate: String, endDate: String) {
        chartJob = lifecycleScope.launch {
            try {
                val queryClassId = classId.takeIf { it > 0 }
                val data = api.getChartData(queryClassId, startDate, endDate)
                ensureActive()
                chartData = data
                val incomeEmpty = data.income_chart.isEmpty()
                showMeasure(R.id.barChart, R.id.tvChartIncomeNote, incomeEmpty, R.string.chart_no_data,
                    getString(R.string.redesign_chart_income_units))
                if (!incomeEmpty) {
                    if (data.income_chart.all { it.amount == 0L }) {
                        findViewById<TextView>(R.id.tvChartIncomeNote).setText(R.string.redesign_chart_income_zero)
                        findViewById<View>(R.id.barChart).visibility = View.GONE
                    } else setupBarChart(data.income_chart)
                }
                val students = data.student_chart.filter { it.count > 0 }
                showMeasure(R.id.pieChart, R.id.tvChartStudentsNote, students.isEmpty(), R.string.redesign_chart_students_empty,
                    getString(R.string.redesign_chart_students_scope))
                if (students.isNotEmpty()) setupPieChart(students)
                val attendance = data.attendance_trend.orEmpty()
                showMeasure(R.id.attendanceLineChart, R.id.tvChartAttendanceNote, attendance.isEmpty(), R.string.chart_att_empty,
                    getString(R.string.redesign_chart_attendance_units))
                if (attendance.isNotEmpty()) setupAttendanceLineChart(attendance)
                val shares = data.shares_chart
                findViewById<View>(R.id.cardChartShares).visibility = if (shares == null) View.GONE else View.VISIBLE
                if (shares != null) {
                    val canPlot = shares.teacher >= 0 && shares.institute >= 0 && (shares.teacher > 0 || shares.institute > 0)
                    val note = findViewById<TextView>(R.id.tvChartSharesNote)
                    note.text = shareSummary(shares)
                    findViewById<View>(R.id.sharesPieChart).visibility = if (canPlot) View.VISIBLE else View.GONE
                    if (canPlot) setupSharesPieChart(shares)
                }
                charts.visibility = View.VISIBLE
                state.ready()
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (_: Exception) {
                ensureActive()
                state.failed(R.string.chart_stats_error)
            }
        }
    }

    private fun showMeasure(chart: Int, note: Int, empty: Boolean, emptyLabel: Int, normal: String) {
        findViewById<View>(chart).visibility = if (empty) View.GONE else View.VISIBLE
        findViewById<TextView>(note).text = if (empty) getString(emptyLabel) else normal
    }

    private fun shareSummary(shares: SharesData): String = getString(R.string.redesign_chart_share_amounts,
        String.format(Locale.getDefault(), "%,d", shares.teacher), String.format(Locale.getDefault(), "%,d", shares.institute))

    private fun showChartValues() {
        val data = chartData ?: return
        val empty = getString(R.string.chart_no_data)
        val sections = buildList {
            add(getString(R.string.redesign_chart_income_title) to data.income_chart.joinToString("\n") {
                getString(R.string.redesign_chart_income_row, it.day.ifBlank { getString(R.string.chart_date_unknown) },
                    String.format(Locale.getDefault(), "%,d", it.amount))
            }.ifBlank { empty })
            add(getString(R.string.redesign_chart_values_students) to data.student_chart.joinToString("\n") {
                getString(R.string.redesign_chart_students_row, it.label, it.count.toInt())
            }.ifBlank { empty })
            add(getString(R.string.redesign_chart_values_attendance) to data.attendance_trend.orEmpty().joinToString("\n") {
                getString(R.string.redesign_chart_attendance_row, it.date.ifBlank { getString(R.string.chart_date_unknown) },
                    String.format(Locale.getDefault(), "%.1f", it.percentage), it.present, it.absent)
            }.ifBlank { empty })
            data.shares_chart?.let { add(getString(R.string.redesign_chart_values_shares) to shareSummary(it)) }
        }
        redesignAlertDialog(this)
            .setTitle(R.string.redesign_chart_show_values)
            .setItems(sections.map { it.first }.toTypedArray()) { _, index ->
                val (title, rows) = sections[index]
                val context = listOf(rangeLabel.text, findViewById<TextView>(R.id.tvChartScope).text)
                val notes = if (index == 0) listOf(getString(R.string.redesign_chart_undated_note)) else emptyList()
                redesignAlertDialog(this).setTitle(title)
                    .setMessage((context + notes + listOf(rows)).joinToString("\n\n"))
                    .setNegativeButton(R.string.redesign_chart_values_back) { _, _ -> showChartValues() }
                    .setPositiveButton(R.string.btn_dismiss, null)
                    .show()
            }
            .setNegativeButton(R.string.btn_dismiss, null)
            .show()
    }

    // نمودار میله‌ای روند درآمد
    private fun setupBarChart(data: List<IncomeData>) {
        val barChart = findViewById<BarChart>(R.id.barChart) ?: return

        val entries = ArrayList<BarEntry>()
        val labels = ArrayList<String>()

        for (i in data.indices) {
            entries.add(BarEntry(i.toFloat(), data[i].amount.toFloat()))
            labels.add(data[i].day)
        }

        val dataSet = BarDataSet(entries, getString(R.string.chart_ds_income))
        dataSet.color = UiColors.resolve(this@ChartActivity, R.color.gaj_green_dark) // رنگ سبز گاج
        dataSet.valueTextSize = 11f
        dataSet.valueTextColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_primary)

        val barData = BarData(dataSet)
        barChart.data = barData

        barChart.description.isEnabled = false
        barChart.setNoDataText(getString(R.string.chart_no_data))
        barChart.setNoDataTextColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary))
        barChart.axisRight.isEnabled = false
        barChart.axisLeft.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        barChart.xAxis.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        barChart.legend.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        barChart.xAxis.valueFormatter = IndexAxisValueFormatter(labels)
        barChart.xAxis.position = XAxis.XAxisPosition.BOTTOM
        barChart.xAxis.granularity = 1f
        barChart.invalidate()
    }

    // نمودار دایره‌ای تفکیک جنسیت
    private fun setupPieChart(data: List<StudentStat>) {
        val pieChart = findViewById<PieChart>(R.id.pieChart) ?: return

        val entries = ArrayList<PieEntry>()
        for (item in data) {
            if (item.count > 0)
                entries.add(PieEntry(item.count, item.label))
        }

        val dataSet = PieDataSet(entries, "")
        dataSet.colors = listOf(
            UiColors.resolve(this@ChartActivity, R.color.gaj_green_dark), // سبز تیره گاج
            UiColors.resolve(this@ChartActivity, R.color.gaj_accent), // زرد طلایی
            UiColors.resolve(this@ChartActivity, R.color.status_danger)  // قرمز
        )
        dataSet.valueTextSize = 14f
        dataSet.valueTextColor = UiColors.resolve(this@ChartActivity, R.color.white)

        val pieData = PieData(dataSet)
        pieChart.data = pieData

        pieChart.description.isEnabled = false
        pieChart.setNoDataText(getString(R.string.chart_no_data))
        pieChart.setNoDataTextColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary))
        pieChart.setCenterTextColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_primary))
        pieChart.setEntryLabelColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_primary))
        pieChart.legend.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        pieChart.centerText = getString(R.string.chart_pie_all)
        pieChart.setCenterTextSize(15f)
        pieChart.invalidate()
    }

    // نمودار خطی روند حضور و غیاب دانش‌آموزان (چارت جدید ۱)
    private fun setupAttendanceLineChart(data: List<AttendanceTrendItem>) {
        val lineChart = findViewById<LineChart>(R.id.attendanceLineChart) ?: return

        val entries = ArrayList<Entry>()
        val labels = ArrayList<String>()

        val unknownDate = getString(R.string.chart_date_unknown)
        for (i in data.indices) {
            entries.add(Entry(i.toFloat(), data[i].percentage.toFloat()))
            // FIX(A3): سرور برای جلسه‌ی بدون تاریخ "" برمی‌گرداند (هیچ تاریخ جعلی ساخته نمی‌شود)
            // ⇒ به‌جای برچسب خالی، «تاریخ نامشخص» روی محور نمایش داده می‌شود.
            labels.add(data[i].date.takeIf { it.isNotBlank() } ?: unknownDate)
        }

        val dataSet = LineDataSet(entries, getString(R.string.chart_line_att))
        dataSet.color = UiColors.resolve(this@ChartActivity, R.color.gaj_green_dark) // رنگ سبز اصلی
        dataSet.setCircleColor(UiColors.resolve(this@ChartActivity, R.color.gaj_accent)) // زرد طلایی
        dataSet.lineWidth = 3f
        dataSet.circleRadius = 5f
        dataSet.setDrawCircleHole(true)
        dataSet.valueTextSize = 11f
        dataSet.valueTextColor = UiColors.resolve(this@ChartActivity, R.color.text_primary)
        dataSet.setDrawFilled(true)
        dataSet.fillColor = UiColors.resolve(this@ChartActivity, R.color.status_success_light) // رنگ سبز ملایم پشت خط

        val lineData = LineData(dataSet)
        lineChart.data = lineData

        lineChart.description.isEnabled = false
        lineChart.setNoDataText(getString(R.string.chart_no_data))
        lineChart.setNoDataTextColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary))
        lineChart.axisLeft.axisMinimum = 0f
        lineChart.axisLeft.axisMaximum = 100f
        lineChart.axisRight.isEnabled = false
        lineChart.axisLeft.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        lineChart.xAxis.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        lineChart.legend.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        lineChart.xAxis.valueFormatter = IndexAxisValueFormatter(labels)
        lineChart.xAxis.position = XAxis.XAxisPosition.BOTTOM
        lineChart.xAxis.granularity = 1f
        lineChart.invalidate()
    }

    // نمودار دایره‌ای سهم معلم در برابر آموزشگاه (چارت جدید ۲)
    private fun setupSharesPieChart(data: SharesData) {
        val pieChart = findViewById<PieChart>(R.id.sharesPieChart) ?: return

        val entries = ArrayList<PieEntry>()
        if (data.teacher > 0) {
            entries.add(PieEntry(data.teacher.toFloat(), getString(R.string.chart_pie_teacher)))
        }
        if (data.institute > 0) {
            entries.add(PieEntry(data.institute.toFloat(), getString(R.string.chart_pie_institute)))
        }

        val dataSet = PieDataSet(entries, "")
        dataSet.colors = listOf(
            UiColors.resolve(this@ChartActivity, R.color.gaj_green_dark), // سبز تیره گاج
            UiColors.resolve(this@ChartActivity, R.color.gaj_accent)  // زرد طلایی گاج
        )
        dataSet.valueTextSize = 13f
        dataSet.valueTextColor = UiColors.resolve(this@ChartActivity, R.color.white)

        val pieData = PieData(dataSet)
        pieChart.data = pieData

        pieChart.description.isEnabled = false
        pieChart.setNoDataText(getString(R.string.chart_no_data))
        pieChart.setNoDataTextColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary))
        pieChart.setCenterTextColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_primary))
        pieChart.setEntryLabelColor(UiColors.resolve(this@ChartActivity, R.color.ds_text_primary))
        pieChart.legend.textColor = UiColors.resolve(this@ChartActivity, R.color.ds_text_secondary)
        pieChart.centerText = getString(R.string.chart_pie_collected)
        pieChart.setCenterTextSize(15f)
        pieChart.invalidate()
    }

    // FIX H3-B2: real Jalali ranges for the server (was year-621 approximation).
    private fun getPastDateString(daysAgo: Int): String {
        return JalaliUtils.jalaliStringDaysAgo(daysAgo)
    }

    private fun getTodayDateString(): String {
        return JalaliUtils.todayJalaliString()
    }
}
