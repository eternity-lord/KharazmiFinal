package com.example.kharazmiadmin

import android.content.Context
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.PUT
import retrofit2.http.Query

internal data class RateAdviceRow(val attendees: Int, val amount_toman: Long)
internal data class RateAdviceNotice(val revision: String, val description: String, val rows: List<RateAdviceRow>)
internal data class RateAdviceBranch(val id: Int, val name: String)
internal data class RateAdviceView(
    val branch_id: Int?, val branch_name: String?, val notice: RateAdviceNotice?,
    val available_branches: List<RateAdviceBranch>,
)
internal data class RateAdviceDraft(val branch_id: Int, val expected_revision: String?, val description: String, val rows: List<RateAdviceRow>)

internal interface RateAdviceApi {
    @GET("rate_advice")
    suspend fun getRateAdvice(@Query("branch_id") branchId: Int? = null): RateAdviceView

    @PUT("rate_advice")
    suspend fun publishRateAdvice(@Body draft: RateAdviceDraft): RateAdviceView
}

internal fun RateAdviceView.reviewText(context: Context): String = buildString {
    appendLine(context.getString(R.string.rate_advice_branch, branch_name.orEmpty()))
    if (notice == null) {
        append(context.getString(R.string.rate_advice_empty))
    } else {
        appendLine()
        appendLine(notice.description)
        appendLine()
        notice.rows.forEach { row ->
            appendLine(context.getString(R.string.rate_advice_row, row.attendees, StudentProfileFormat.formatCurrency(row.amount_toman)))
        }
    }
    appendLine()
    append(context.getString(R.string.rate_advice_scope))
}
