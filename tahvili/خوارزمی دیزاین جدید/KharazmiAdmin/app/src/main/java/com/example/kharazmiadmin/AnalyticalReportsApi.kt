package com.example.kharazmiadmin

import okhttp3.ResponseBody
import retrofit2.http.GET
import retrofit2.http.Path
import retrofit2.http.Query
import retrofit2.http.QueryMap
import retrofit2.http.Streaming

internal data class AnalyticalOption(val id: Int, val label: String)
internal data class AnalyticalOptions(
    val branch_id: Int?, val branch_locked: Boolean, val branches: List<AnalyticalOption>,
    val courses: List<AnalyticalOption>, val teachers: List<AnalyticalOption>,
)
internal data class AnalyticalScope(
    val start: String, val end: String, val branch_id: Int?, val branch_name: String,
    val course_id: Int?, val teacher_id: Int?, val course_name: String?, val teacher_name: String?,
)
internal data class AnalyticalRow(
    val id: Int, val label: String, val context: String, val date: String, val amount: Long,
    val denominator: Long?, val detail: String,
)
internal data class AnalyticalMetric(
    val key: String, val title: String, val unit: String, val note: String, val available: Boolean,
    val row_count: Int, val total: Long?, val denominator: Long?, val rows: List<AnalyticalRow>?, val offset: Int?,
)
internal data class AnalyticalReport(
    val tab: String, val title: String, val scope: AnalyticalScope, val metrics: List<AnalyticalMetric>,
    val revision: String, val generated_at: String, val generated_date: String, val detail: AnalyticalMetric?,
)

internal interface AnalyticalReportsApi {
    @GET("analytics/reports/filters")
    suspend fun filterOptions(@Query("branch_id") branch: Int?): AnalyticalOptions

    @GET("analytics/reports/{tab}")
    suspend fun readReport(@Path("tab") tab: String, @QueryMap filters: Map<String, String>): AnalyticalReport

    @Streaming
    @GET("analytics/reports/{tab}/export")
    suspend fun downloadWorkbook(@Path("tab") tab: String, @QueryMap filters: Map<String, String>): ResponseBody

    @GET("analytics/reports/{tab}/export")
    suspend fun getPdfData(@Path("tab") tab: String, @QueryMap filters: Map<String, String>): AnalyticalReport
}
