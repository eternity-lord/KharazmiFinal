package com.example.kharazmiadmin

import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.Path
import retrofit2.http.Query

internal data class SessionDeletionOptions(val can_delete_directly: Boolean, val sessions: List<SessionDeletionOption>)
internal data class SessionDeletionOption(
    val session_id: Int,
    val session_code: Int?,
    val date: String?,
    val settled: Boolean,
    val pending: Boolean
)
internal data class SessionDeletionResult(val status: String, val message: String)
internal data class PendingSessionDeletion(
    val request_id: Int,
    val session_id: Int,
    val session_code: Int?,
    val date: String?,
    val course_title: String,
    val requester_name: String
)
internal data class SessionDeletionDecision(val approve: Boolean)

internal data class PastSessionStudent(val id: Int, val name: String, val student_code: Int?)
internal data class PastSessionSearch(
    val can_delete_directly: Boolean,
    val students: List<PastSessionStudent>,
    val sessions: List<PastSessionRow>,
    val exact_session: PastSessionRow?,
    val truncated: Boolean = false
)
internal data class PastSessionResults(val can_delete_directly: Boolean, val sessions: List<PastSessionRow>)
internal data class PastSessionRow(
    val session_id: Int, val course_id: Int, val session_code: Int?, val date: String?,
    val course_title: String?, val course_code: String?, val teacher_name: String?,
    val settled: Boolean, val pending: Boolean, val can_edit: Boolean, val can_delete: Boolean
)

internal interface SessionDeletionApi {
    @GET("attendance/session_search")
    suspend fun search(@Query("query") query: String, @Query("course_id") courseId: Int? = null): PastSessionSearch

    @GET("attendance/session_search/students")
    suspend fun findStudents(@Query("query") query: String): List<PastSessionStudent>

    @GET("attendance/session_search/students/{student_id}/sessions")
    suspend fun studentSessions(@Path("student_id") studentId: Int): PastSessionResults

    @GET("attendance/classes/{course_id}/deletable_sessions")
    suspend fun options(@Path("course_id") courseId: Int): SessionDeletionOptions

    @POST("attendance/classes/{course_id}/sessions/{session_id}/delete")
    suspend fun removeOrRequest(@Path("course_id") courseId: Int, @Path("session_id") sessionId: Int): SessionDeletionResult

    @GET("admin/session_deletion_requests")
    suspend fun pending(): List<PendingSessionDeletion>

    @POST("admin/session_deletion_requests/{request_id}/decision")
    suspend fun decide(@Path("request_id") requestId: Int, @Body decision: SessionDeletionDecision): SimpleResponse
}
