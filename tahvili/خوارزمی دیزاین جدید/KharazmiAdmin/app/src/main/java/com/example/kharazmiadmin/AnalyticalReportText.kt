package com.example.kharazmiadmin

import android.content.Context
import java.text.NumberFormat
import java.util.Locale

internal class AnalyticalReportText(private val context: Context) {
    private val locale = Locale.forLanguageTag("fa-IR")
    private fun number(value: Long) = NumberFormat.getIntegerInstance(locale).format(value)

    fun value(unit: String, amount: Long?, denominator: Long?): String = when {
        amount == null -> context.getString(R.string.analytics_unavailable)
        unit == "toman" -> context.getString(R.string.analytics_money, number(amount))
        unit == "percent" && (denominator == null || denominator == 0L) -> context.getString(R.string.analytics_no_rate)
        unit == "percent" -> requireNotNull(denominator).let { divisor ->
            NumberFormat.getPercentInstance(locale).apply { maximumFractionDigits = 1 }
                .format(amount.toDouble() / divisor) + " (${number(amount)} / ${number(divisor)})"
        }
        else -> number(amount)
    }

    fun header(report: AnalyticalReport) = with(report.scope) {
        context.getString(R.string.analytics_scope_summary, branch_name, start, end) + "\n" +
            context.getString(R.string.analytics_scope_ids, course_name ?: "—", teacher_name ?: "—") + "\n" +
            context.getString(R.string.analytics_timestamp, report.generated_date, report.generated_at.substringAfter('T').take(5))
    }

    fun summary(metric: AnalyticalMetric): String = value(metric.unit, metric.total, metric.denominator) +
        if (metric.note.isBlank()) "" else "\n${metric.note}"

    fun witness(metric: AnalyticalMetric, row: AnalyticalRow): String = listOf(
        context.getString(R.string.analytics_row_id, number(row.id.toLong()), row.label),
        row.context, row.date, value(metric.unit, row.amount, row.denominator), row.detail,
    ).filter { it.isNotBlank() }.joinToString(" · ")

    fun exportLines(report: AnalyticalReport) = buildList {
        add(context.getString(R.string.analytics_title) + " — " + report.title)
        addAll(header(report).lines())
        for (metric in report.metrics) {
            add("")
            add(metric.title)
            addAll(summary(metric).lines())
            metric.rows.orEmpty().forEach { add(witness(metric, it)) }
        }
    }
}
