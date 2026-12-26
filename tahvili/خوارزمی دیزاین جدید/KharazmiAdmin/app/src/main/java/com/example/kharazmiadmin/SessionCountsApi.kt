package com.example.kharazmiadmin

import com.google.gson.annotations.SerializedName
import retrofit2.http.GET
import retrofit2.http.Path
import retrofit2.http.Query

internal interface SessionCountsApi {
    @GET("reports/session-counts")
    suspend fun overview(
        @Query("period") period: String, @Query("group") group: String, @Query("sort") sort: String,
        @Query("q") query: String, @Query("branch_id") branchId: Int?, @Query("offset") offset: Int,
    ): SessionCountsOverview

    @GET("reports/session-counts/details/{group}/{entity_id}")
    suspend fun details(
        @Path("group") group: String, @Path("entity_id") entityId: Int, @Query("period") period: String,
        @Query("branch_id") branchId: Int?, @Query("offset") offset: Int,
    ): SessionCountsDetails
}

internal data class SessionCountsOverview(
    val periods: Map<String, SessionCountsPeriod>, val branches: List<SessionCountsBranch>,
    @SerializedName("branch_name") val branchName: String?, val items: List<SessionCountsGroup>, val total: Int,
)
internal data class SessionCountsPeriod(val label: String, val count: Long)
internal data class SessionCountsBranch(val id: Int, val name: String)
internal data class SessionCountsGroup(
    val id: Int, val name: String, val count: Long, val code: String?, val present: Long, val absent: Long,
    val excused: Long, val other: Long, @SerializedName("class_count") val classCount: Long,
    @SerializedName("last_date") val lastDate: String?,
)
internal data class SessionCountsDetails(val label: String, val items: List<SessionCountsMeeting>, val total: Int)
internal data class SessionCountsMeeting(
    val date: String, val code: Long?, @SerializedName("class_name") val className: String,
    @SerializedName("teacher_name") val teacherName: String, val present: Long, val absent: Long, val excused: Long,
    @SerializedName("attendance_status") val attendanceStatus: String?,
)
